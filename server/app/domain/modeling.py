from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.domain.dsl import NodeType, SourceReference
from app.domain.patches import WorkflowPatch


class DocumentSegment(BaseModel):
    page: Optional[int] = Field(default=None, ge=1)
    paragraph: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=4000)


class ExtractedEntity(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    category: Literal["role", "threshold", "system", "document_type"]
    name: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=500)
    confidence: Literal["high", "low"]
    source: SourceReference


class EntityExtraction(BaseModel):
    domain: Literal["procurement", "reimbursement"]
    items: List[ExtractedEntity] = Field(min_length=1, max_length=80)


class FlowStep(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    name: str = Field(min_length=1, max_length=160)
    action: str = Field(min_length=1, max_length=500)
    actor_entity_id: Optional[str] = None
    node_type: NodeType
    confidence: Literal["high", "low"]
    source: SourceReference


class FlowRelation(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")
    source_step_id: str
    target_step_id: str
    label: Optional[str] = Field(default=None, max_length=100)
    condition: Optional[str] = Field(default=None, max_length=500)
    confidence: Literal["high", "low"]
    source: SourceReference


class RelationshipExtraction(BaseModel):
    steps: List[FlowStep] = Field(min_length=2, max_length=30)
    relations: List[FlowRelation] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_graph_references(self) -> "RelationshipExtraction":
        step_ids = [item.id for item in self.steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError("流转步骤 ID 必须唯一")
        known = set(step_ids)
        for relation in self.relations:
            if relation.source_step_id not in known:
                raise ValueError(f"关系 {relation.id} 的来源步骤不存在")
            if relation.target_step_id not in known:
                raise ValueError(f"关系 {relation.id} 的目标步骤不存在")
        return self


class ModelingPatchDraft(BaseModel):
    patch: WorkflowPatch

