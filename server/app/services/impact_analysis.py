from __future__ import annotations

import hashlib
import json
import re
from collections import deque
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, Set, Tuple

from app.domain.dsl import ApplicationDSL
from app.domain.patches import WorkflowPatch
from app.services.dsl_diff import structured_diff

REFERENCE_PATTERNS = (
    re.compile(r"\{\{\s*(?:nodes\.)?([A-Za-z][A-Za-z0-9_-]{0,63})\."),
    re.compile(r"\$\.([A-Za-z][A-Za-z0-9_-]{0,63})(?:\.|\[|$)"),
    re.compile(r"\b([A-Za-z][A-Za-z0-9_-]{0,63})\.outputs?\.[A-Za-z]"),
)
NODE_REFERENCE_KEYS = {
    "source_node",
    "source_node_id",
    "target_node",
    "target_node_id",
    "reject_target",
}


def analyze_impact(
    before_dsl: Any,
    after_dsl: Any | None = None,
    *,
    patch: WorkflowPatch | None = None,
    environments: Iterable[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    before = _raw(before_dsl)
    after = _raw(after_dsl) if after_dsl is not None else _project_patch(before, patch)
    diff = structured_diff(before, after)
    before_nodes = _nodes(before)
    after_nodes = _nodes(after)

    changed: Dict[str, str] = {}
    for item in diff["nodes"]["added"]:
        changed[item["id"]] = "ADDED"
    for item in diff["nodes"]["removed"]:
        changed[item["id"]] = "DELETED"
    for item in diff["nodes"]["modified"]:
        changed[item["id"]] = "MODIFIED"

    edge_seeds: Set[str] = set()
    edge_changes: List[Dict[str, Any]] = []
    for change_type, items in (
        ("ADDED", diff["edges"]["added"]),
        ("DELETED", diff["edges"]["removed"]),
    ):
        for edge in items:
            edge_seeds.update(
                item for item in (edge.get("source"), edge.get("target")) if item
            )
            edge_changes.append(
                {
                    "id": edge["id"],
                    "change_type": change_type,
                    "source": edge.get("source"),
                    "target": edge.get("target"),
                    "changed_fields": [],
                }
            )
    for item in diff["edges"]["modified"]:
        before_edge = _edge(before, item["id"])
        after_edge = _edge(after, item["id"])
        edge_seeds.update(
            value
            for edge in (before_edge, after_edge)
            for value in (edge.get("source"), edge.get("target"))
            if value
        )
        edge_changes.append(
            {
                "id": item["id"],
                "change_type": "MODIFIED",
                "source": after_edge.get("source"),
                "target": after_edge.get("target"),
                "changed_fields": [change["field"] for change in item["changes"]],
            }
        )

    seeds = set(changed) | edge_seeds
    adjacency = _union_adjacency(before, after)
    distances = _downstream_distances(seeds, adjacency)
    affected_nodes: List[Dict[str, Any]] = []
    for node_id, distance in sorted(distances.items(), key=lambda item: (item[1], item[0])):
        node = after_nodes.get(node_id) or before_nodes.get(node_id) or {"id": node_id}
        direct_change = node_id in changed
        reason = (
            f"节点{_change_label(changed[node_id])}"
            if direct_change
            else "连线端点变更"
            if node_id in edge_seeds and distance == 0
            else "位于变更节点下游"
        )
        affected_nodes.append(
            {
                "id": node_id,
                "name": node.get("name", node_id),
                "type": node.get("type", "UNKNOWN"),
                "distance": distance,
                "direct_change": direct_change,
                "change_type": changed.get(node_id),
                "reason": reason,
            }
        )

    changed_node_ids = set(changed)
    references = _references_to_changed_nodes(before, after, changed_node_ids)
    affected_tests = _affected_tests(before, after, changed_node_ids)
    introduced_cycles = _introduced_cycles(before, after)
    affected_environments = [
        {
            "id": item.get("id"),
            "name": item.get("name") or item.get("environment") or "未命名环境",
            "version_id": item.get("version_id"),
            "access_type": item.get("access_type"),
        }
        for item in environments
    ]
    approval_nodes = [
        item for item in affected_nodes if item.get("type") == "HUMAN_APPROVAL"
    ]
    risk = _risk(
        len(affected_nodes),
        approval_nodes=approval_nodes,
        introduced_cycles=introduced_cycles,
    )
    changed_nodes = [
        {
            "id": node_id,
            "name": (after_nodes.get(node_id) or before_nodes.get(node_id) or {}).get(
                "name", node_id
            ),
            "type": (after_nodes.get(node_id) or before_nodes.get(node_id) or {}).get(
                "type", "UNKNOWN"
            ),
            "change_type": change_type,
        }
        for node_id, change_type in sorted(changed.items())
    ]
    report = {
        "report_id": _report_id(before, after),
        "changed_nodes": changed_nodes,
        "changed_edges": edge_changes,
        "affected_nodes": affected_nodes,
        "references": references,
        "environments": affected_environments,
        "tests": affected_tests,
        "graph_findings": {"introduced_cycles": introduced_cycles},
        "risk": risk,
        "diff_counts": diff["counts"],
    }
    report["summary"] = _summary(report)
    return report


def _project_patch(before: Dict[str, Any], patch: WorkflowPatch | None) -> Dict[str, Any]:
    after = deepcopy(before)
    if patch is None:
        return after
    nodes = after.setdefault("workflow", {}).setdefault("nodes", [])
    edges = after["workflow"].setdefault("edges", [])
    for operation in patch.operations:
        if operation.op == "add_node" and operation.node:
            nodes.append(operation.node.model_dump(mode="json"))
        elif operation.op == "delete_node" and operation.node_id:
            nodes[:] = [item for item in nodes if item.get("id") != operation.node_id]
            edges[:] = [
                item
                for item in edges
                if item.get("source") != operation.node_id
                and item.get("target") != operation.node_id
            ]
        elif operation.op == "update_node" and operation.node_id:
            node = next(
                (item for item in nodes if item.get("id") == operation.node_id), None
            )
            if node:
                for key, value in operation.changes.items():
                    if key == "config" and isinstance(value, dict):
                        node["config"] = {**node.get("config", {}), **deepcopy(value)}
                    else:
                        node[key] = deepcopy(value)
        elif operation.op == "add_edge" and operation.edge:
            edges.append(operation.edge.model_dump(mode="json"))
        elif operation.op == "delete_edge" and operation.edge_id:
            edges[:] = [item for item in edges if item.get("id") != operation.edge_id]
        elif operation.op == "update_edge" and operation.edge_id:
            edge = next(
                (item for item in edges if item.get("id") == operation.edge_id), None
            )
            if edge:
                edge.update(deepcopy(operation.changes))
    return after


def _nodes(raw: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        item["id"]: item
        for item in raw.get("workflow", {}).get("nodes", [])
        if item.get("id")
    }


def _edge(raw: Dict[str, Any], edge_id: str) -> Dict[str, Any]:
    return next(
        (
            item
            for item in raw.get("workflow", {}).get("edges", [])
            if item.get("id") == edge_id
        ),
        {},
    )


def _adjacency(raw: Dict[str, Any]) -> Dict[str, List[str]]:
    nodes = set(_nodes(raw))
    adjacency = {node_id: [] for node_id in nodes}
    for edge in raw.get("workflow", {}).get("edges", []):
        source = edge.get("source")
        target = edge.get("target")
        if source in nodes and target in nodes:
            adjacency[source].append(target)
    return adjacency


def _union_adjacency(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, List[str]]:
    left = _adjacency(before)
    right = _adjacency(after)
    result: Dict[str, List[str]] = {}
    for node_id in set(left) | set(right):
        result[node_id] = sorted(set(left.get(node_id, [])) | set(right.get(node_id, [])))
    return result


def _downstream_distances(
    seeds: Set[str], adjacency: Mapping[str, List[str]]
) -> Dict[str, int]:
    distances = {node_id: 0 for node_id in seeds}
    queue = deque(sorted(seeds))
    while queue:
        current = queue.popleft()
        for target in adjacency.get(current, []):
            next_distance = distances[current] + 1
            if target not in distances or next_distance < distances[target]:
                distances[target] = next_distance
                queue.append(target)
    return distances


def _references_to_changed_nodes(
    before: Dict[str, Any],
    after: Dict[str, Any],
    changed_node_ids: Set[str],
) -> List[Dict[str, Any]]:
    references: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for state, raw in (("before", before), ("after", after)):
        for node in raw.get("workflow", {}).get("nodes", []):
            for path, value, referenced_id in _scan_references(
                node.get("config", {}), changed_node_ids, "config"
            ):
                key = ("node", str(node.get("id")), path, referenced_id)
                references[key] = {
                    "owner_type": "node",
                    "owner_id": node.get("id"),
                    "owner_name": node.get("name"),
                    "field": path,
                    "referenced_node_id": referenced_id,
                    "value": value,
                    "present_in": sorted(
                        set(references.get(key, {}).get("present_in", [])) | {state}
                    ),
                }
        for variable in raw.get("variables", []):
            for path, value, referenced_id in _scan_references(
                variable, changed_node_ids, "variable"
            ):
                key = ("variable", str(variable.get("name")), path, referenced_id)
                references[key] = {
                    "owner_type": "variable",
                    "owner_id": variable.get("name"),
                    "owner_name": variable.get("name"),
                    "field": path,
                    "referenced_node_id": referenced_id,
                    "value": value,
                    "present_in": sorted(
                        set(references.get(key, {}).get("present_in", [])) | {state}
                    ),
                }
        for component in raw.get("page_schema", {}).get("components", []):
            for path, value, referenced_id in _scan_references(
                component.get("props", {}), changed_node_ids, "props"
            ):
                key = ("page_component", str(component.get("id")), path, referenced_id)
                references[key] = {
                    "owner_type": "page_component",
                    "owner_id": component.get("id"),
                    "owner_name": component.get("id"),
                    "field": path,
                    "referenced_node_id": referenced_id,
                    "value": value,
                    "present_in": sorted(
                        set(references.get(key, {}).get("present_in", [])) | {state}
                    ),
                }
    return sorted(
        references.values(),
        key=lambda item: (
            str(item["referenced_node_id"]),
            str(item["owner_type"]),
            str(item["owner_id"]),
            str(item["field"]),
        ),
    )


def _affected_tests(
    before: Dict[str, Any], after: Dict[str, Any], changed_node_ids: Set[str]
) -> List[Dict[str, Any]]:
    tests: Dict[str, Dict[str, Any]] = {}
    for state, raw in (("before", before), ("after", after)):
        for test in raw.get("tests", []):
            matches = list(_scan_references(test, changed_node_ids, "test"))
            if not matches:
                continue
            test_id = str(test.get("id", test.get("name", "unnamed")))
            current = tests.setdefault(
                test_id,
                {
                    "id": test.get("id"),
                    "name": test.get("name", test_id),
                    "referenced_node_ids": [],
                    "fields": [],
                    "present_in": [],
                },
            )
            current["referenced_node_ids"] = sorted(
                set(current["referenced_node_ids"])
                | {referenced_id for _, _, referenced_id in matches}
            )
            current["fields"] = sorted(
                set(current["fields"]) | {path for path, _, _ in matches}
            )
            current["present_in"] = sorted(set(current["present_in"]) | {state})
    return [tests[key] for key in sorted(tests)]


def _scan_references(
    value: Any,
    target_node_ids: Set[str],
    path: str,
) -> Iterable[Tuple[str, str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            if (
                key in NODE_REFERENCE_KEYS
                and isinstance(child, str)
                and child in target_node_ids
            ):
                yield child_path, child, child
            yield from _scan_references(child, target_node_ids, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _scan_references(child, target_node_ids, f"{path}[{index}]")
    elif isinstance(value, str):
        for pattern in REFERENCE_PATTERNS:
            for match in pattern.finditer(value):
                if match.group(1) in target_node_ids:
                    yield path, value, match.group(1)


def _introduced_cycles(
    before: Dict[str, Any], after: Dict[str, Any]
) -> List[Dict[str, Any]]:
    before_cycles = {
        _cycle_signature(cycle) for cycle in _find_cycles(_adjacency(before))
    }
    result = []
    for cycle in _find_cycles(_adjacency(after)):
        signature = _cycle_signature(cycle)
        if signature not in before_cycles:
            result.append({"nodes": cycle, "edges": [list(pair) for pair in signature]})
    return sorted(result, key=lambda item: json.dumps(item, ensure_ascii=False))


def _find_cycles(adjacency: Mapping[str, List[str]]) -> List[List[str]]:
    cycles: List[List[str]] = []
    stack: List[str] = []
    stack_set: Set[str] = set()
    visited: Set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in stack_set:
            start = stack.index(node_id)
            cycles.append([*stack[start:], node_id])
            return
        if node_id in visited:
            return
        visited.add(node_id)
        stack.append(node_id)
        stack_set.add(node_id)
        for target in adjacency.get(node_id, []):
            visit(target)
        stack.pop()
        stack_set.remove(node_id)

    for node_id in sorted(adjacency):
        visit(node_id)
    unique: Dict[Tuple[Tuple[str, str], ...], List[str]] = {}
    for cycle in cycles:
        unique.setdefault(_cycle_signature(cycle), cycle)
    return list(unique.values())


def _cycle_signature(cycle: List[str]) -> Tuple[Tuple[str, str], ...]:
    return tuple(sorted(zip(cycle, cycle[1:])))


def _risk(
    affected_node_count: int,
    *,
    approval_nodes: List[Dict[str, Any]],
    introduced_cycles: List[Dict[str, Any]],
) -> Dict[str, Any]:
    reasons = []
    if approval_nodes:
        reasons.append(
            "涉及审批节点：" + "、".join(item["name"] for item in approval_nodes)
        )
    if introduced_cycles:
        reasons.append(f"产生 {len(introduced_cycles)} 个新循环引用")
    if affected_node_count >= 8:
        reasons.append(f"波及 {affected_node_count} 个节点（阈值 ≥ 8）")
    elif affected_node_count >= 3:
        reasons.append(f"波及 {affected_node_count} 个节点（阈值 3–7）")
    else:
        reasons.append(f"波及 {affected_node_count} 个节点（阈值 ≤ 2）")
    if approval_nodes or introduced_cycles or affected_node_count >= 8:
        level = "HIGH"
    elif affected_node_count >= 3:
        level = "MEDIUM"
    else:
        level = "LOW"
    return {
        "level": level,
        "affected_node_count": affected_node_count,
        "approval_involved": bool(approval_nodes),
        "reasons": reasons,
    }


def _summary(report: Dict[str, Any]) -> str:
    risk = report["risk"]
    return (
        f"{risk['level']} 风险：直接变更 {len(report['changed_nodes'])} 个节点、"
        f"{len(report['changed_edges'])} 条边，波及 {len(report['affected_nodes'])} 个节点；"
        f"发现 {len(report['references'])} 处引用、{len(report['tests'])} 个测试、"
        f"{len(report['environments'])} 个已绑定环境。"
    )


def _report_id(before: Dict[str, Any], after: Dict[str, Any]) -> str:
    payload = json.dumps(
        {"before": before, "after": after},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _change_label(change_type: str) -> str:
    return {"ADDED": "新增", "DELETED": "删除", "MODIFIED": "修改"}.get(
        change_type, change_type
    )


def _raw(value: Any) -> Dict[str, Any]:
    if isinstance(value, ApplicationDSL):
        return value.model_dump(mode="json")
    return deepcopy(value or {})
