import asyncio
import json
import math
import re
import time
from collections.abc import Awaitable
from datetime import datetime, timezone
from pathlib import Path
from string import Template
from typing import Any, Callable, Dict, List, Optional, TypedDict

import httpx
import pandas as pd
from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.domain.dsl import ApplicationDSL, NodeType, WorkflowNode
from app.models import (
    Environment,
    FileRecord,
    ModelCall,
    NodeRun,
    PublishedApp,
    Run,
    WorkflowVersion,
)
from app.services.event_broker import EventBroker
from app.services.knowledge import search_knowledge, search_knowledge_semantic
from app.services.model_provider import get_environment_model_provider
from app.services.security import mask_sensitive, restricted_transform, validate_outbound_url


class GraphState(TypedDict, total=False):
    run_id: str
    input: Dict[str, Any]
    data: Dict[str, Any]
    output: Any


NodeCallable = Callable[[GraphState], Awaitable[GraphState]]


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _merged_data(state: GraphState) -> Dict[str, Any]:
    return {**state.get("input", {}), **state.get("data", {})}


class NodeExecutor:
    def __init__(self, run_id: str, dsl: ApplicationDSL, broker: EventBroker):
        self.run_id = run_id
        self.dsl = dsl
        self.broker = broker

    def build(self, node: WorkflowNode) -> NodeCallable:
        async def execute(state: GraphState) -> GraphState:
            return await self._execute_with_log(node, state)

        return execute

    async def _execute_with_log(self, node: WorkflowNode, state: GraphState) -> GraphState:
        started = time.perf_counter()
        started_at = datetime.now(timezone.utc)
        with SessionLocal() as db:
            run = db.get(Run, self.run_id)
            if not run or run.status == "CANCELLED":
                raise asyncio.CancelledError
            waiting_node = db.scalar(
                select(NodeRun)
                .where(
                    NodeRun.run_id == self.run_id,
                    NodeRun.node_id == node.id,
                    NodeRun.status == "WAITING_APPROVAL",
                )
                .order_by(NodeRun.created_at.desc())
            )
            node_run = waiting_node or NodeRun(
                run_id=self.run_id,
                node_id=node.id,
                node_type=node.type.value,
                node_name=node.name,
                status="RUNNING",
                input_data=mask_sensitive(_json_safe(_merged_data(state))),
                started_at=started_at,
            )
            if not waiting_node:
                db.add(node_run)
            else:
                node_run.status = "RUNNING"
            run.current_node_id = node.id
            if run.status != "WAITING_APPROVAL":
                run.status = "RUNNING"
            db.commit()

        await self.broker.publish(
            self.run_id,
            {
                "type": "node.started",
                "status": "RUNNING",
                "node_id": node.id,
                "node_name": node.name,
                "node_type": node.type.value,
            },
        )

        last_error: Optional[Exception] = None
        for attempt in range(node.retry + 1):
            try:
                output = await asyncio.wait_for(
                    self._execute(node, state), timeout=node.timeout_seconds
                )
                duration = int((time.perf_counter() - started) * 1000)
                with SessionLocal() as db:
                    logged = db.get(NodeRun, node_run.id)
                    run = db.get(Run, self.run_id)
                    if logged:
                        logged.status = "SUCCEEDED"
                        logged.output_data = mask_sensitive(_json_safe(output))
                        logged.duration_ms = duration
                        logged.attempt = attempt + 1
                        logged.finished_at = datetime.now(timezone.utc)
                    if run:
                        merged_state = {**state, **output}
                        run.state_data = mask_sensitive(_json_safe(merged_state))
                    db.commit()
                await self.broker.publish(
                    self.run_id,
                    {
                        "type": "node.completed",
                        "status": "SUCCEEDED",
                        "node_id": node.id,
                        "duration_ms": duration,
                        "output": mask_sensitive(_json_safe(output)),
                    },
                )
                return output
            except GraphInterrupt:
                duration = int((time.perf_counter() - started) * 1000)
                with SessionLocal() as db:
                    logged = db.get(NodeRun, node_run.id)
                    if logged:
                        logged.status = "WAITING_APPROVAL"
                        logged.duration_ms = duration
                    db.commit()
                await self.broker.publish(
                    self.run_id,
                    {
                        "type": "node.waiting",
                        "status": "WAITING_APPROVAL",
                        "node_id": node.id,
                        "duration_ms": duration,
                    },
                )
                raise
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = exc
                if attempt < node.retry:
                    await self.broker.publish(
                        self.run_id,
                        {
                            "type": "node.retry",
                            "status": "RUNNING",
                            "node_id": node.id,
                            "attempt": attempt + 2,
                            "error": mask_sensitive(str(exc)),
                        },
                    )
                    await asyncio.sleep(0.1 * (2**attempt))
        duration = int((time.perf_counter() - started) * 1000)
        with SessionLocal() as db:
            logged = db.get(NodeRun, node_run.id)
            if logged:
                logged.status = "FAILED"
                logged.error = str(mask_sensitive(str(last_error)))
                logged.duration_ms = duration
                logged.attempt = node.retry + 1
                logged.finished_at = datetime.now(timezone.utc)
            db.commit()
        await self.broker.publish(
            self.run_id,
            {
                "type": "node.failed",
                "status": "FAILED",
                "node_id": node.id,
                "duration_ms": duration,
                "error": mask_sensitive(str(last_error)),
            },
        )
        raise RuntimeError(str(last_error))

    async def _execute(self, node: WorkflowNode, state: GraphState) -> GraphState:
        data = _merged_data(state)
        if node.type == NodeType.START:
            return {"data": data}
        if node.type == NodeType.END:
            result = data.get("report") or data.get("result") or data
            return {"output": _json_safe(result)}
        if node.type == NodeType.FILE_PARSER:
            return await asyncio.to_thread(self._parse_file, data)
        if node.type == NodeType.DATA_QUALITY:
            return await asyncio.to_thread(self._quality_check, data)
        if node.type == NodeType.LLM:
            return await self._llm(node, data)
        if node.type == NodeType.PROMPT_TEMPLATE:
            template = Template(str(node.config.get("template", "$question")))
            return {"data": {**data, "prompt": template.safe_substitute(data)}}
        if node.type == NodeType.CONDITION:
            expression = str(node.config.get("expression", "$.approved"))
            return {
                "data": {**data, "condition_result": bool(restricted_transform(expression, data))}
            }
        if node.type == NodeType.TRANSFORM:
            expression = str(node.config.get("expression", "$.result"))
            target = str(node.config.get("target", "result"))
            return {"data": {**data, target: restricted_transform(expression, data)}}
        if node.type == NodeType.HTTP_REQUEST:
            return await self._http_request(node, data)
        if node.type == NodeType.KNOWLEDGE_SEARCH:
            return {"data": {**data, "knowledge_results": self._knowledge_search(node, data)}}
        if node.type == NodeType.HUMAN_APPROVAL:
            output_key = str(
                node.config.get(
                    "output_key",
                    "report" if "report" in data else "result",
                )
            )
            original_output = data.get(output_key, data)
            decision = interrupt(
                {
                    "run_id": self.run_id,
                    "node_id": node.id,
                    "title": node.name,
                    "risk_summary": node.config.get("risk_summary", "审批通过前不会执行后续节点"),
                    "context": mask_sensitive(data),
                    "output_key": output_key,
                    "original_output": mask_sensitive(_json_safe(original_output)),
                }
            )
            decision_data = decision if isinstance(decision, dict) else {"decision": decision}
            merged = {**data, **decision_data.get("changes", {})}
            if decision_data.get("has_modified_output"):
                merged[output_key] = decision_data.get("modified_output")
            feedback = (
                {
                    "decision": "rejected",
                    "comment": decision_data.get("comment", ""),
                    "approval_node_id": node.id,
                    "output_key": output_key,
                    "previous_output": _json_safe(original_output),
                    "rejected_at": datetime.now(timezone.utc).isoformat(),
                }
                if decision_data.get("decision") == "rejected"
                else data.get("approval_feedback")
            )
            return {
                "data": {
                    **merged,
                    "approval": decision_data.get("decision", "approved"),
                    "approval_comment": decision_data.get("comment", ""),
                    **({"approval_feedback": feedback} if feedback is not None else {}),
                }
            }
        if node.type == NodeType.REPORT_GENERATOR:
            return {
                "data": {
                    **data,
                    "report": self._generate_report(node, data),
                }
            }
        if node.type == NodeType.NOTIFICATION:
            notification = {
                "message": node.config.get("message", f"节点“{node.name}”执行完成"),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            return {
                "data": {**data, "notifications": [*data.get("notifications", []), notification]}
            }
        if node.type == NodeType.LOOP:
            items = data.get(str(node.config.get("items_key", "items")), [])
            limit = min(int(node.config.get("max_iterations", 100)), 100)
            field = str(node.config.get("field", "item"))
            return {
                "data": {
                    **data,
                    "loop_results": [
                        {field: item, "index": index} for index, item in enumerate(items[:limit])
                    ],
                }
            }
        if node.type == NodeType.SUBWORKFLOW:
            return await self._subworkflow(node, data)
        raise ValueError(f"未实现节点类型: {node.type.value}")

    def _parse_file(self, data: Dict[str, Any]) -> GraphState:
        if isinstance(data.get("rows"), list):
            rows = data["rows"]
            return {"data": {**data, "rows": rows, "columns": list(rows[0]) if rows else []}}
        file_id = data.get("file_id")
        if not file_id:
            raise ValueError("请先上传 CSV 或 XLSX 文件")
        with SessionLocal() as db:
            run = db.get(Run, self.run_id)
            record = db.scalar(
                select(FileRecord).where(
                    FileRecord.id == str(file_id),
                    FileRecord.workspace_id == run.workspace_id if run else "",
                    FileRecord.deleted_at.is_(None),
                )
            )
        if not record:
            raise ValueError("文件不存在或无权访问")
        path = Path(get_settings().storage_dir) / record.stored_name
        if record.original_name.lower().endswith(".csv"):
            frame = pd.read_csv(path)
        elif record.original_name.lower().endswith(".xlsx"):
            frame = pd.read_excel(path)
        else:
            raise ValueError("该节点只支持 CSV 或 XLSX")
        if len(frame) > 10000:
            raise ValueError("MVP 单次最多解析 10,000 行")
        clean = frame.astype(object).where(pd.notna(frame), None)
        rows = [_json_safe(row) for row in clean.to_dict(orient="records")]
        return {
            "data": {
                **data,
                "rows": rows,
                "columns": [str(column) for column in frame.columns],
                "file_name": record.original_name,
            }
        }

    def _quality_check(self, data: Dict[str, Any]) -> GraphState:
        rows = data.get("rows", [])
        if not rows:
            raise ValueError("没有可检查的数据")
        frame = pd.DataFrame(rows)
        fields = [field for field in data.get("fields", []) if field in frame.columns]
        if not fields:
            fields = list(frame.columns)
        issues: List[Dict[str, Any]] = []
        for field in fields:
            missing = int(
                frame[field].isna().sum() + (frame[field].astype(str).str.strip() == "").sum()
            )
            if missing:
                issues.append(
                    {"type": "缺失值", "field": field, "count": missing, "severity": "high"}
                )
        duplicate_count = int(frame.duplicated().sum())
        if duplicate_count:
            issues.append(
                {
                    "type": "重复记录",
                    "field": "整行",
                    "count": duplicate_count,
                    "severity": "medium",
                }
            )
        for field in fields:
            numeric = pd.to_numeric(frame[field], errors="coerce")
            valid_count = int(numeric.notna().sum())
            if valid_count >= max(4, len(frame) // 2):
                q1, q3 = numeric.quantile([0.25, 0.75])
                iqr = q3 - q1
                if pd.notna(iqr) and iqr > 0:
                    outliers = int(((numeric < q1 - 1.5 * iqr) | (numeric > q3 + 1.5 * iqr)).sum())
                    if outliers:
                        issues.append(
                            {
                                "type": "异常值",
                                "field": field,
                                "count": outliers,
                                "severity": "medium",
                            }
                        )
        issue_count = sum(int(issue["count"]) for issue in issues)
        score = max(0, round(100 - (issue_count / max(len(frame), 1)) * 10, 1))
        summary = {
            "total_rows": len(frame),
            "total_columns": len(frame.columns),
            "issue_count": issue_count,
            "score": score,
            "duplicate_rows": duplicate_count,
        }
        return {"data": {**data, "quality_summary": summary, "issues": issues}}

    async def _llm(self, node: WorkflowNode, data: Dict[str, Any]) -> GraphState:
        with SessionLocal() as db:
            run = db.get(Run, self.run_id)
            provider = get_environment_model_provider(
                db,
                run.workspace_id if run else "",
                run.environment_id if run else None,
            )
            workspace_id = run.workspace_id if run else ""
        if data.get("knowledge_results"):
            prompt = (
                "请只依据以下知识检索结果回答问题，并在相关结论后保留 [序号] 引用；"
                "证据不足时明确说明。问题："
                + str(data.get("question") or data.get("query") or "")
                + "\n检索结果："
                + json.dumps(
                    data["knowledge_results"],
                    ensure_ascii=False,
                    default=str,
                )[:12000]
            )
        else:
            prompt = (
                "请解释以下数据质量问题并给出整改建议，输出简洁中文："
                + json.dumps(data.get("issues", data), ensure_ascii=False, default=str)[:8000]
            )
        if data.get("approval_feedback"):
            prompt += (
                "\n上次审批驳回意见（必须据此修改）："
                + json.dumps(
                    data["approval_feedback"],
                    ensure_ascii=False,
                    default=str,
                )[:2000]
            )
        started = time.perf_counter()
        success = True
        error_category: Optional[str] = None
        try:
            text = await provider.chat(
                [{"role": "user", "content": prompt}],
                fast=node.config.get("model", "fast") == "fast",
            )
        except Exception as exc:
            success = False
            error_category = type(exc).__name__
            text = "模型暂不可用。请根据问题清单优先处理缺失值、重复记录和显著异常值。"
        finally:
            await provider.aclose()
        latency = int((time.perf_counter() - started) * 1000)
        with SessionLocal() as db:
            db.add(
                ModelCall(
                    workspace_id=workspace_id,
                    provider=type(provider).__name__.replace("Provider", "").lower(),
                    model=str(node.config.get("model", "fast")),
                    purpose=str(node.config.get("purpose", "workflow_node")),
                    success=success,
                    latency_ms=latency,
                    error_category=error_category,
                )
            )
            db.commit()
        return {"data": {**data, "explanation": text}}

    async def _http_request(self, node: WorkflowNode, data: Dict[str, Any]) -> GraphState:
        url = str(node.config.get("url", ""))
        validate_outbound_url(url)
        method = str(node.config.get("method", "GET")).upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise ValueError("HTTP 方法不受支持")
        async with httpx.AsyncClient(
            timeout=min(node.timeout_seconds, 30), follow_redirects=False
        ) as client:
            response = await client.request(
                method,
                url,
                json=data.get("http_body") if method != "GET" else None,
                params=data.get("http_params") if method == "GET" else None,
                headers={"User-Agent": "Yenz-Studio/0.1"},
            )
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            payload: Any = response.json() if "json" in content_type else response.text[:10000]
        return {
            "data": {
                **data,
                "http_response": _json_safe(payload),
                "http_status": response.status_code,
            }
        }

    def _knowledge_search(self, node: WorkflowNode, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        query = str(data.get("query") or data.get("question") or "")
        config = node.config.get("knowledge", node.config)
        configured_filters = config.get("metadata_filters", {})
        dynamic_filters = data.get("knowledge_filters", {})
        filters = {
            **(configured_filters if isinstance(configured_filters, dict) else {}),
            **(dynamic_filters if isinstance(dynamic_filters, dict) else {}),
        }
        with SessionLocal() as db:
            run = db.get(Run, self.run_id)
            if run:
                try:
                    semantic = asyncio.run(
                        search_knowledge_semantic(
                            db,
                            run.application_id,
                            query,
                            top_k=int(config.get("top_k", 5)),
                            filters=filters,
                            snapshot_id=run.knowledge_snapshot_id,
                        )
                    )
                except RuntimeError:
                    # Already inside a running loop (should not happen in graph
                    # nodes); degrade to term scoring rather than fail the run.
                    semantic = None
                if semantic:
                    return semantic
                results = search_knowledge(
                    db,
                    run.application_id,
                    query,
                    top_k=int(config.get("top_k", 5)),
                    filters=filters,
                    snapshot_id=run.knowledge_snapshot_id,
                )
                if results:
                    return results

        query = query.lower()
        documents = node.config.get("documents", [])
        chunks: List[Dict[str, Any]] = []
        for document in documents:
            text = str(document.get("text", ""))
            for index in range(0, len(text), 500):
                chunk = text[index : index + 500]
                score = sum(
                    1
                    for token in re.findall(r"[\w\u4e00-\u9fff]+", query)
                    if token and token in chunk.lower()
                )
                if score:
                    chunks.append(
                        {"text": chunk, "score": score, "source": document.get("title", "知识库")}
                    )
        return sorted(chunks, key=lambda item: item["score"], reverse=True)[:5]

    def _generate_report(self, node: WorkflowNode, data: Dict[str, Any]) -> str:
        knowledge_results = data.get("knowledge_results", [])
        if knowledge_results:
            lines = [
                "# 知识检索报告",
                "",
                f"**问题：** {data.get('question') or data.get('query') or '未提供'}",
                "",
                str(data.get("explanation") or "以下内容来自知识库命中段落，请结合引用原文复核。"),
                "",
                "## 命中依据",
                "",
            ]
            for result in knowledge_results:
                rank = int(result.get("rank", len(lines)))
                excerpt = str(result.get("content", ""))[:300]
                lines.append(f"- [^{rank}] {excerpt}")
            if node.config.get("render_citations", True):
                lines.extend(["", "## 参考来源", ""])
                for result in knowledge_results:
                    rank = int(result.get("rank", 0))
                    citation = result.get("citation", {})
                    name = citation.get(
                        "document_name",
                        result.get("document_name", "知识文档"),
                    )
                    location = citation.get("location", "")
                    lines.append(f"[^{rank}]: {name} · {location}")
            return "\n".join(lines)
        summary = data.get("quality_summary", {})
        issues = data.get("issues", [])
        lines = [
            "# 项目数据质量巡检报告",
            "",
            f"- 检查文件：{data.get('file_name', '内联数据')}",
            f"- 数据行数：{summary.get('total_rows', 0)}",
            f"- 字段数量：{summary.get('total_columns', 0)}",
            f"- 质量评分：{summary.get('score', 100)} / 100",
            f"- 问题数量：{summary.get('issue_count', 0)}",
            "",
            "## 问题清单",
            "",
        ]
        if issues:
            lines.extend(
                f"- **{item.get('type')}** · {item.get('field')}：{item.get('count')} 条"
                for item in issues
            )
        else:
            lines.append("- 未发现明显问题。")
        lines.extend(
            [
                "",
                "## 整改建议",
                "",
                str(data.get("explanation", "建议复核关键字段并建立数据责任人机制。")),
            ]
        )
        return "\n".join(lines)

    async def _subworkflow(self, node: WorkflowNode, data: Dict[str, Any]) -> GraphState:
        slug = str(node.config.get("published_slug", ""))
        with SessionLocal() as db:
            environment = db.scalar(
                select(Environment).where(
                    Environment.slug == slug,
                    Environment.status == "ACTIVE",
                    Environment.current_version_id.is_not(None),
                )
            )
            published = (
                db.scalar(
                    select(PublishedApp).where(
                        PublishedApp.slug == slug,
                        PublishedApp.is_active.is_(True),
                        PublishedApp.deleted_at.is_(None),
                    )
                )
                if not environment
                else None
            )
            version_id = (
                environment.current_version_id
                if environment
                else published.version_id
                if published
                else None
            )
            version = db.get(WorkflowVersion, version_id) if version_id else None
        if not version:
            raise ValueError("子工作流未发布或不存在")
        # The MVP exposes a safe invocation boundary; nested execution reuses the parent state
        # and is compiled by the runtime adapter in future sandboxed worker processes.
        return {
            "data": {
                **data,
                "subworkflow": {"slug": slug, "version_id": version.id, "status": "resolved"},
            }
        }
