from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator

from app.domain.dsl import WorkflowEdge, WorkflowNode


class PatchOperation(BaseModel):
    op: str
    node: Optional[WorkflowNode] = None
    edge: Optional[WorkflowEdge] = None
    node_id: Optional[str] = None
    edge_id: Optional[str] = None
    changes: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_payload(self) -> "PatchOperation":
        requirements = {
            "add_node": self.node is not None,
            "add_edge": self.edge is not None,
            "delete_node": bool(self.node_id),
            "delete_edge": bool(self.edge_id),
            "update_node": bool(self.node_id) and bool(self.changes),
            "update_edge": bool(self.edge_id) and bool(self.changes),
        }
        if self.op not in requirements:
            raise ValueError(f"不支持的 Patch 操作: {self.op}")
        if not requirements[self.op]:
            raise ValueError(f"Patch 操作 {self.op} 缺少必需字段")
        return self


class WorkflowPatch(BaseModel):
    operations: List[PatchOperation] = Field(min_length=1, max_length=30)
    summary: str = Field(min_length=1, max_length=500)
    warnings: List[str] = Field(default_factory=list)


class VibePlanRequest(BaseModel):
    instruction: str = Field(min_length=2, max_length=2000)


class VibeApplyRequest(BaseModel):
    patch: WorkflowPatch
    instruction: str = Field(default="", max_length=2000)
