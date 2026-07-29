from __future__ import annotations

import hashlib
import json
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.dry_run import DryRunRequest, GovernanceDemoRequest
from app.domain.dsl import ApplicationDSL, NodeType, WorkflowEdge, WorkflowNode
from app.domain.patches import PatchOperation, WorkflowPatch
from app.models import (
    Application,
    KnowledgeDocument,
    NodeRun,
    Run,
    User,
    WorkflowVersion,
)
from app.services.compiler import edge_matches
from app.services.dsl_service import validate_semantics
from app.services.impact_analysis import analyze_impact
from app.services.security import mask_sensitive, restricted_transform

SIMULATION_MARKER = "模拟数据 / SIMULATED DATA"

BASELINE_DURATION_MS = {
    NodeType.START: 5,
    NodeType.END: 5,
    NodeType.FILE_PARSER: 180,
    NodeType.DATA_QUALITY: 320,
    NodeType.LLM: 1800,
    NodeType.PROMPT_TEMPLATE: 20,
    NodeType.CONDITION: 15,
    NodeType.TRANSFORM: 25,
    NodeType.HTTP_REQUEST: 800,
    NodeType.KNOWLEDGE_SEARCH: 220,
    NodeType.HUMAN_APPROVAL: 72 * 60 * 60 * 1000,
    NodeType.REPORT_GENERATOR: 90,
    NodeType.NOTIFICATION: 35,
    NodeType.LOOP: 80,
    NodeType.SUBWORKFLOW: 400,
}


def recent_historical_runs(
    db: Session,
    application: Application,
    *,
    limit: int = 20,
) -> list[Dict[str, Any]]:
    rows = list(
        db.scalars(
            select(Run)
            .where(
                Run.application_id == application.id,
                Run.workspace_id == application.workspace_id,
                Run.mode.in_(("FORMAL", "TEST")),
                Run.status.in_(("SUCCEEDED", "FAILED", "WAITING_APPROVAL")),
            )
            .order_by(Run.created_at.desc())
            .limit(limit)
        )
    )
    versions = (
        {
            item.id: item
            for item in db.scalars(
                select(WorkflowVersion).where(
                    WorkflowVersion.id.in_({item.version_id for item in rows})
                )
            )
        }
        if rows
        else {}
    )
    return [
        {
            "id": item.id,
            "status": item.status,
            "mode": item.mode,
            "version_id": item.version_id,
            "version_number": (
                versions[item.version_id].version_number if item.version_id in versions else None
            ),
            "created_at": item.created_at.isoformat(),
            "input_preview": mask_sensitive(item.input_data),
        }
        for item in rows
    ]


