from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.etree import ElementTree

from pydantic import BaseModel
from pypdf import PdfReader

from app.domain.dsl import ApplicationDSL, SourceReference
from app.domain.modeling import (
    DocumentSegment,
    EntityExtraction,
    ExtractedEntity,
    ModelingPatchDraft,
    RelationshipExtraction,
)
from app.domain.patches import PatchOperation, WorkflowPatch
from app.services.dsl_service import apply_patch, validate_semantics
from app.services.model_provider import ModelProvider, ProviderError
from app.services.templates import blank_dsl

SUPPORTED_DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
SUPPORTED_DOMAINS = {"procurement", "reimbursement"}


def parse_document(content: bytes, document_name: str) -> list[DocumentSegment]:
    extension = Path(document_name).suffix.lower()
    if extension not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise ValueError("仅支持 docx、pdf、txt、md 文档")
    if extension == ".pdf":
        raw_pages = _pdf_pages(content)
    elif extension == ".docx":
        raw_pages = [(None, _docx_text(content))]
    else:
        raw_pages = [(None, _decode_text(content))]

    segments: list[DocumentSegment] = []
    paragraph = 0
    total_chars = 0
    for page, raw_text in raw_pages:
        for text in _split_paragraphs(raw_text):
            paragraph += 1
            total_chars += len(text)
            if total_chars > 120_000:
                break
            segments.append(DocumentSegment(page=page, paragraph=paragraph, text=text[:4000]))
        if total_chars > 120_000:
            break
    if not segments:
        raise ValueError("未从文档中提取到可读文字；扫描版 PDF 请先完成 OCR")
    return segments


async def extract_entities(
    provider: ModelProvider,
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
) -> EntityExtraction:
    _validate_domain(domain)
    prompt = _entity_prompt(document_name, domain, segments)
    previous: EntityExtraction | None = None
    last_error: Exception | None = None
    for attempt in range(2):
        result = await provider.structured_output(
            _modeling_messages(prompt, previous, last_error),
            EntityExtraction,
            fast=False,
        )
        if not isinstance(result, EntityExtraction):
            raise ProviderError("实体抽取返回类型不正确", "invalid_output")
        try:
            _validate_sources(result.items, document_name, segments)
            return result
        except ValueError as exc:
            previous, last_error = result, exc
            if attempt == 1:
                raise
    raise ProviderError("实体抽取未产生可验证结果", "invalid_output")


async def extract_relationships(
    provider: ModelProvider,
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
    entities: Sequence[ExtractedEntity],
) -> RelationshipExtraction:
    _validate_domain(domain)
    if not entities:
        raise ValueError("至少确认一个实体后才能抽取流转关系")
    prompt = _relationship_prompt(document_name, domain, segments, entities)
    previous: RelationshipExtraction | None = None
    last_error: Exception | None = None
    for attempt in range(2):
        result = await provider.structured_output(
            _modeling_messages(prompt, previous, last_error),
            RelationshipExtraction,
            fast=False,
        )
        if not isinstance(result, RelationshipExtraction):
            raise ProviderError("关系抽取返回类型不正确", "invalid_output")
        try:
            _validate_sources([*result.steps, *result.relations], document_name, segments)
            entity_ids = {item.id for item in entities}
            unknown_actors = sorted(
                {
                    step.actor_entity_id
                    for step in result.steps
                    if step.actor_entity_id and step.actor_entity_id not in entity_ids
                }
            )
            if unknown_actors:
                raise ValueError(f"流转步骤引用了未确认实体: {', '.join(unknown_actors)}")
            return result
        except ValueError as exc:
            previous, last_error = result, exc
            if attempt == 1:
                raise
    raise ProviderError("关系抽取未产生可验证结果", "invalid_output")


