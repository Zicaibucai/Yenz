import os

import pytest

from app.domain.dsl import ApplicationDSL
from app.domain.patches import PatchOperation, WorkflowPatch
from app.services.dsl_service import apply_patch, validate_semantics
from app.services.model_provider import get_model_provider
from app.services.templates import data_quality_dsl
from app.services.vibe import normalize_vibe_patch, plan_vibe_change

LIVE_KEY = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""


@pytest.mark.skipif(not LIVE_KEY, reason="需要真实 LLM_API_KEY / DEEPSEEK_API_KEY")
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


def test_vibe_normalizes_business_role_and_chinese_rejection_condition() -> None:
    dsl = ApplicationDSL.model_validate(data_quality_dsl())
    raw_patch = WorkflowPatch(
        operations=[
            PatchOperation(
                op="update_node",
                node_id="approval",
                changes={
                    "config": {
                        "assignee_type": "ROLE",
                        "assignee_role": "财务总监",
                    }
                },
            ),
            PatchOperation(
                op="update_edge",
                edge_id="e7",
                changes={"condition": "审批结果为驳回", "label": "驳回后修改"},
            ),
        ],
        summary="指定财务总监审批并保留驳回回退",
    )

    patch = normalize_vibe_patch(dsl, raw_patch)
    config = patch.operations[0].changes["config"]
    assert config["assignee_role"] == "ADMIN"
    assert config["business_role"] == "财务总监"
    assert patch.operations[1].changes["condition"] == "approval == 'rejected'"
    assert any("平台审批权限映射为 ADMIN" in warning for warning in patch.warnings)

    updated = apply_patch(dsl, patch)
    assert validate_semantics(updated).valid


@pytest.mark.asyncio
async def test_vibe_retries_once_after_semantic_validation_failure() -> None:
    dsl = ApplicationDSL.model_validate(data_quality_dsl())
    responses = [
        WorkflowPatch(
            operations=[
                PatchOperation(
                    op="update_edge",
                    edge_id="e6",
                    changes={"target": "missing_node"},
                )
            ],
            summary="首次无效结果",
        ),
        WorkflowPatch(
            operations=[
                PatchOperation(
                    op="update_node",
                    node_id="approval",
                    changes={"name": "财务总监审批"},
                )
            ],
            summary="修复后的有效结果",
        ),
    ]

    class ScriptedProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.messages: list[list[dict[str, str]]] = []

        async def structured_output(self, messages, schema, *, fast=False):
            self.messages.append(messages)
            result = responses[self.calls]
            self.calls += 1
            return result

    provider = ScriptedProvider()
    patch = await plan_vibe_change(dsl, "将审批节点改名", provider)  # type: ignore[arg-type]

    assert provider.calls == 2
    assert patch.summary == "修复后的有效结果"
    assert "语义校验错误" in provider.messages[1][-1]["content"]
    assert validate_semantics(apply_patch(dsl, patch)).valid