def simulate_dry_run(
    db: Session,
    application: Application,
    version: WorkflowVersion,
    dsl: ApplicationDSL,
    request: DryRunRequest,
) -> Dict[str, Any]:
    input_data, input_source = _simulation_input(db, application, request)
    history = _duration_history(db, application.id)
    validation = validate_semantics(dsl).as_dict()
    nodes = {node.id: node for node in dsl.workflow.nodes if not node.disabled}
    outgoing: Dict[str, list[WorkflowEdge]] = {node_id: [] for node_id in nodes}
    for edge in dsl.workflow.edges:
        if edge.source in nodes and edge.target in nodes:
            outgoing[edge.source].append(edge)

    possible_failures: list[Dict[str, Any]] = [
        {
            "node_id": None,
            "node_name": "工作流语义校验",
            "category": "SEMANTIC_VALIDATION",
            "severity": "HIGH",
            "reason": error,
            "recommendation": "在分支中修复后重新执行影响分析与干跑",
        }
        for error in validation["errors"]
    ]
    approvals: list[Dict[str, Any]] = []
    predictions: Dict[str, Dict[str, Any]] = {}
    traversed_edges: set[str] = set()
    branch_evaluations: list[Dict[str, Any]] = []
    completed_paths: list[Dict[str, Any]] = []
    queue: deque[Dict[str, Any]] = deque(
        [
            {
                "node_id": dsl.workflow.entry,
                "nodes": [],
                "edges": [],
                "data": deepcopy(input_data),
                "decisions": [],
                "visits": {},
            }
        ]
    )
    processed = 0
    while queue and processed < 200:
        item = queue.popleft()
        processed += 1
        node_id = str(item["node_id"])
        node = nodes.get(node_id)
        if not node:
            possible_failures.append(
                _failure(
                    None,
                    "DANGLING_NODE",
                    "HIGH",
                    f"预计路径引用了不存在的节点 {node_id}",
                    "恢复节点或修改连线",
                )
            )
            completed_paths.append(_path_result(item, "LIKELY_FAILURE", f"节点 {node_id} 不存在"))
            continue

        visits = dict(item["visits"])
        visits[node.id] = int(visits.get(node.id, 0)) + 1
        if visits[node.id] > 2:
            possible_failures.append(
                _failure(
                    node,
                    "LOOP_LIMIT",
                    "HIGH",
                    "预测路径重复进入同一节点，可能形成无法终止的循环",
                    "设置 LOOP 最大次数或修复回边条件",
                )
            )
            completed_paths.append(_path_result(item, "LIKELY_FAILURE", "预测遍历达到循环保护上限"))
            continue

        next_data, status, rationale, node_failures = _predict_node(
            db, application, node, dict(item["data"])
        )
        possible_failures.extend(node_failures)
        duration = _duration(node, history)
        if node.id not in predictions:
            predictions[node.id] = {
                "node_id": node.id,
                "node_name": node.name,
                "node_type": node.type.value,
                "sequence": len(predictions) + 1,
                "status": status,
                "rationale": rationale,
                **duration,
                "predicted_output_keys": sorted(set(next_data) - set(item["data"])),
            }
        elif status == "LIKELY_FAILURE":
            predictions[node.id]["status"] = status
            predictions[node.id]["rationale"] = rationale

        if node.type == NodeType.HUMAN_APPROVAL:
            approvals.append(_approval_prediction(db, application, node, next_data))

        next_path = [*item["nodes"], node.id]
        next_edges = outgoing.get(node.id, [])
        if node.id in dsl.workflow.exits or not next_edges:
            terminal_status = (
                "LIKELY_FAILURE"
                if status == "LIKELY_FAILURE"
                or (not next_edges and node.id not in dsl.workflow.exits)
                else "PREDICTED_SUCCESS"
            )
            terminal_reason = (
                f"节点“{node.name}”没有后续连线"
                if not next_edges and node.id not in dsl.workflow.exits
                else "预计到达流程出口"
            )
            if not next_edges and node.id not in dsl.workflow.exits:
                possible_failures.append(
                    _failure(
                        node,
                        "DEAD_END",
                        "HIGH",
                        terminal_reason,
                        "补充到达出口的连线",
                    )
                )
            completed_paths.append(
                {
                    "path_id": f"path-{len(completed_paths) + 1}",
                    "node_ids": next_path,
                    "edge_ids": list(item["edges"]),
                    "status": terminal_status,
                    "terminal_reason": terminal_reason,
                    "branch_decisions": list(item["decisions"]),
                }
            )
            continue

        choices, evaluations = _select_edges(next_edges, input_data, next_data)
        if evaluations:
            branch = {
                "node_id": node.id,
                "node_name": node.name,
                "evaluations": evaluations,
                "selected_edge_ids": [edge.id for edge in choices],
            }
            branch_evaluations.append(branch)
        if not choices:
            possible_failures.append(
                _failure(
                    node,
                    "NO_MATCHING_BRANCH",
                    "HIGH",
                    "模拟输入下没有任何条件分支命中",
                    "检查条件表达式，或补充兜底分支",
                )
            )
            predictions[node.id]["status"] = "LIKELY_FAILURE"
            completed_paths.append(
                {
                    "path_id": f"path-{len(completed_paths) + 1}",
                    "node_ids": next_path,
                    "edge_ids": list(item["edges"]),
                    "status": "LIKELY_FAILURE",
                    "terminal_reason": "没有满足条件的工作流分支",
                    "branch_decisions": [
                        *item["decisions"],
                        *evaluations,
                    ],
                }
            )
            continue

        for edge in choices:
            traversed_edges.add(edge.id)
            selected_evaluation = next(
                (evaluation for evaluation in evaluations if evaluation["edge_id"] == edge.id),
                {
                    "edge_id": edge.id,
                    "target_node_id": edge.target,
                    "condition": None,
                    "matched": True,
                    "rationale": "无条件连线，预计继续流转",
                },
            )
            queue.append(
                {
                    "node_id": edge.target,
                    "nodes": next_path,
                    "edges": [*item["edges"], edge.id],
                    "data": deepcopy(next_data),
                    "decisions": [*item["decisions"], selected_evaluation],
                    "visits": visits,
                }
            )

    if queue:
        possible_failures.append(
            _failure(
                None,
                "PREDICTION_LIMIT",
                "HIGH",
                "预测路径超过 200 个节点步，已停止遍历",
                "检查并行分支和循环上限",
            )
        )
    possible_failures = _deduplicate_failures(possible_failures)
    estimated_total = sum(item["estimated_duration_ms"] for item in predictions.values())
    report = {
        "simulation_id": _simulation_id(version.id, input_data, dsl),
        "marker": SIMULATION_MARKER,
        "is_simulation": True,
        "external_calls_executed": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "application_id": application.id,
        "application_name": application.name,
        "version_id": version.id,
        "version_number": version.version_number,
        "input_source": input_source,
        "simulated_input": mask_sensitive(input_data),
        "validation": validation,
        "predicted_paths": completed_paths,
        "traversed_node_ids": list(predictions),
        "traversed_edge_ids": sorted(traversed_edges),
        "branch_evaluations": _unique_dicts(branch_evaluations),
        "expected_approvals": _unique_dicts(approvals),
        "node_predictions": list(predictions.values()),
        "possible_failures": possible_failures,
        "estimated_total_duration_ms": estimated_total,
    }
    report["summary"] = _summary(report)
    return report