async def compile_modeling_patch(
    provider: ModelProvider,
    application_name: str,
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
    entities: Sequence[ExtractedEntity],
    relationships: RelationshipExtraction,
) -> tuple[WorkflowPatch, ApplicationDSL, dict[str, Any]]:
    prompt = _patch_prompt(
        application_name,
        document_name,
        domain,
        segments,
        entities,
        relationships,
    )
    previous: ModelingPatchDraft | None = None
    last_error: Exception | None = None
    for attempt in range(2):
        result = await provider.structured_output(
            _modeling_messages(prompt, previous, last_error),
            ModelingPatchDraft,
            fast=False,
        )
        if not isinstance(result, ModelingPatchDraft):
            raise ProviderError("DSL Patch 编译返回类型不正确", "invalid_output")
        try:
            patch = _normalize_control_flow_ports(result.patch)
            _validate_patch_evidence(patch, document_name, segments)
            base = ApplicationDSL.model_validate(
                blank_dsl(
                    application_name,
                    f"由《{document_name}》起草的"
                    f"{'采购' if domain == 'procurement' else '报销'}流程；须经人工确认。",
                )
            )
            preview = apply_patch(base, patch)
            validation = validate_semantics(preview).as_dict()
            if not validation["valid"]:
                raise ValueError(
                    "DSL Patch 语义校验失败: "
                    + json.dumps(validation["errors"], ensure_ascii=False)
                )
            return patch, preview, validation
        except ValueError as exc:
            previous, last_error = result, exc
            if attempt == 1:
                raise
    raise ProviderError("DSL Patch 编译未产生可验证结果", "invalid_output")


def selected_patch(patch: WorkflowPatch, selected_item_ids: set[str]) -> WorkflowPatch:
    operations = [
        operation
        for operation in patch.operations
        if (item_id := patch_operation_item_id(operation)) is None or item_id in selected_item_ids
    ]
    return WorkflowPatch(
        operations=operations,
        summary=patch.summary,
        warnings=patch.warnings,
    )


def patch_items(patch: WorkflowPatch) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for operation in patch.operations:
        item_id = patch_operation_item_id(operation)
        if not item_id:
            continue
        source: SourceReference | None = None
        confidence: str | None = None
        label = item_id
        if operation.node:
            source = operation.node.source
            confidence = operation.node.confidence
            label = operation.node.name
        elif operation.edge:
            source = operation.edge.source_ref
            confidence = operation.edge.confidence
            label = operation.edge.label or (f"{operation.edge.source} → {operation.edge.target}")
        elif operation.op == "update_node":
            source_value = operation.changes.get("source")
            source = SourceReference.model_validate(source_value) if source_value else None
            confidence = operation.changes.get("confidence")
            label = str(operation.changes.get("name", operation.node_id))
        elif operation.op == "update_edge":
            source_value = operation.changes.get("source_ref")
            source = SourceReference.model_validate(source_value) if source_value else None
            confidence = operation.changes.get("confidence")
        items.append(
            {
                "id": item_id,
                "operation": operation.op,
                "label": label,
                "confidence": confidence,
                "source": source.model_dump(mode="json") if source else None,
                "selected_default": confidence != "low",
            }
        )
    return items


def patch_operation_item_id(operation: PatchOperation) -> str | None:
    if operation.op == "add_node" and operation.node:
        return f"node:{operation.node.id}"
    if operation.op == "update_node" and operation.node_id:
        return f"node:{operation.node_id}"
    if operation.op == "add_edge" and operation.edge:
        return f"edge:{operation.edge.id}"
    if operation.op == "update_edge" and operation.edge_id:
        return f"edge:{operation.edge_id}"
    return None


def _normalize_control_flow_ports(patch: WorkflowPatch) -> WorkflowPatch:
    """Document modeling emits control-flow edges, not typed data-port bindings."""
    operations: list[PatchOperation] = []
    for operation in patch.operations:
        if operation.op == "add_edge" and operation.edge:
            operations.append(
                operation.model_copy(
                    update={
                        "edge": operation.edge.model_copy(
                            update={"source_port": None, "target_port": None}
                        )
                    }
                )
            )
            continue
        if operation.op == "update_edge":
            changes = dict(operation.changes)
            changes.pop("source_port", None)
            changes.pop("target_port", None)
            operations.append(operation.model_copy(update={"changes": changes}))
            continue
        operations.append(operation)
    return patch.model_copy(update={"operations": operations})


