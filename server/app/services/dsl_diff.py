from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Dict, Iterable, List

from app.domain.dsl import ApplicationDSL

MISSING = object()


def _plain(value: Any) -> Dict[str, Any]:
    if isinstance(value, ApplicationDSL):
        return value.model_dump(mode="json")
    return deepcopy(value)


def _field_changes(before: Any, after: Any, prefix: str = "") -> List[Dict[str, Any]]:
    if isinstance(before, dict) and isinstance(after, dict):
        changes: List[Dict[str, Any]] = []
        for key in sorted(set(before) | set(after)):
            path = f"{prefix}.{key}" if prefix else key
            left = before.get(key, MISSING)
            right = after.get(key, MISSING)
            if left is MISSING:
                changes.append({"field": path, "before": None, "after": deepcopy(right)})
            elif right is MISSING:
                changes.append({"field": path, "before": deepcopy(left), "after": None})
            else:
                changes.extend(_field_changes(left, right, path))
        return changes
    if before != after:
        return [{"field": prefix or "$", "before": deepcopy(before), "after": deepcopy(after)}]
    return []


def _entity_diff(
    before_items: Iterable[Dict[str, Any]], after_items: Iterable[Dict[str, Any]]
) -> Dict[str, Any]:
    before = {item["id"]: item for item in before_items}
    after = {item["id"]: item for item in after_items}
    added = [deepcopy(after[item_id]) for item_id in sorted(set(after) - set(before))]
    removed = [deepcopy(before[item_id]) for item_id in sorted(set(before) - set(after))]
    modified: List[Dict[str, Any]] = []
    for item_id in sorted(set(before) & set(after)):
        changes = _field_changes(before[item_id], after[item_id])
        if changes:
            modified.append(
                {
                    "id": item_id,
                    "name": after[item_id].get("name")
                    or after[item_id].get("label")
                    or item_id,
                    "changes": changes,
                }
            )
    return {"added": added, "removed": removed, "modified": modified}


def structured_diff(before_dsl: Any, after_dsl: Any) -> Dict[str, Any]:
    before = _plain(before_dsl)
    after = _plain(after_dsl)
    node_diff = _entity_diff(
        before.get("workflow", {}).get("nodes", []),
        after.get("workflow", {}).get("nodes", []),
    )
    edge_diff = _entity_diff(
        before.get("workflow", {}).get("edges", []),
        after.get("workflow", {}).get("edges", []),
    )
    workflow_before = {
        "entry": before.get("workflow", {}).get("entry"),
        "exits": before.get("workflow", {}).get("exits", []),
    }
    workflow_after = {
        "entry": after.get("workflow", {}).get("entry"),
        "exits": after.get("workflow", {}).get("exits", []),
    }
    document_before = {
        key: value
        for key, value in before.items()
        if key not in {"workflow", "metadata"}
    }
    document_after = {
        key: value
        for key, value in after.items()
        if key not in {"workflow", "metadata"}
    }
    workflow_changes = _field_changes(workflow_before, workflow_after)
    document_changes = _field_changes(document_before, document_after)
    counts = {
        "nodes_added": len(node_diff["added"]),
        "nodes_removed": len(node_diff["removed"]),
        "nodes_modified": len(node_diff["modified"]),
        "edges_added": len(edge_diff["added"]),
        "edges_removed": len(edge_diff["removed"]),
        "edges_modified": len(edge_diff["modified"]),
        "other_fields_modified": len(workflow_changes) + len(document_changes),
    }
    return {
        "nodes": node_diff,
        "edges": edge_diff,
        "workflow_changes": workflow_changes,
        "document_changes": document_changes,
        "counts": counts,
        "empty": not any(counts.values()),
    }


def readable_change_summary(
    before_dsl: Any, after_dsl: Any, hint: str = "", *, max_length: int = 500
) -> str:
    diff = structured_diff(before_dsl, after_dsl)
    fragments: List[str] = []
    nodes = diff["nodes"]
    edges = diff["edges"]
    if nodes["added"]:
        fragments.append("新增节点 " + "、".join(item["name"] for item in nodes["added"][:3]))
    if nodes["removed"]:
        fragments.append("删除节点 " + "、".join(item["name"] for item in nodes["removed"][:3]))
    if nodes["modified"]:
        labels = []
        for item in nodes["modified"][:3]:
            fields = "、".join(change["field"] for change in item["changes"][:2])
            labels.append(f"{item['name']}（{fields}）")
        fragments.append("修改节点 " + "；".join(labels))
    if edges["added"]:
        fragments.append(f"新增 {len(edges['added'])} 条边")
    if edges["removed"]:
        fragments.append(f"删除 {len(edges['removed'])} 条边")
    if edges["modified"]:
        fragments.append(f"修改 {len(edges['modified'])} 条边")
    other_count = len(diff["workflow_changes"]) + len(diff["document_changes"])
    if other_count:
        fragments.append(f"修改 {other_count} 个流程级字段")
    automatic = "；".join(fragments) or "DSL 内容无变化"
    summary = f"{hint.strip()}｜{automatic}" if hint.strip() and hint.strip() != automatic else automatic
    return summary[:max_length]


def normalized_json(dsl: Any) -> str:
    raw = _plain(dsl)
    return json.dumps(raw, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
