from typing import Any, Dict, Optional, cast

from app.domain.dsl import ApplicationDSL, NodeType
from app.domain.patches import WorkflowPatch
from app.services.dsl_service import apply_patch
from app.services.model_provider import ModelProvider

_PLATFORM_ROLES = {"ADMIN", "EDITOR", "VIEWER"}
_REJECTION_WORDS = ("rejected", "reject", "denied", "驳回", "拒绝", "不通过")
_APPROVAL_WORDS = ("approved", "approve", "批准", "同意", "通过")


def _outcome_condition(condition: Any, label: Any) -> Optional[str]:
    text = f"{condition or ''} {label or ''}".lower()
    if any(word in text for word in _REJECTION_WORDS):
        return "approval == 'rejected'"
    if any(word in text for word in _APPROVAL_WORDS):
        return "approval == 'approved'"
    return None


def normalize_vibe_patch(dsl: ApplicationDSL, patch: WorkflowPatch) -> WorkflowPatch:
    """Normalize model-authored business terms into executable DSL conventions."""
    normalized = patch.model_copy(deep=True)
    node_types = {node.id: node.type for node in dsl.workflow.nodes}
    node_configs: Dict[str, Dict[str, Any]] = {
        node.id: dict(node.config) for node in dsl.workflow.nodes
    }
    edge_values: Dict[str, Dict[str, Any]] = {
        edge.id: edge.model_dump(mode="json") for edge in dsl.workflow.edges
    }
    warnings = list(normalized.warnings)

    for operation in normalized.operations:
        if operation.op == "add_node" and operation.node:
            node_types[operation.node.id] = operation.node.type
            node_configs[operation.node.id] = operation.node.config
        elif operation.op == "update_node" and operation.node_id:
            config_changes = operation.changes.get("config")
            if isinstance(config_changes, dict):
                node_configs[operation.node_id] = {
                    **node_configs.get(operation.node_id, {}),
                    **config_changes,
                }

    for operation in normalized.operations:
        node_id: Optional[str] = None
        config: Optional[Dict[str, Any]] = None
        if (
            operation.op == "add_node"
            and operation.node
            and operation.node.type == NodeType.HUMAN_APPROVAL
        ):
            node_id = operation.node.id
            config = operation.node.config
        elif (
            operation.op == "update_node"
            and operation.node_id
            and node_types.get(operation.node_id) == NodeType.HUMAN_APPROVAL
            and isinstance(operation.changes.get("config"), dict)
        ):
            node_id = operation.node_id
            config = operation.changes["config"]
        if not node_id or config is None:
            continue

        effective = node_configs.get(node_id, {})
        assignment_type = str(
            effective.get(
                "assignee_type",
                effective.get("assignment_type", "ROLE"),
            )
        ).upper()
        if assignment_type != "ROLE":
            continue
        raw_role = str(effective.get("assignee_role", "EDITOR")).strip()
        if raw_role.upper() in _PLATFORM_ROLES:
            config["assignee_role"] = raw_role.upper()
            continue
        if raw_role:
            config.setdefault("business_role", raw_role)
        config["assignee_role"] = "ADMIN"
        node_configs[node_id] = {**effective, **config}
        warnings.append(
            f"业务职务“{raw_role}”已保留为 business_role；"
            "平台审批权限映射为 ADMIN，请在确认前核对实际审批人。"
        )

    for operation in normalized.operations:
        if operation.op == "add_edge" and operation.edge:
            edge_values[operation.edge.id] = operation.edge.model_dump(mode="json")
        elif operation.op == "update_edge" and operation.edge_id:
            edge_values[operation.edge_id] = {
                **edge_values.get(operation.edge_id, {}),
                **operation.changes,
            }

    for operation in normalized.operations:
        values: Optional[Dict[str, Any]] = None
        if operation.op == "add_edge" and operation.edge:
            values = edge_values[operation.edge.id]
        elif operation.op == "update_edge" and operation.edge_id:
            values = edge_values.get(operation.edge_id)
        if not values or node_types.get(values.get("source")) != NodeType.HUMAN_APPROVAL:
            continue

        reject_target = node_configs.get(str(values["source"]), {}).get("reject_target")
        condition = (
            "approval == 'rejected'"
            if reject_target and values.get("target") == reject_target
            else _outcome_condition(values.get("condition"), values.get("label"))
        )
        if not condition:
            continue
        if operation.op == "add_edge" and operation.edge:
            operation.edge.condition = condition
        else:
            operation.changes["condition"] = condition
        values["condition"] = condition

    normalized.warnings = list(dict.fromkeys(warnings))
    return normalized