def governance_comparison(
    db: Session,
    application: Application,
    version: WorkflowVersion,
    dsl: ApplicationDSL,
    request: GovernanceDemoRequest,
    *,
    requested_by: str | None = None,
) -> Dict[str, Any]:
    delete_node = _deletion_target(dsl, request.delete_node_id)
    patch = WorkflowPatch(
        operations=[PatchOperation(op="delete_node", node_id=delete_node.id)],
        summary=f"删除节点“{delete_node.name}”",
        warnings=["治理对比演示：同一变更只在隔离副本和分支候选中计算"],
    )
    candidate = _unsafe_deletion_candidate(dsl, delete_node.id)
    impact = analyze_impact(dsl, candidate)
    candidate_validation = validate_semantics(candidate).as_dict()
    governed_request = DryRunRequest(
        data_source=request.data_source,
        input=request.input,
        historical_run_id=request.historical_run_id,
    )
    governed_dry_run = simulate_dry_run(
        db,
        application,
        version,
        candidate,
        governed_request,
    )
    original_path = simulate_dry_run(
        db,
        application,
        version,
        dsl,
        governed_request,
    )
    expected_path = (
        original_path["predicted_paths"][0]["node_ids"]
        if original_path["predicted_paths"]
        else [dsl.workflow.entry]
    )
    failure_node = _first_downstream(dsl, delete_node.id)
    validation_error = (
        candidate_validation["errors"][0]
        if candidate_validation["errors"]
        else f"节点“{delete_node.name}”的输出在下游不可用"
    )
    direct_trace = []
    for node_id in expected_path:
        if node_id == delete_node.id:
            direct_trace.append(
                {
                    "node_id": node_id,
                    "status": "DELETED_WITHOUT_GOVERNANCE",
                    "message": "直接修改正式流程时删除了该节点",
                }
            )
            continue
        if failure_node and node_id == failure_node.id:
            direct_trace.append(
                {
                    "node_id": node_id,
                    "status": "FAILED",
                    "message": validation_error,
                }
            )
            break
        direct_trace.append(
            {
                "node_id": node_id,
                "status": "SUCCEEDED",
                "message": "隔离反例执行到此节点",
            }
        )
    if not any(item["status"] == "FAILED" for item in direct_trace):
        direct_trace.append(
            {
                "node_id": failure_node.id if failure_node else None,
                "status": "FAILED",
                "message": validation_error,
            }
        )
    demo_run_id = None
    if requested_by:
        demo_run = Run(
            application_id=application.id,
            version_id=version.id,
            workspace_id=application.workspace_id,
            status="FAILED",
            mode="DIRECT_FORMAL_DEMO",
            input_data=mask_sensitive(original_path["simulated_input"]),
            output_data={
                "marker": SIMULATION_MARKER,
                "status": "FAILED",
                "trace": direct_trace,
            },
            state_data={
                "marker": SIMULATION_MARKER,
                "isolated_candidate": True,
                "formal_version_modified": False,
                "patch": patch.model_dump(mode="json"),
                "candidate_validation": candidate_validation,
            },
            error=validation_error,
            current_node_id=failure_node.id if failure_node else None,
            requested_by=requested_by,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
        )
        db.add(demo_run)
        db.flush()
        node_lookup = {node.id: node for node in dsl.workflow.nodes}
        for trace_item in direct_trace:
            trace_node_id = trace_item["node_id"]
            if not trace_node_id:
                continue
            trace_node = node_lookup.get(str(trace_node_id))
            db.add(
                NodeRun(
                    run_id=demo_run.id,
                    node_id=str(trace_node_id),
                    node_type=(trace_node.type.value if trace_node else "UNKNOWN"),
                    node_name=(trace_node.name if trace_node else str(trace_node_id)),
                    status=(
                        "FAILED"
                        if trace_item["status"] == "FAILED"
                        else "SKIPPED"
                        if trace_item["status"] == "DELETED_WITHOUT_GOVERNANCE"
                        else "SUCCEEDED"
                    ),
                    input_data={"marker": SIMULATION_MARKER},
                    output_data={"message": trace_item["message"]},
                    error=(trace_item["message"] if trace_item["status"] == "FAILED" else None),
                    duration_ms=0,
                    started_at=datetime.now(timezone.utc),
                    finished_at=datetime.now(timezone.utc),
                )
            )
        demo_run_id = demo_run.id

    return {
        "marker": SIMULATION_MARKER,
        "is_simulation": True,
        "same_change": {
            "operation": "delete_node",
            "node_id": delete_node.id,
            "node_name": delete_node.name,
            "patch": patch.model_dump(mode="json"),
        },
        "direct_change": {
            "title": "直接改正式流程并运行（隔离反例）",
            "isolated": True,
            "formal_version_modified": False,
            "actual_failed_run_recorded": bool(demo_run_id),
            "run_id": demo_run_id,
            "run_mode": "DIRECT_FORMAL_DEMO",
            "external_calls_executed": False,
            "status": "FAILED",
            "trace": direct_trace,
            "failure": {
                "node_id": failure_node.id if failure_node else None,
                "node_name": failure_node.name if failure_node else "流程出口",
                "reason": validation_error,
            },
            "explanation": (
                "平台在隔离副本中实际应用同一删除操作并沿原预计路径检查；"
                "失败结果被保留用于演示，但不会削弱正式版本的校验门禁。"
            ),
        },
        "governed_change": {
            "title": "分支 + 影响分析 + 干跑",
            "virtual_branch": "experiment（隔离候选）",
            "impact_report": impact,
            "dry_run": governed_dry_run,
            "status": (
                "BLOCKED_BEFORE_RELEASE"
                if candidate_validation["errors"] or governed_dry_run["possible_failures"]
                else "READY_FOR_REVIEW"
            ),
            "prevented_formal_failure": bool(
                candidate_validation["errors"] or governed_dry_run["possible_failures"]
            ),
        },
    }