def _modeling_messages(
    prompt: str,
    previous: BaseModel | None,
    last_error: Exception | None,
) -> list[dict[str, str]]:
    messages = [{"role": "user", "content": prompt}]
    if previous is None or last_error is None:
        return messages
    messages.extend(
        [
            {
                "role": "assistant",
                "content": previous.model_dump_json(),
            },
            {
                "role": "user",
                "content": (
                    "上一次结果未通过平台确定性校验。请返回完整的修复后 JSON。"
                    f"校验错误：{last_error}。"
                    "source.excerpt 必须是对应 paragraph 原文中的连续逐字子串，"
                    "禁止概括、改写、省略号或拼接；输出前逐项核对。"
                ),
            },
        ]
    )
    return messages


def document_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def understandable_error(
    pass_name: str,
    error: Exception,
    segments: Sequence[DocumentSegment],
) -> dict[str, Any]:
    segment = segments[0].model_dump(mode="json") if segments else None
    category = error.category if isinstance(error, ProviderError) else type(error).__name__
    return {
        "pass": pass_name,
        "category": category,
        "message": str(error) or "建模步骤失败",
        "source_segment": segment,
        "retryable": True,
    }


def _pdf_pages(content: bytes) -> list[tuple[int, str]]:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ValueError("加密 PDF 无法用于流程建模")
        return [
            (index, page.extract_text() or "") for index, page in enumerate(reader.pages, start=1)
        ]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("PDF 解析失败，请确认文件未损坏") from exc


def _docx_text(content: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile) as exc:
        raise ValueError("DOCX 解析失败，请确认文件未损坏") from exc
    root = ElementTree.fromstring(xml)
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{namespace}p"):
        text = "".join(item.text or "" for item in paragraph.iter(f"{namespace}t")).strip()
        if text:
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("文本编码无法识别，请使用 UTF-8 或 GB18030")


