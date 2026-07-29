from app.domain.dsl import ApplicationDSL, WorkflowEdge
from app.services.compiler import compile_workflow, edge_matches
from app.services.event_broker import EventBroker
from app.services.templates import data_quality_dsl


def test_langgraph_compiler_builds_real_graph() -> None:
    dsl = ApplicationDSL.model_validate(data_quality_dsl())
    graph = compile_workflow(dsl, "compile-only", EventBroker())
    nodes = set(graph.get_graph().nodes)
    assert {"__start__", "start", "quality_check", "approval", "end", "__end__"} <= nodes


def test_condition_edge_selection() -> None:
    approved = WorkflowEdge(
        id="approval-ok",
        source="approval",
        target="notify",
        condition="approval == 'approved'",
    )
    rejected = WorkflowEdge(
        id="approval-reject",
        source="approval",
        target="report",
        condition="approval == 'rejected'",
    )
    assert edge_matches(approved, {"data": {"approval": "approved"}})
    assert not edge_matches(rejected, {"data": {"approval": "approved"}})
