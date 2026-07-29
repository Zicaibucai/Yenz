from __future__ import annotations

import hashlib
import json
import re
from collections import deque
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, Set, Tuple

from pydantic import ValidationError

from app.domain.dsl import ApplicationDSL, NodeType
from app.services.dsl_service import validate_semantics

MISSING = object()
REFERENCE_PATTERNS = (
    re.compile(r"\{\{\s*(?:nodes\.)?([A-Za-z][A-Za-z0-9_-]{0,63})\."),
    re.compile(r"\$\.([A-Za-z][A-Za-z0-9_-]{0,63})\."),
)


def _json_value(value: Any) -> Any:
    return None if value is MISSING else deepcopy(value)


def _copy_value(value: Any) -> Any:
    return MISSING if value is MISSING else deepcopy(value)


def _conflict_id(payload: Mapping[str, Any]) -> str:
    stable = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()[:16]


def _text_conflict(
    *,
    conflict_type: str,
    entity_type: str,
    entity_id: str | None,
    field: str,
    base: Any,
    ours: Any,
    theirs: Any,
) -> Dict[str, Any]:
    payload = {
        "category": "TEXT",
        "conflict_type": conflict_type,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "node_id": entity_id if entity_type == "node" else None,
        "field": field,
        "base_value": _json_value(base),
        "ours_value": _json_value(ours),
        "theirs_value": _json_value(theirs),
    }
    return {"id": _conflict_id(payload), **payload}


def _resolution_value(
    conflict: Dict[str, Any],
    resolutions: Mapping[str, Dict[str, Any]],
    ours: Any,
    theirs: Any,
) -> Tuple[Any, bool]:
    resolution = resolutions.get(conflict["id"])
    if not resolution:
        return _copy_value(ours), False
    choice = resolution.get("choice")
    if choice == "ours":
        return _copy_value(ours), True
    if choice == "theirs":
        return _copy_value(theirs), True
    if choice == "custom" and "value" in resolution:
        return deepcopy(resolution["value"]), True
    return _copy_value(ours), False


