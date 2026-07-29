import re
from typing import Any, Dict, Optional

from langgraph.graph import END, START, StateGraph

from app.domain.dsl import ApplicationDSL, WorkflowEdge
from app.services.event_broker import EventBroker
from app.services.nodes import GraphState, NodeExecutor


def _path_value(data: Dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.removeprefix("$.").split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def edge_matches(edge: WorkflowEdge, state: GraphState) -> bool:
    condition = (edge.condition or "").strip()
    if not condition:
        return True
    data = {**state.get("input", {}), **state.get("data", {}), **state}
    match = re.fullmatch(
        r"([A-Za-z_$][A-Za-z0-9_$.]*)\s*(==|!=|>=|<=|>|<)\s*['\"]?([^'\"]+)['\"]?",
        condition,
    )
    if not match:
        return False
    key, operator, raw_expected = match.groups()
    actual = _path_value(data, key) if key.startswith("$.") else data.get(key)
    if raw_expected.lower() in {"true", "false"}:
        expected: Any = raw_expected.lower() == "true"
    else:
        try:
            expected = float(raw_expected)
            actual = float(actual)
        except (TypeError, ValueError):
            expected = raw_expected
    return {
        "==": actual == expected,
        "!=": actual != expected,
        ">=": actual >= expected,
        "<=": actual <= expected,
        ">": actual > expected,
        "<": actual < expected,
    }[operator]


def compile_workflow(
    dsl: ApplicationDSL,
    run_id: str,
    broker: EventBroker,
    checkpointer: Optional[Any] = None,
) -> Any:
    builder = StateGraph(GraphState)
    executor = NodeExecutor(run_id, dsl, broker)
    active_nodes = {node.id: node for node in dsl.workflow.nodes if not node.disabled}
    for node in active_nodes.values():
        builder.add_node(node.id, executor.build(node))
    builder.add_edge(START, dsl.workflow.entry)

    outgoing: Dict[str, list[WorkflowEdge]] = {node_id: [] for node_id in active_nodes}
    for edge in dsl.workflow.edges:
        if edge.source in active_nodes and edge.target in active_nodes:
            outgoing[edge.source].append(edge)

    for source, edges in outgoing.items():
        if not edges:
            continue
        if any(edge.condition for edge in edges):
            targets = {edge.target: edge.target for edge in edges}

            def route(state: GraphState, candidates: list[WorkflowEdge] = edges) -> str:
                for candidate in candidates:
                    if edge_matches(candidate, state):
                        return candidate.target
                raise ValueError("没有满足条件的工作流分支")

            builder.add_conditional_edges(source, route, targets)
        else:
            for edge in edges:
                builder.add_edge(source, edge.target)
    for exit_id in dsl.workflow.exits:
        builder.add_edge(exit_id, END)
    return builder.compile(checkpointer=checkpointer)
