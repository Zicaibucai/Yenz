import pytest

from app.domain.dsl import ApplicationDSL
from app.domain.patches import PatchOperation, WorkflowPatch
from app.services.dsl_service import apply_patch, validate_semantics
from app.services.model_provider import get_model_provider
from app.services.templates import data_quality_dsl
from app.services.vibe import plan_vibe_change


@pytest.mark.asyncio
async def test_deepseek_vibe_returns_valid_structured_patch() -> None:
    dsl = ApplicationDSL.model_validate(data_quality_dsl())
    provider = get_model_provider()
    try:
        patch = await plan_vibe_change(
            dsl,
            "在报告生成后增加项目经理审批，驳回后回到报告节点。",
            provider,
        )
    finally:
        await provider.aclose()
    assert patch.operations
    updated = apply_patch(dsl, patch)
    assert validate_semantics(updated).valid
    approvals = [node for node in updated.workflow.nodes if node.type.value == "HUMAN_APPROVAL"]
    assert any("项目经理" in node.name for node in approvals)
    project_approval_ids = {node.id for node in approvals if "项目经理" in node.name}
    assert any(
        node.config.get("reject_target") == "report"
        for node in approvals
        if node.id in project_approval_ids
    ) or any(
        edge.source in project_approval_ids
        and edge.target == "report"
        and "rejected" in (edge.condition or "")
        for edge in updated.workflow.edges
    )


def test_patch_rejects_forbidden_field_and_invalid_graph() -> None:
    dsl = ApplicationDSL.model_validate(data_quality_dsl())
    forbidden = WorkflowPatch(
        operations=[
            PatchOperation(op="update_node", node_id="report", changes={"type": "HTTP_REQUEST"})
        ],
        summary="非法修改节点类型",
    )
    with pytest.raises(ValueError, match="禁止修改"):
        apply_patch(dsl, forbidden)

    delete_report = WorkflowPatch(
        operations=[PatchOperation(op="delete_node", node_id="report")],
        summary="删除关键报告节点",
    )
    with pytest.raises(ValueError):
        apply_patch(dsl, delete_report)
