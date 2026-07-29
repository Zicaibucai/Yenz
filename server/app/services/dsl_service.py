import re
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from pydantic import ValidationError

from app.domain.dsl import ApplicationDSL, NodeType
from app.domain.patches import WorkflowPatch


class DSLValidationResult:
    def __init__(self, errors: Optional[List[str]] = None, warnings: Optional[List[str]] = None):
        self.errors = errors or []
        self.warnings = warnings or []

    @property
    def valid(self) -> bool:
        return not self.errors

    def as_dict(self) -> Dict[str, Any]:
        return {"valid": self.valid, "errors": self.errors, "warnings": self.warnings}


def validate_semantics(dsl: ApplicationDSL) -> DSLValidationResult:
    errors: List[str] = []
    warnings: List[str] = []
    nodes = {node.id: node for node in dsl.workflow.nodes if not node.disabled}
    starts = [node for node in nodes.values() if node.type == NodeType.START]
    ends = [node for node in nodes.values() if node.type == NodeType.END]

    if len(starts) != 1:
        errors.append("工作流必须且只能包含一个 Start 节点")
    if not ends:
        errors.append("工作流至少需要一个 End 节点")
    if dsl.workflow.entry not in nodes:
        errors.append("入口节点不存在或已禁用")
    for exit_id in dsl.workflow.exits:
        if exit_id not in nodes:
            errors.append(f"出口节点不存在或已禁用: {exit_id}")

    adjacency: Dict[str, List[str]] = {node_id: [] for node_id in nodes}
    incoming: Dict[str, int] = {node_id: 0 for node_id in nodes}
    for edge in dsl.workflow.edges:
        if edge.source not in nodes:
            errors.append(f"边 {edge.id} 的来源节点不存在")
            continue
        if edge.target not in nodes:
            errors.append(f"边 {edge.id} 的目标节点不存在")
            continue
        adjacency[edge.source].append(edge.target)
        incoming[edge.target] += 1
        source_node = nodes[edge.source]
        target_node = nodes[edge.target]
        source_port = next(
            (port for port in source_node.outputs if port.name == edge.source_port),
            None,
        )
        target_port = next(
            (port for port in target_node.inputs if port.name == edge.target_port),
            None,
        )
        if edge.source_port and not source_port:
            errors.append(f"边 {edge.id} 的来源端口不存在: {edge.source_port}")
        if edge.target_port and not target_port:
            errors.append(f"边 {edge.id} 的目标端口不存在: {edge.target_port}")
        if (
            source_port
            and target_port
            and not _types_compatible(source_port.data_type, target_port.data_type)
        ):
            errors.append(
                f"边 {edge.id} 的端口类型不匹配: "
                f"{source_port.data_type} -> {target_port.data_type}"
            )

    reachable: Set[str] = set()
    queue = deque([dsl.workflow.entry]) if dsl.workflow.entry in nodes else deque()
    while queue:
        current = queue.popleft()
        if current in reachable:
            continue
        reachable.add(current)
        queue.extend(adjacency.get(current, []))
    unreachable = sorted(set(nodes) - reachable)
    if unreachable:
        errors.append(f"存在无法从入口到达的节点: {', '.join(unreachable)}")

    for node in nodes.values():
        if node.type != NodeType.START and incoming.get(node.id, 0) == 0:
            warnings.append(f"节点“{node.name}”没有上游连接")
        if node.type == NodeType.CONDITION:
            condition_edges = [edge for edge in dsl.workflow.edges if edge.source == node.id]
            if len(condition_edges) < 2:
                errors.append(f"条件节点“{node.name}”至少需要两个分支")
            if any(not edge.condition for edge in condition_edges):
                errors.append(f"条件节点“{node.name}”的所有出边都必须配置条件")
        if node.type == NodeType.HUMAN_APPROVAL:
            reject_target = node.config.get("reject_target")
            if reject_target and reject_target not in nodes:
                errors.append(f"审批节点“{node.name}”的驳回目标不存在")
            if reject_target and not any(
                edge.source == node.id
                and edge.target == reject_target
                and "rejected" in (edge.condition or "").lower()
                for edge in dsl.workflow.edges
            ):
                errors.append(f"审批节点“{node.name}”的驳回链路未连接")
            if not adjacency.get(node.id) and node.id not in dsl.workflow.exits:
                errors.append(f"审批节点“{node.name}”没有批准后的下游")
            assignment_type = str(
                node.config.get(
                    "assignee_type",
                    node.config.get("assignment_type", "ROLE"),
                )
            ).upper()
            if assignment_type not in {"FIXED_USER", "ROLE", "REQUESTER_SELECT"}:
                errors.append(f"审批节点“{node.name}”的审批人策略无效")
            if assignment_type == "FIXED_USER" and not node.config.get(
                "assignee_user_id"
            ):
                errors.append(f"审批节点“{node.name}”缺少固定审批人")
            if assignment_type == "ROLE" and str(
                node.config.get("assignee_role", "EDITOR")
            ).upper() not in {"ADMIN", "EDITOR", "VIEWER"}:
                errors.append(f"审批节点“{node.name}”的审批角色无效")
            try:
                timeout_hours = int(node.config.get("timeout_hours", 72))
            except (TypeError, ValueError):
                timeout_hours = 0
            if not 1 <= timeout_hours <= 8760:
                errors.append(f"审批节点“{node.name}”的超时小时数必须在 1–8760 之间")
        if node.type == NodeType.HTTP_REQUEST:
            warnings.append(f"HTTP 节点“{node.name}”运行前将执行 SSRF 安全检查")

        for field, reference in _node_references(node.model_dump(mode="json")):
            if reference not in nodes:
                errors.append(f"节点“{node.name}”的 {field} 引用了不存在的节点 {reference}")

    for cycle in _find_cycles(adjacency):
        if not _is_controlled_cycle(cycle, nodes, dsl.workflow.edges):
            errors.append(f"图中存在未受 LOOP 节点控制的环: {' -> '.join(cycle)}")

    return DSLValidationResult(errors=errors, warnings=warnings)