def _merge_value(
    base: Any,
    ours: Any,
    theirs: Any,
    *,
    entity_type: str,
    entity_id: str | None,
    field: str,
    resolutions: Mapping[str, Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
) -> Any:
    if ours == theirs:
        return _copy_value(ours)
    if ours == base:
        return _copy_value(theirs)
    if theirs == base:
        return _copy_value(ours)
    if isinstance(base, dict) and isinstance(ours, dict) and isinstance(theirs, dict):
        result: Dict[str, Any] = {}
        for key in sorted(set(base) | set(ours) | set(theirs)):
            merged = _merge_value(
                base.get(key, MISSING),
                ours.get(key, MISSING),
                theirs.get(key, MISSING),
                entity_type=entity_type,
                entity_id=entity_id,
                field=f"{field}.{key}" if field else key,
                resolutions=resolutions,
                conflicts=conflicts,
            )
            if merged is not MISSING:
                result[key] = merged
        return result

    conflict = _text_conflict(
        conflict_type="FIELD",
        entity_type=entity_type,
        entity_id=entity_id,
        field=field or "$",
        base=base,
        ours=ours,
        theirs=theirs,
    )
    value, resolved = _resolution_value(conflict, resolutions, ours, theirs)
    conflict["resolved"] = resolved
    conflicts.append(conflict)
    return value


def _merge_entity(
    base: Any,
    ours: Any,
    theirs: Any,
    *,
    entity_type: str,
    entity_id: str,
    resolutions: Mapping[str, Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
) -> Any:
    if ours is MISSING and theirs is MISSING:
        return MISSING
    if base is MISSING:
        if ours is MISSING:
            return deepcopy(theirs)
        if theirs is MISSING:
            return deepcopy(ours)
        return _merge_value(
            {},
            ours,
            theirs,
            entity_type=entity_type,
            entity_id=entity_id,
            field="",
            resolutions=resolutions,
            conflicts=conflicts,
        )
    if ours is MISSING:
        if theirs == base:
            return MISSING
        conflict = _text_conflict(
            conflict_type="DELETE_MODIFY",
            entity_type=entity_type,
            entity_id=entity_id,
            field="$",
            base=base,
            ours=MISSING,
            theirs=theirs,
        )
        value, resolved = _resolution_value(conflict, resolutions, MISSING, theirs)
        conflict["resolved"] = resolved
        conflicts.append(conflict)
        return value
    if theirs is MISSING:
        if ours == base:
            return MISSING
        conflict = _text_conflict(
            conflict_type="DELETE_MODIFY",
            entity_type=entity_type,
            entity_id=entity_id,
            field="$",
            base=base,
            ours=ours,
            theirs=MISSING,
        )
        value, resolved = _resolution_value(conflict, resolutions, ours, MISSING)
        conflict["resolved"] = resolved
        conflicts.append(conflict)
        return value
    return _merge_value(
        base,
        ours,
        theirs,
        entity_type=entity_type,
        entity_id=entity_id,
        field="",
        resolutions=resolutions,
        conflicts=conflicts,
    )


def _merge_entities(
    base_items: Iterable[Dict[str, Any]],
    ours_items: Iterable[Dict[str, Any]],
    theirs_items: Iterable[Dict[str, Any]],
    *,
    entity_type: str,
    resolutions: Mapping[str, Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    base = {item["id"]: item for item in base_items}
    ours = {item["id"]: item for item in ours_items}
    theirs = {item["id"]: item for item in theirs_items}
    merged: List[Dict[str, Any]] = []
    preferred_order = [
        *[item["id"] for item in ours_items],
        *[item["id"] for item in theirs_items],
        *[item["id"] for item in base_items],
    ]
    for entity_id in dict.fromkeys(preferred_order):
        item = _merge_entity(
            base.get(entity_id, MISSING),
            ours.get(entity_id, MISSING),
            theirs.get(entity_id, MISSING),
            entity_type=entity_type,
            entity_id=entity_id,
            resolutions=resolutions,
            conflicts=conflicts,
        )
        if item is not MISSING:
            merged.append(item)
    return merged


def _resolution_map(resolutions: Iterable[Dict[str, Any]] | None) -> Dict[str, Dict[str, Any]]:
    return {
        str(item.get("conflict_id")): item
        for item in resolutions or []
        if item.get("conflict_id")
    }


def three_way_merge(
    base_dsl: Any,
    ours_dsl: Any,
    theirs_dsl: Any,
    resolutions: Iterable[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    base = _raw(base_dsl)
    ours = _raw(ours_dsl)
    theirs = _raw(theirs_dsl)
    resolution_map = _resolution_map(resolutions)
    conflicts: List[Dict[str, Any]] = []

    merged = _merge_value(
        {key: value for key, value in base.items() if key not in {"workflow", "metadata"}},
        {key: value for key, value in ours.items() if key not in {"workflow", "metadata"}},
        {key: value for key, value in theirs.items() if key not in {"workflow", "metadata"}},
        entity_type="dsl",
        entity_id=None,
        field="",
        resolutions=resolution_map,
        conflicts=conflicts,
    )
    base_workflow = base.get("workflow", {})
    ours_workflow = ours.get("workflow", {})
    theirs_workflow = theirs.get("workflow", {})
    merged_workflow = _merge_value(
        {
            key: value
            for key, value in base_workflow.items()
            if key not in {"nodes", "edges"}
        },
        {
            key: value
            for key, value in ours_workflow.items()
            if key not in {"nodes", "edges"}
        },
        {
            key: value
            for key, value in theirs_workflow.items()
            if key not in {"nodes", "edges"}
        },
        entity_type="workflow",
        entity_id=None,
        field="",
        resolutions=resolution_map,
        conflicts=conflicts,
    )
    merged_workflow["nodes"] = _merge_entities(
        base_workflow.get("nodes", []),
        ours_workflow.get("nodes", []),
        theirs_workflow.get("nodes", []),
        entity_type="node",
        resolutions=resolution_map,
        conflicts=conflicts,
    )
    merged_workflow["edges"] = _merge_entities(
        base_workflow.get("edges", []),
        ours_workflow.get("edges", []),
        theirs_workflow.get("edges", []),
        entity_type="edge",
        resolutions=resolution_map,
        conflicts=conflicts,
    )
    merged["workflow"] = merged_workflow
    merged["metadata"] = deepcopy(ours.get("metadata", base.get("metadata", {})))

    semantic = semantic_merge_conflicts(merged, base)
    unresolved = [item for item in conflicts if not item["resolved"]]
    return {
        "merged_dsl": merged,
        "text_conflicts": conflicts,
        "semantic_conflicts": semantic,
        "has_conflicts": bool(unresolved or semantic),
        "all_text_conflicts_resolved": not unresolved,
    }


def semantic_merge_conflicts(candidate_raw: Dict[str, Any], base_raw: Any) -> List[Dict[str, Any]]:
    conflicts: List[Dict[str, Any]] = []
    try:
        candidate = ApplicationDSL.model_validate(candidate_raw)
    except ValidationError as exc:
        for error in exc.errors():
            field = ".".join(str(part) for part in error.get("loc", ())) or "$"
            conflicts.append(
                _semantic_conflict(
                    "SCHEMA",
                    f"合并结果不符合 DSL Schema：{error.get('msg', '字段无效')}",
                    field=field,
                    details={"error_type": error.get("type")},
                )
            )
        return conflicts

    nodes = {node.id: node for node in candidate.workflow.nodes if not node.disabled}
    edges = candidate.workflow.edges
    adjacency: Dict[str, List[str]] = {node_id: [] for node_id in nodes}
    incoming: Dict[str, int] = {node_id: 0 for node_id in nodes}
    for edge in edges:
        if edge.source not in nodes or edge.target not in nodes:
            missing = edge.source if edge.source not in nodes else edge.target
            conflicts.append(
                _semantic_conflict(
                    "DANGLING_REFERENCE",
                    f"边 {edge.id} 引用了不存在或已禁用的节点 {missing}",
                    node_id=missing,
                    edge_id=edge.id,
                    field="source" if edge.source not in nodes else "target",
                )
            )
            continue
        adjacency[edge.source].append(edge.target)
        incoming[edge.target] += 1
        source_port = next(
            (port for port in nodes[edge.source].outputs if port.name == edge.source_port),
            None,
        )
        target_port = next(
            (port for port in nodes[edge.target].inputs if port.name == edge.target_port),
            None,
        )
        if edge.source_port and not source_port:
            conflicts.append(
                _semantic_conflict(
                    "DANGLING_REFERENCE",
                    f"边 {edge.id} 的来源端口 {edge.source_port} 不存在",
                    node_id=edge.source,
                    edge_id=edge.id,
                    field="source_port",
                )
            )
        if edge.target_port and not target_port:
            conflicts.append(
                _semantic_conflict(
                    "DANGLING_REFERENCE",
                    f"边 {edge.id} 的目标端口 {edge.target_port} 不存在",
                    node_id=edge.target,
                    edge_id=edge.id,
                    field="target_port",
                )
            )
        if source_port and target_port and not _types_compatible(
            source_port.data_type, target_port.data_type
        ):
            conflicts.append(
                _semantic_conflict(
                    "TYPE_MISMATCH",
                    (
                        f"边 {edge.id} 类型不匹配："
                        f"{edge.source}.{source_port.name}({source_port.data_type}) → "
                        f"{edge.target}.{target_port.name}({target_port.data_type})"
                    ),
                    node_id=edge.target,
                    edge_id=edge.id,
                    field="ports",
                    details={
                        "source_type": source_port.data_type,
                        "target_type": target_port.data_type,
                    },
                )
            )

    for node in nodes.values():
        for field, referenced_id in _node_references(node.model_dump(mode="json")):
            if referenced_id not in nodes:
                conflicts.append(
                    _semantic_conflict(
                        "DANGLING_REFERENCE",
                        f"节点 {node.id} 的 {field} 引用了不存在的节点 {referenced_id}",
                        node_id=node.id,
                        field=field,
                        details={"referenced_node_id": referenced_id},
                    )
                )

    reachable = _reachable(candidate.workflow.entry, adjacency)
    for node_id in sorted(set(nodes) - reachable):
        conflicts.append(
            _semantic_conflict(
                "ENTRY_UNREACHABLE",
                f"节点 {node_id} 无法从入口 {candidate.workflow.entry} 到达",
                node_id=node_id,
                field="workflow.entry",
            )
        )

    base_cycles = _cycle_signatures(_raw(base_raw))
    for cycle in _find_cycles(adjacency):
        signature = tuple(sorted(cycle))
        if signature in base_cycles:
            continue
        if _is_controlled_cycle(cycle, nodes, edges):
            continue
        conflicts.append(
            _semantic_conflict(
                "CYCLE",
                f"合并后产生未受 LOOP 节点控制的环：{' → '.join(cycle)}",
                node_id=cycle[0],
                field="workflow.edges",
                details={"cycle": cycle},
            )
        )

    for node in nodes.values():
        if node.type != NodeType.HUMAN_APPROVAL:
            continue
        outgoing_count = len(adjacency.get(node.id, []))
        reject_target = node.config.get("reject_target")
        reasons = []
        if incoming.get(node.id, 0) == 0:
            reasons.append("没有上游")
        if outgoing_count == 0 and node.id not in candidate.workflow.exits:
            reasons.append("没有批准后的下游")
        if reject_target and reject_target not in nodes:
            reasons.append(f"驳回目标 {reject_target} 不存在")
        if reject_target and reject_target in nodes and reject_target not in reachable:
            reasons.append(f"驳回目标 {reject_target} 不可达")
        if reasons:
            conflicts.append(
                _semantic_conflict(
                    "APPROVAL_CHAIN_BROKEN",
                    f"审批链 {node.id} 断裂：" + "；".join(reasons),
                    node_id=node.id,
                    field="config.reject_target",
                )
            )

    validation = validate_semantics(candidate)
    known_messages = {item["message"] for item in conflicts}
    for error in validation.errors:
        if any(error in message or message in error for message in known_messages):
            continue
        conflicts.append(_semantic_conflict("VALIDATION", error))
    return _deduplicate(conflicts)


def _semantic_conflict(
    semantic_type: str,
    message: str,
    *,
    node_id: str | None = None,
    edge_id: str | None = None,
    field: str | None = None,
    details: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    payload = {
        "category": "SEMANTIC",
        "semantic_type": semantic_type,
        "node_id": node_id,
        "edge_id": edge_id,
        "field": field,
        "message": message,
        "details": details or {},
    }
    return {"id": _conflict_id(payload), **payload}


def _types_compatible(source: str, target: str) -> bool:
    if source == target or "any" in {source, target}:
        return True
    numeric = {"integer", "number", "float"}
    return source in numeric and target in numeric


def _node_references(raw: Dict[str, Any]) -> Iterable[Tuple[str, str]]:
    ignored_fields = {"id", "name", "description", "type"}

    def walk(value: Any, path: str) -> Iterable[Tuple[str, str]]:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else key
                if key in ignored_fields and not path:
                    continue
                if key in {"reject_target", "source_node", "source_node_id", "node_id"} and isinstance(
                    child, str
                ):
                    yield child_path, child
                yield from walk(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                yield from walk(child, f"{path}[{index}]")
        elif isinstance(value, str):
            for pattern in REFERENCE_PATTERNS:
                for match in pattern.finditer(value):
                    yield path, match.group(1)

    seen: Set[Tuple[str, str]] = set()
    for reference in walk(raw, ""):
        if reference not in seen:
            seen.add(reference)
            yield reference


def _reachable(entry: str, adjacency: Mapping[str, List[str]]) -> Set[str]:
    reached: Set[str] = set()
    queue = deque([entry]) if entry in adjacency else deque()
    while queue:
        current = queue.popleft()
        if current in reached:
            continue
        reached.add(current)
        queue.extend(adjacency.get(current, []))
    return reached


def _find_cycles(adjacency: Mapping[str, List[str]]) -> List[List[str]]:
    cycles: List[List[str]] = []
    visited: Set[str] = set()
    active: List[str] = []
    active_set: Set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in active_set:
            index = active.index(node_id)
            cycles.append([*active[index:], node_id])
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
    unique: Dict[Tuple[str, ...], List[str]] = {}
    for cycle in cycles:
        signature = tuple(sorted(set(cycle)))
        unique.setdefault(signature, cycle)
    return list(unique.values())


def _cycle_signatures(raw: Dict[str, Any]) -> Set[Tuple[str, ...]]:
    workflow = raw.get("workflow", {})
    node_ids = {
        item["id"] for item in workflow.get("nodes", []) if not item.get("disabled", False)
    }
    adjacency = {node_id: [] for node_id in node_ids}
    for edge in workflow.get("edges", []):
        if edge.get("source") in node_ids and edge.get("target") in node_ids:
            adjacency[edge["source"]].append(edge["target"])
    return {tuple(sorted(set(cycle))) for cycle in _find_cycles(adjacency)}


def _is_controlled_cycle(
    cycle: List[str],
    nodes: Mapping[str, Any],
    edges: Iterable[Any],
) -> bool:
    if any(nodes[node_id].type == NodeType.LOOP for node_id in cycle if node_id in nodes):
        return True
    cycle_pairs = set(zip(cycle, cycle[1:]))
    return any(
        (edge.source, edge.target) in cycle_pairs
        and edge.source in nodes
        and nodes[edge.source].type == NodeType.HUMAN_APPROVAL
        and "rejected" in (edge.condition or "").lower()
        for edge in edges
    )


def _deduplicate(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for item in items:
        if item["id"] not in seen:
            seen.add(item["id"])
            result.append(item)
    return result


def _raw(value: Any) -> Dict[str, Any]:
    if isinstance(value, ApplicationDSL):
        return value.model_dump(mode="json")
    return deepcopy(value)
