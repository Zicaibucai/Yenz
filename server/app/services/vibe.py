from typing import cast

from app.domain.dsl import ApplicationDSL
from app.domain.patches import WorkflowPatch
from app.services.model_provider import ModelProvider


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
    result = await provider.structured_output(
        [
            {
                "role": "user",
                "content": (
                    "你正在为企业流程生成结构化 WorkflowPatch。"
                    "只能修改用户明确要求的内容，不得输出完整 DSL。"
                    "operations 只允许 add_node、add_edge、delete_node、delete_edge、"
                    "update_node、update_edge；引用的节点和边 ID 必须来自当前 DSL，"
                    "新增 ID 必须唯一。新增审批或条件时必须保持入口到出口可达，"
                    "保留批准与驳回语义，并在 warnings 中说明风险。"
                    f"\n当前 DSL：{payload}"
                    f"\n用户修改请求：{instruction}"
                ),
            }
        ],
        WorkflowPatch,
        fast=False,
    )
    return cast(WorkflowPatch, result)