async def plan_vibe_change(
    dsl: ApplicationDSL, instruction: str, provider: ModelProvider
) -> WorkflowPatch:
    """Ask the configured DeepSeek provider for a schema-constrained workflow patch."""
    payload = {
        "schema_version": dsl.schema_version,
        "application": dsl.application.model_dump(mode="json"),
        "workflow": {
            "entry": dsl.workflow.entry,
            "exits": dsl.workflow.exits,
            "nodes": [node.model_dump(mode="json") for node in dsl.workflow.nodes],
            "edges": [edge.model_dump(mode="json") for edge in dsl.workflow.edges],
        },
        "variables": [variable.model_dump(mode="json") for variable in dsl.variables],
        "tests": [test.model_dump(mode="json") for test in dsl.tests],
    }
    messages = [
        {
            "role": "user",
            "content": (
                "你正在为企业流程生成结构化 WorkflowPatch。"
                "只能修改用户明确要求的内容，不得输出完整 DSL。"
                "operations 只允许 add_node、add_edge、delete_node、delete_edge、"
                "update_node、update_edge；引用的节点和边 ID 必须来自当前 DSL，"
                "新增 ID 必须唯一。新增审批或条件时必须保持入口到出口可达。"
                "\n必须遵守以下可执行 DSL 约定："
                "\n1. HUMAN_APPROVAL 的 assignee_type=ROLE 时，assignee_role 只能是"
                " ADMIN、EDITOR、VIEWER。财务总监、项目经理等是业务职务，写入"
                " config.business_role；高管审批默认映射 ADMIN。"
                "\n2. 审批批准边条件必须写成 approval == 'approved'，驳回边必须写成"
                " approval == 'rejected'；驳回边目标必须与 config.reject_target 一致。"
                "规范驳回边形成的回退环是允许的，不要为此新增 LOOP 节点。"
                "\n3. 数值判断使用可执行表达式，例如 $.amount >= 1000000 和"
                " $.amount < 1000000，不得把中文说明当作 condition。"
                "\n4. 用户在“某节点之后/之前”提到的是定位锚点，不代表要求新增该节点。"
                "若 DSL 中没有同名节点，禁止臆造锚点；应复用职责最接近的现有节点，"
                "并在 warnings 说明映射。已有等价条件节点必须复用，禁止重复创建。"
                "\n5. 插入节点时应删除被替代的直连边，并补齐所有新连线；"
                "只修改完成用户请求所必需的节点和边。"
                f"\n当前 DSL：{payload}"
                f"\n用户修改请求：{instruction}"
            ),
        }
    ]
    last_error: Optional[ValueError] = None
    for attempt in range(2):
        result = await provider.structured_output(
            messages,
            WorkflowPatch,
            fast=False,
        )
        patch = normalize_vibe_patch(dsl, cast(WorkflowPatch, result))
        try:
            apply_patch(dsl, patch)
            return patch
        except ValueError as exc:
            last_error = exc
            if attempt == 0:
                messages.extend(
                    [
                        {
                            "role": "assistant",
                            "content": patch.model_dump_json(),
                        },
                        {
                            "role": "user",
                            "content": (
                                "上述 Patch 未通过确定性语义校验，请根据错误修复 Patch。"
                                "只修复必要操作，仍需遵守用户的修改范围，不得新增无关节点。"
                                f"\n语义校验错误：{exc}"
                            ),
                        },
                    ]
                )
    raise ValueError(f"AI Patch 连续两次未通过语义校验：{last_error}")