def _split_paragraphs(text: str) -> Iterable[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n+", normalized)
    for block in blocks:
        lines = [re.sub(r"\s+", " ", line).strip() for line in block.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            continue
        if len(lines) > 1 and any(len(line) > 100 for line in lines):
            for line in lines:
                yield line[:4000]
        else:
            yield " ".join(lines)[:4000]


def _validate_patch_evidence(
    patch: WorkflowPatch,
    document_name: str,
    segments: Sequence[DocumentSegment],
) -> None:
    evidence_items: list[Any] = []
    for operation in patch.operations:
        if operation.op == "add_node" and operation.node:
            if not operation.node.source or not operation.node.confidence:
                raise ValueError(f"AI 节点 {operation.node.id} 缺少证据或置信度")
            evidence_items.append(operation.node)
        elif operation.op == "add_edge" and operation.edge:
            if not operation.edge.source_ref or not operation.edge.confidence:
                raise ValueError(f"AI 边 {operation.edge.id} 缺少证据或置信度")
            evidence_items.append(
                type(
                    "EvidenceCarrier",
                    (),
                    {"source": operation.edge.source_ref},
                )()
            )
        elif operation.op in {"update_node", "update_edge"}:
            evidence_key = "source" if operation.op == "update_node" else "source_ref"
            if evidence_key not in operation.changes or "confidence" not in operation.changes:
                raise ValueError(f"{operation.op} 缺少证据或置信度")
            evidence_items.append(
                type(
                    "EvidenceCarrier",
                    (),
                    {"source": SourceReference.model_validate(operation.changes[evidence_key])},
                )()
            )
    _validate_sources(evidence_items, document_name, segments)


def _validate_sources(
    items: Sequence[Any],
    document_name: str,
    segments: Sequence[DocumentSegment],
) -> None:
    by_location = {(item.page, item.paragraph): item.text for item in segments}
    for item in items:
        source: SourceReference = item.source
        if source.document_name != document_name:
            raise ValueError("证据引用的文档名与上传文件不一致")
        original = by_location.get((source.page, source.paragraph))
        if original is None:
            raise ValueError(
                f"证据引用不存在的页/段: {source.page or '无页码'} / {source.paragraph}"
            )
        if _normalize_evidence(source.excerpt) not in _normalize_evidence(original):
            raise ValueError(f"证据原文无法在第 {source.paragraph} 段定位，已拒绝该次模型输出")


def _normalize_evidence(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _segments_for_prompt(segments: Sequence[DocumentSegment]) -> str:
    parts: list[str] = []
    total = 0
    for segment in segments:
        part = f"[page={segment.page or 'null'} paragraph={segment.paragraph}] {segment.text}"
        if total + len(part) > 28_000:
            break
        parts.append(part)
        total += len(part)
    return "\n".join(parts)


def _entity_prompt(
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
) -> str:
    domain_label = "采购审批" if domain == "procurement" else "财务报销审批"
    return (
        f"第一趟实体抽取。仅处理{domain_label}制度，不扩展到其他领域。"
        "抽取角色、审批金额阈值、系统、文档类型。每项必须给出 high/low；"
        "只有原文明确陈述才能 high，推测必须 low。source.document_name 必须为"
        f"“{document_name}”，页码和段落必须使用下文标记，excerpt 必须逐字来自原文且"
        "不超过200字；excerpt 必须是单一段落中的连续子串，禁止概括、改写、省略号"
        "或拼接。输出前逐项检查 excerpt 能在对应段落中原样找到。不要抽取流转关系。\n"
        + _segments_for_prompt(segments)
    )


def _relationship_prompt(
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
    entities: Sequence[ExtractedEntity],
) -> str:
    canonical_ids = (
        "采购领域优先使用以下规范步骤 ID（仅在原文存在对应步骤时使用）："
        "start, demand_review, budget_review, method_approval, "
        "procurement_execute, acceptance, payment, archive, end。"
        if domain == "procurement"
        else "报销领域优先使用以下规范步骤 ID（仅在原文存在对应步骤时使用）："
        "start, materials, department_approval, finance_review, "
        "leader_approval, payment, archive, end。"
    )
    return (
        f"第二趟流转关系抽取。领域={domain}。只使用已由用户确认的实体：\n"
        + json.dumps(
            [item.model_dump(mode="json") for item in entities],
            ensure_ascii=False,
        )
        + "\n抽取有序步骤和步骤间流转。"
        + canonical_ids
        + " 不得为了凑齐规范 ID 而添加原文没有的业务步骤。"
        "流程必须有且仅有一个 START，至少一个 END；"
        "审批动作使用 HUMAN_APPROVAL。每个步骤和关系都必须有可核验 source 和"
        "high/low 置信度；推测项一律 low。source.excerpt 必须是对应段落中的连续"
        "逐字子串，禁止概括、改写、省略号或拼接，输出前逐项核对。不要编译 DSL。\n"
        + _segments_for_prompt(segments)
    )


def _patch_prompt(
    application_name: str,
    document_name: str,
    domain: str,
    segments: Sequence[DocumentSegment],
    entities: Sequence[ExtractedEntity],
    relationships: RelationshipExtraction,
) -> str:
    return (
        "第三趟：把已确认关系编译成 Yenz WorkflowPatch。基线已有 start、end 和"
        "e-start-end：用 update_node 为 start/end 写入名称、source、confidence；"
        "删除 e-start-end；新增中间节点和边。不得删除 start/end。边的证据字段名为"
        "source_ref（source/target 保留为端点）。这些边只表达控制流，所有边的"
        "source_port 和 target_port 必须为 null，不得虚构数据端口。审批节点配置"
        "assignee_type=ROLE、assignee_role=EDITOR、timeout_hours=72，并提供批准/驳回"
        "条件边。所有新增/更新节点和边必须携带原文 source 与 high/low confidence。"
        "只返回 Patch 草稿，平台还会执行 Schema 和语义校验，用户确认前不得入库。\n"
        f"应用名={application_name}\n文档名={document_name}\n领域={domain}\n"
        "确认实体="
        + json.dumps(
            [item.model_dump(mode="json") for item in entities],
            ensure_ascii=False,
        )
        + "\n确认关系="
        + relationships.model_dump_json()
        + "\n原文="
        + _segments_for_prompt(segments)
    )


def _validate_domain(domain: str) -> None:
    if domain not in SUPPORTED_DOMAINS:
        raise ValueError("首发仅支持采购审批和财务报销审批场景")