def _types_compatible(source: str, target: str) -> bool:
    if source == target or "any" in {source, target}:
        return True
    numeric = {"integer", "number", "float"}
    return source in numeric and target in numeric


def _node_references(raw: Dict[str, Any]) -> List[tuple[str, str]]:
    references: List[tuple[str, str]] = []
    patterns = (
        re.compile(r"\{\{\s*(?:nodes\.)?([A-Za-z][A-Za-z0-9_-]{0,63})\."),
        re.compile(r"\$\.([A-Za-z][A-Za-z0-9_-]{0,63})\."),
    )

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else key
                if key in {"reject_target", "source_node", "source_node_id"} and isinstance(
                    child, str
                ):
                    references.append((child_path, child))
                walk(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
        elif isinstance(value, str):
            for pattern in patterns:
                references.extend((path, match.group(1)) for match in pattern.finditer(value))

    walk(raw.get("config", {}), "config")
    return list(dict.fromkeys(references))


def _find_cycles(adjacency: Dict[str, List[str]]) -> List[List[str]]:
    cycles: List[List[str]] = []
    visited: Set[str] = set()
    active: List[str] = []
    active_set: Set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in active_set:
            start = active.index(node_id)
            cycles.append([*active[start:], node_id])
            return
        if node_id in visited:
            return
        visited.add(node_id)
        active.append(node_id)
        active_set.add(node_id)
        for target in adjacency.get(node_id, []):
            visit(target)
        active.pop()
        active_set.remove(node_id)

    for node_id in adjacency:
        visit(node_id)
    unique: Dict[tuple[str, ...], List[str]] = {}
    for cycle in cycles:
        unique.setdefault(tuple(sorted(set(cycle))), cycle)
    return list(unique.values())


def _is_controlled_cycle(
    cycle: List[str],
    nodes: Dict[str, Any],
    edges: List[Any],
) -> bool:
    if any(nodes[node_id].type == NodeType.LOOP for node_id in cycle if node_id in nodes):
        return True
    cycle_pairs = set(zip(cycle, cycle[1:]))
    return any(
        (edge.source, edge.target) in cycle_pairs
        and nodes.get(edge.source)
        and nodes[edge.source].type == NodeType.HUMAN_APPROVAL
        and "rejected" in (edge.condition or "").lower()
        for edge in edges
    )


def migrate_dsl(raw: Dict[str, Any]) -> Dict[str, Any]:
    migrated = deepcopy(raw)
    version = str(migrated.get("schema_version", "0.9"))
    if version == "0.9":
        migrated["schema_version"] = "1.0"
        migrated.setdefault(
            "permissions", {"run": ["ADMIN"], "edit": ["ADMIN"], "approve": ["ADMIN"]}
        )
    if migrated.get("schema_version") != "1.0":
        raise ValueError(f"不支持的 DSL 版本: {migrated.get('schema_version')}")
    return migrated


def parse_and_validate(raw: Dict[str, Any]) -> tuple[Optional[ApplicationDSL], DSLValidationResult]:
    try:
        dsl = ApplicationDSL.model_validate(migrate_dsl(raw))
    except (ValidationError, ValueError) as exc:
        return None, DSLValidationResult(errors=[str(exc)])
    return dsl, validate_semantics(dsl)


def apply_patch(dsl: ApplicationDSL, patch: WorkflowPatch) -> ApplicationDSL:
    raw = dsl.model_dump(mode="json")
    nodes: List[Dict[str, Any]] = raw["workflow"]["nodes"]
    edges: List[Dict[str, Any]] = raw["workflow"]["edges"]

    for operation in patch.operations:
        if operation.op == "add_node" and operation.node:
            nodes.append(operation.node.model_dump(mode="json"))
        elif operation.op == "add_edge" and operation.edge:
            edges.append(operation.edge.model_dump(mode="json"))
        elif operation.op == "delete_node" and operation.node_id:
            nodes[:] = [node for node in nodes if node["id"] != operation.node_id]
            edges[:] = [
                edge
                for edge in edges
                if edge["source"] != operation.node_id and edge["target"] != operation.node_id
            ]
            raw["workflow"]["exits"] = [
                item for item in raw["workflow"]["exits"] if item != operation.node_id
            ]
        elif operation.op == "delete_edge" and operation.edge_id:
            edges[:] = [edge for edge in edges if edge["id"] != operation.edge_id]
        elif operation.op == "update_node" and operation.node_id:
            target = next((node for node in nodes if node["id"] == operation.node_id), None)
            if target is None:
                raise ValueError(f"节点不存在: {operation.node_id}")
            for key, value in operation.changes.items():
                if key not in {
                    "name",
                    "description",
                    "position",
                    "config",
                    "retry",
                    "timeout_seconds",
                    "disabled",
                    "source",
                    "confidence",
                }:
                    raise ValueError(f"禁止修改节点字段: {key}")
                if key == "config" and isinstance(value, dict):
                    target["config"] = {**target.get("config", {}), **value}
                else:
                    target[key] = value
        elif operation.op == "update_edge" and operation.edge_id:
            target_edge = next((edge for edge in edges if edge["id"] == operation.edge_id), None)
            if target_edge is None:
                raise ValueError(f"边不存在: {operation.edge_id}")
            for key, value in operation.changes.items():
                if key not in {
                    "source",
                    "target",
                    "condition",
                    "label",
                    "source_port",
                    "target_port",
                    "source_ref",
                    "confidence",
                }:
                    raise ValueError(f"禁止修改边字段: {key}")
                target_edge[key] = value

    raw["metadata"]["updated_at"] = datetime.now(timezone.utc).isoformat()
    raw["metadata"]["version"] = int(raw["metadata"].get("version", 1)) + 1
    raw["metadata"]["change_summary"] = patch.summary
    candidate = ApplicationDSL.model_validate(raw)
    result = validate_semantics(candidate)
    if not result.valid:
        raise ValueError("；".join(result.errors))
    return candidate


def dsl_json_schema() -> Dict[str, Any]:
    return ApplicationDSL.model_json_schema()
