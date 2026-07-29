from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserResponse(ORMModel):
    id: str
    email: str
    name: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
    workspace_id: str


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    color: str = "#1d4ed8"


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)
    color: Optional[str] = None


class ProjectResponse(ORMModel):
    id: str
    workspace_id: str
    name: str
    description: str
    color: str
    created_at: datetime
    updated_at: datetime


class AppCreate(BaseModel):
    project_id: str
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    app_type: str = "AI_WORKFLOW"
    template: Optional[str] = None
    prompt: Optional[str] = None


class AppUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[str] = None


class AppResponse(ORMModel):
    id: str
    workspace_id: str
    project_id: str
    name: str
    description: str
    app_type: str
    status: str
    current_version_id: Optional[str]
    current_branch_id: Optional[str]
    created_at: datetime
    updated_at: datetime


class RunCreate(BaseModel):
    input: Dict[str, Any] = Field(default_factory=dict)
    mode: str = "FORMAL"


class RunResponse(ORMModel):
    id: str
    application_id: str
    version_id: str
    environment_id: Optional[str]
    knowledge_snapshot_id: Optional[str]
    status: str
    mode: str
    input_data: Dict[str, Any]
    output_data: Dict[str, Any]
    state_data: Dict[str, Any]
    error: Optional[str]
    current_node_id: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]


class ApprovalDecision(BaseModel):
    comment: str = Field(default="", max_length=2000)
    changes: Dict[str, Any] = Field(default_factory=dict)
    modified_output: Any = None


class RunResume(BaseModel):
    decision: Optional[str] = Field(default=None, pattern=r"^(approved|rejected)$")
    comment: str = Field(default="", max_length=2000)
    changes: Dict[str, Any] = Field(default_factory=dict)


class ModelProviderCreate(BaseModel):
    provider: str = Field(default="deepseek", pattern=r"^(deepseek|openai|qwen|ollama|custom)$")
    display_name: str = "DeepSeek"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-pro"
    fast_model: str = "deepseek-v4-flash"
    api_key: Optional[str] = None


class ToolCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tool_type: str = "HTTP"
    config: Dict[str, Any] = Field(default_factory=dict)


class BranchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    from_version_id: str


class MergeResolution(BaseModel):
    conflict_id: str
    choice: Literal["ours", "theirs", "custom"]
    value: Any = None


class MergeRequest(BaseModel):
    source_branch_id: str
    target_branch_id: str
    resolutions: List[MergeResolution] = Field(default_factory=list)
    summary: str = Field(default="", max_length=500)


class EnvironmentUpdate(BaseModel):
    access_type: Optional[Literal["INTERNAL", "PUBLIC"]] = None
    model_provider_mode: Optional[Literal["WORKSPACE", "CUSTOM"]] = None
    model_provider_id: Optional[str] = None
    variables: Optional[Dict[str, Any]] = None


class DeploymentRequest(BaseModel):
    version_id: Optional[str] = None
    access_type: Optional[Literal["INTERNAL", "PUBLIC"]] = None
    freeze_knowledge: bool = False


class DeploymentApproval(BaseModel):
    comment: str = Field(default="", max_length=2000)


class PromotionRequest(BaseModel):
    source_environment_id: str
    access_type: Optional[Literal["INTERNAL", "PUBLIC"]] = None
    freeze_knowledge: bool = False


class RollbackRequest(BaseModel):
    version_id: str
    access_type: Optional[Literal["INTERNAL", "PUBLIC"]] = None
    freeze_knowledge: bool = False