def _simulation_input(
    db: Session,
    application: Application,
    request: DryRunRequest,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    if request.data_source == "SYNTHETIC":
        data = deepcopy(request.input) or _default_synthetic_input()
        data["__simulation__"] = {
            "marker": SIMULATION_MARKER,
            "source": "SYNTHETIC",
        }
        return data, {
            "type": "SYNTHETIC",
            "label": "合成测试数据",
            "historical_run_id": None,
        }
    historical = db.scalar(
        select(Run).where(
            Run.id == request.historical_run_id,
            Run.application_id == application.id,
            Run.workspace_id == application.workspace_id,
        )
    )
    if not historical:
        raise ValueError("历史运行不存在或不属于当前应用")
    data = deepcopy(historical.input_data)
    data["__simulation__"] = {
        "marker": SIMULATION_MARKER,
        "source": "HISTORICAL",
        "historical_run_id": historical.id,
    }
    return data, {
        "type": "HISTORICAL",
        "label": "历史运行输入副本",
        "historical_run_id": historical.id,
        "historical_run_status": historical.status,
    }


def _default_synthetic_input() -> Dict[str, Any]:
    return {
        "amount": 1_200_000,
        "approved": True,
        "question": "模拟采购申请是否满足制度要求？",
        "rows": [
            {"project_name": "模拟项目 A", "owner": "模拟用户", "amount": 1_200_000},
            {"project_name": "模拟项目 B", "owner": "", "amount": 80_000},
        ],
        "fields": ["project_name", "owner", "amount"],
        "simulation_approvals": {},
    }


def _duration_history(db: Session, application_id: str) -> Dict[str, Dict[str, int]]:
    rows = db.execute(
        select(
            NodeRun.node_id,
            func.avg(NodeRun.duration_ms),
            func.count(NodeRun.id),
        )
        .join(Run, Run.id == NodeRun.run_id)
        .where(
            Run.application_id == application_id,
            Run.mode.in_(("FORMAL", "TEST")),
            NodeRun.status == "SUCCEEDED",
            NodeRun.duration_ms.is_not(None),
        )
        .group_by(NodeRun.node_id)
    ).all()
    return {
        str(node_id): {
            "average_ms": int(float(average or 0)),
            "sample_count": int(sample_count),
        }
        for node_id, average, sample_count in rows
    }


def _duration(node: WorkflowNode, history: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    if node.id in history and history[node.id]["sample_count"] > 0:
        return {
            "estimated_duration_ms": history[node.id]["average_ms"],
            "duration_source": "HISTORICAL_AVERAGE",
            "historical_sample_count": history[node.id]["sample_count"],
        }
    return {
        "estimated_duration_ms": BASELINE_DURATION_MS[node.type],
        "duration_source": "TYPE_BASELINE",
        "historical_sample_count": 0,
    }


def _predict_node(
    db: Session,
    application: Application,
    node: WorkflowNode,
    data: Dict[str, Any],
) -> tuple[Dict[str, Any], str, str, list[Dict[str, Any]]]:
    failures: list[Dict[str, Any]] = []
    status = "PREDICTED"
    if node.type == NodeType.START:
        return data, status, "使用标记为模拟的数据进入流程", failures
    if node.type == NodeType.END:
        return data, status, "预计汇总当前状态并结束", failures
    if node.type == NodeType.FILE_PARSER:
        rows = data.get("rows")
        if not isinstance(rows, list) or not rows:
            failure = _failure(
                node,
                "MISSING_FILE_DATA",
                "HIGH",
                "模拟输入没有可解析的 rows；干跑不会读取或上传真实文件",
                "提供合成 rows，或选择带输入副本的历史运行",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        data["columns"] = list(rows[0]) if isinstance(rows[0], dict) else []
        return data, status, f"预计解析 {len(rows)} 行模拟记录", failures
    if node.type == NodeType.DATA_QUALITY:
        rows = data.get("rows")
        if not isinstance(rows, list) or not rows:
            failure = _failure(
                node,
                "EMPTY_DATASET",
                "HIGH",
                "没有可检查的模拟数据，真实运行会在此失败",
                "补充 rows 或选择包含表格输入的历史实例",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        missing = sum(
            1
            for row in rows
            if isinstance(row, dict)
            for value in row.values()
            if value in (None, "")
        )
        data["quality_summary"] = {
            "total_rows": len(rows),
            "issue_count": missing,
            "score": max(0, 100 - missing * 10),
            "simulated": True,
        }
        return data, status, f"基于 {len(rows)} 行模拟数据估算质量结果", failures
    if node.type == NodeType.LLM:
        data["explanation"] = f"[模拟] {node.name} 的模型输出占位，不调用真实模型"
        return (
            data,
            "EXTERNAL_SKIPPED",
            "模型调用被安全替换为模拟输出，未产生 token 或外部请求",
            failures,
        )
    if node.type == NodeType.PROMPT_TEMPLATE:
        data["prompt"] = str(node.config.get("template", "$question"))
        return data, status, "预计完成安全模板渲染", failures
    if node.type == NodeType.CONDITION:
        expression = str(node.config.get("expression", "$.approved"))
        try:
            data["condition_result"] = bool(restricted_transform(expression, data))
        except Exception as exc:
            failure = _failure(
                node,
                "INVALID_EXPRESSION",
                "HIGH",
                f"条件表达式无法在模拟输入上求值：{exc}",
                "修复表达式或补充所需输入字段",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        return data, status, f"条件表达式 {expression} 已用模拟输入求值", failures
    if node.type == NodeType.TRANSFORM:
        expression = str(node.config.get("expression", "$.result"))
        target = str(node.config.get("target", "result"))
        try:
            data[target] = restricted_transform(expression, data)
        except Exception as exc:
            failure = _failure(
                node,
                "TRANSFORM_ERROR",
                "HIGH",
                f"转换表达式无法在模拟输入上求值：{exc}",
                "修复表达式或补充上游输出",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        return data, status, f"预计写入字段 {target}", failures
    if node.type == NodeType.HTTP_REQUEST:
        data["http_response"] = {
            "simulated": True,
            "status": "NOT_CALLED",
        }
        failures.append(
            _failure(
                node,
                "EXTERNAL_DEPENDENCY",
                "MEDIUM",
                "干跑禁止调用 HTTP；目标地址、凭据或响应契约仍可能导致正式运行失败",
                "在 dev/staging 使用受控契约测试后再提升",
            )
        )
        return (
            data,
            "EXTERNAL_SKIPPED",
            "HTTP 调用已安全跳过并返回明确的模拟占位",
            failures,
        )
    if node.type == NodeType.KNOWLEDGE_SEARCH:
        documents = node.config.get("documents", [])
        stored_document = db.scalar(
            select(KnowledgeDocument.id).where(
                KnowledgeDocument.application_id == application.id,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeDocument.status == "READY",
            )
        )
        data["knowledge_results"] = []
        if not documents and not stored_document:
            failures.append(
                _failure(
                    node,
                    "EMPTY_KNOWLEDGE_BASE",
                    "MEDIUM",
                    "节点未绑定可检索文档，预计没有命中结果",
                    "绑定知识文档并在发布前执行检索测试",
                )
            )
        return (
            data,
            status,
            "只检查本地知识索引配置，不调用模型或外部检索服务",
            failures,
        )
    if node.type == NodeType.HUMAN_APPROVAL:
        decisions = data.get("simulation_approvals", {})
        decision = (decisions.get(node.id) if isinstance(decisions, dict) else None) or "approved"
        data["approval"] = decision
        return (
            data,
            "WAITING_PREDICTED",
            f"预计在此等待审批；路径假设结果为 {decision}",
            failures,
        )
    if node.type == NodeType.REPORT_GENERATOR:
        data["report"] = "# 模拟报告\n\n此内容由干跑预测生成。"
        return data, status, "基于模拟状态预测生成报告，不导出为真实报告", failures
    if node.type == NodeType.NOTIFICATION:
        return (
            data,
            "EXTERNAL_SKIPPED",
            "只预测站内通知事件，不实际发送消息",
            failures,
        )
    if node.type == NodeType.LOOP:
        items = data.get(str(node.config.get("items_key", "items")), [])
        if not isinstance(items, list):
            failure = _failure(
                node,
                "INVALID_LOOP_INPUT",
                "HIGH",
                "循环输入不是数组",
                "修正 items_key 或上游输出类型",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        data["loop_results"] = [
            {"index": index, "simulated": True} for index, _ in enumerate(items[:100])
        ]
        return data, status, f"预计循环 {min(len(items), 100)} 次", failures
    if node.type == NodeType.SUBWORKFLOW:
        slug = str(node.config.get("published_slug", "")).strip()
        if not slug:
            failure = _failure(
                node,
                "MISSING_SUBWORKFLOW",
                "HIGH",
                "未配置子工作流发布标识",
                "绑定可访问的已发布子工作流",
            )
            failures.append(failure)
            return data, "LIKELY_FAILURE", failure["reason"], failures
        data["subworkflow"] = {"slug": slug, "simulated": True}
        return (
            data,
            "EXTERNAL_SKIPPED",
            "只解析子工作流标识，不启动真实子运行",
            failures,
        )
    failure = _failure(
        node,
        "UNSUPPORTED_NODE",
        "HIGH",
        f"干跑尚不能预测节点类型 {node.type.value}",
        "为该节点补充确定性预测适配器",
    )
    return data, "LIKELY_FAILURE", failure["reason"], [failure]


def _select_edges(
    edges: Iterable[WorkflowEdge],
    input_data: Dict[str, Any],
    data: Dict[str, Any],
) -> tuple[list[WorkflowEdge], list[Dict[str, Any]]]:
    candidates = list(edges)
    if not any(edge.condition for edge in candidates):
        return candidates, []
    selected: list[WorkflowEdge] = []
    evaluations: list[Dict[str, Any]] = []
    state = {"input": input_data, "data": data}
    for edge in candidates:
        try:
            matched = edge_matches(edge, state)
            reason = (
                f"条件 {edge.condition} 在模拟状态中命中"
                if matched
                else f"条件 {edge.condition} 在模拟状态中未命中"
            )
        except Exception as exc:
            matched = False
            reason = f"条件 {edge.condition} 求值失败：{exc}"
        evaluations.append(
            {
                "edge_id": edge.id,
                "target_node_id": edge.target,
                "condition": edge.condition,
                "matched": matched,
                "rationale": reason,
            }
        )
        if matched and not selected:
            selected.append(edge)
    return selected, evaluations


def _approval_prediction(
    db: Session,
    application: Application,
    node: WorkflowNode,
    data: Dict[str, Any],
) -> Dict[str, Any]:
    assignment_type = str(
        node.config.get("assignee_type", node.config.get("assignment_type", "ROLE"))
    ).upper()
    user_id: str | None = None
    role: str | None = None
    if assignment_type == "FIXED_USER":
        user_id = str(node.config.get("assignee_user_id", "")) or None
    elif assignment_type == "REQUESTER_SELECT":
        choices = data.get("approval_assignees", {})
        user_id = (
            str(choices.get(node.id))
            if isinstance(choices, dict) and choices.get(node.id)
            else None
        )
    else:
        assignment_type = "ROLE"
        role = str(node.config.get("assignee_role", "EDITOR")).upper()
    user = db.get(User, user_id) if user_id else None
    timeout_hours = int(node.config.get("timeout_hours", 72))
    return {
        "node_id": node.id,
        "node_name": node.name,
        "assignment_type": assignment_type,
        "expected_user_id": user_id,
        "expected_user_name": user.name if user else None,
        "expected_role": role,
        "timeout_hours": timeout_hours,
        "waiting": True,
        "rationale": (
            f"固定用户：{user.name if user else user_id or '未配置'}"
            if assignment_type == "FIXED_USER"
            else f"角色匹配：{role}"
            if assignment_type == "ROLE"
            else f"由发起人选择：{user.name if user else user_id or '尚未选择'}"
        ),
        "workspace_id": application.workspace_id,
    }


def _failure(
    node: WorkflowNode | None,
    category: str,
    severity: str,
    reason: str,
    recommendation: str,
) -> Dict[str, Any]:
    return {
        "node_id": node.id if node else None,
        "node_name": node.name if node else "工作流",
        "category": category,
        "severity": severity,
        "reason": reason,
        "recommendation": recommendation,
    }


def _deduplicate_failures(
    failures: Iterable[Dict[str, Any]],
) -> list[Dict[str, Any]]:
    unique: Dict[tuple[Any, ...], Dict[str, Any]] = {}
    for item in failures:
        key = (item["node_id"], item["category"], item["reason"])
        unique.setdefault(key, item)
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return sorted(
        unique.values(),
        key=lambda item: (
            order.get(str(item["severity"]), 9),
            str(item["node_id"]),
            str(item["category"]),
        ),
    )


def _path_result(item: Dict[str, Any], status: str, reason: str) -> Dict[str, Any]:
    return {
        "path_id": "",
        "node_ids": list(item["nodes"]),
        "edge_ids": list(item["edges"]),
        "status": status,
        "terminal_reason": reason,
        "branch_decisions": list(item["decisions"]),
    }


def _unique_dicts(items: Iterable[Dict[str, Any]]) -> list[Dict[str, Any]]:
    values: list[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            values.append(item)
    return values


def _summary(report: Dict[str, Any]) -> str:
    paths = report["predicted_paths"]
    failures = report["possible_failures"]
    approvals = report["expected_approvals"]
    historical = sum(
        1 for item in report["node_predictions"] if item["duration_source"] == "HISTORICAL_AVERAGE"
    )
    return (
        f"{SIMULATION_MARKER}：预计 {len(paths)} 条路径、"
        f"{len(report['traversed_node_ids'])} 个节点、{len(approvals)} 个审批等待点；"
        f"发现 {len(failures)} 个可能失败项。"
        f"{historical} 个节点耗时使用历史均值，其余使用类型基线。"
    )


def _simulation_id(version_id: str, input_data: Dict[str, Any], dsl: ApplicationDSL) -> str:
    raw = json.dumps(
        {
            "version_id": version_id,
            "input": input_data,
            "dsl": dsl.model_dump(mode="json"),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _deletion_target(dsl: ApplicationDSL, requested_node_id: str | None) -> WorkflowNode:
    nodes = {node.id: node for node in dsl.workflow.nodes if not node.disabled}
    if requested_node_id:
        node = nodes.get(requested_node_id)
        if not node:
            raise ValueError("对比演示指定的节点不存在")
        if node.type in {NodeType.START, NodeType.END}:
            raise ValueError("对比演示不能删除入口或出口节点")
        return node
    preferred = (
        NodeType.REPORT_GENERATOR,
        NodeType.TRANSFORM,
        NodeType.DATA_QUALITY,
        NodeType.HUMAN_APPROVAL,
        NodeType.LLM,
    )
    for node_type in preferred:
        found = next((node for node in nodes.values() if node.type == node_type), None)
        if found:
            return found
    fallback = next(
        (node for node in nodes.values() if node.type not in {NodeType.START, NodeType.END}),
        None,
    )
    if not fallback:
        raise ValueError("当前流程没有可用于删除演示的中间节点")
    return fallback


def _first_downstream(dsl: ApplicationDSL, node_id: str) -> WorkflowNode | None:
    target_id = next(
        (
            edge.target
            for edge in dsl.workflow.edges
            if edge.source == node_id and "rejected" not in (edge.condition or "").lower()
        ),
        None,
    )
    return next(
        (node for node in dsl.workflow.nodes if node.id == target_id),
        None,
    )


def _unsafe_deletion_candidate(dsl: ApplicationDSL, node_id: str) -> ApplicationDSL:
    candidate = dsl.model_copy(deep=True)
    candidate.workflow.nodes = [node for node in candidate.workflow.nodes if node.id != node_id]
    candidate.workflow.edges = [
        edge
        for edge in candidate.workflow.edges
        if edge.source != node_id and edge.target != node_id
    ]
    return candidate
