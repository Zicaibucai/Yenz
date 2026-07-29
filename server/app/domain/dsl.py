from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class NodeType(str, Enum):
    START = "START"
    END = "END"
    LLM = "LLM"
    PROMPT_TEMPLATE = "PROMPT_TEMPLATE"
    CONDITION = "CONDITION"
    TRANSFORM = "TRANSFORM"
    HTTP_REQUEST = "HTTP_REQUEST"
    KNOWLEDGE_SEARCH = "KNOWLEDGE_SEARCH"
    FILE_PARSER = "FILE_PARSER"
    DATA_QUALITY = "DATA_QUALITY"
    HUMAN_APPROVAL = "HUMAN_APPROVAL"
    REPORT_GENERATOR = "REPORT_GENERATOR"
    NOTIFICATION = "NOTIFICATION"
    LOOP = "LOOP"
    SUBWORKFLOW = "SUBWORKFLOW"


class Position(BaseModel):
    x: float
    y: float


class PortSchema(BaseModel):
    name: str
    data_type: str = "any"
    required: bool = False
    description: str = ""


class SourceReference(BaseModel):
    document_name: str = Field(min_length=1, max_length=255)
    page: Optional[int] = Field(default=None, ge=1)
    paragraph: int = Field(ge=1)
    excerpt: str = Field(min_length=1, max_length=200)


class WorkflowNode(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    type: NodeType
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    position: Position
    inputs: List[PortSchema] = Field(default_factory=list)
    outputs: List[PortSchema] = Field(default_factory=list)
    config: Dict[str, Any] = Field(default_factory=dict)
    retry: int = Field(default=0, ge=0, le=5)
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    disabled: bool = False
    source: Optional[SourceReference] = None
    confidence: Optional[Literal["high", "low"]] = None


class WorkflowEdge(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")
    source: str
    target: str
    source_port: Optional[str] = None
    target_port: Optional[str] = None
    condition: Optional[str] = None
    label: Optional[str] = None
    source_ref: Optional[SourceReference] = None
    confidence: Optional[Literal["high", "low"]] = None


class Variable(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    data_type: str = "string"
    default: Any = None
    scope: Literal["application", "environment", "secret"] = "application"
    description: str = ""


class PageComponent(BaseModel):
    id: str
    type: Literal[
        "Text",
        "Heading",
        "Markdown",
        "Form",
        "TextInput",
        "TextArea",
        "FileUpload",
        "Select",
        "Button",
        "Table",
        "MetricCard",
        "Alert",
        "JSONViewer",
        "RunStatus",
        "ApprovalCard",
    ]
    props: Dict[str, Any] = Field(default_factory=dict)
    children: List[str] = Field(default_factory=list)


class PageSchema(BaseModel):
    title: str
    description: str = ""
    layout: Literal["single", "two-column"] = "single"
    components: List[PageComponent] = Field(default_factory=list)


class Permissions(BaseModel):
    run: List[str] = Field(default_factory=lambda: ["ADMIN", "EDITOR", "VIEWER"])
    edit: List[str] = Field(default_factory=lambda: ["ADMIN", "EDITOR"])
    approve: List[str] = Field(default_factory=lambda: ["ADMIN", "EDITOR"])


class TestAssertion(BaseModel):
    path: str
    operator: Literal["equals", "contains", "exists", "gte", "lte"]
    expected: Any = None


class WorkflowTest(BaseModel):
    id: str
    name: str
    input: Dict[str, Any] = Field(default_factory=dict)
    assertions: List[TestAssertion] = Field(default_factory=list)


class DSLMetadata(BaseModel):
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: str = "demo@yenz.ai"
    version: int = 1
    change_summary: str = "初始版本"


class ApplicationInfo(BaseModel):
    name: str
    description: str = ""
    icon: str = "workflow"
    status: Literal["DRAFT", "PUBLISHED", "ARCHIVED"] = "DRAFT"
    app_type: Literal["AI_WORKFLOW", "DATA_APP", "BUSINESS_PROCESS"] = "AI_WORKFLOW"


class Workflow(BaseModel):
    nodes: List[WorkflowNode]
    edges: List[WorkflowEdge]
    entry: str
    exits: List[str]


class ApplicationDSL(BaseModel):
    schema_version: str = "1.0"
    application: ApplicationInfo
    workflow: Workflow
    variables: List[Variable] = Field(default_factory=list)
    page_schema: PageSchema
    permissions: Permissions = Field(default_factory=Permissions)
    tests: List[WorkflowTest] = Field(default_factory=list)
    metadata: DSLMetadata = Field(default_factory=DSLMetadata)

    @model_validator(mode="after")
    def ensure_ids_unique(self) -> "ApplicationDSL":
        node_ids = [node.id for node in self.workflow.nodes]
        edge_ids = [edge.id for edge in self.workflow.edges]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("节点 ID 必须唯一")
        if len(edge_ids) != len(set(edge_ids)):
            raise ValueError("边 ID 必须唯一")
        return self
