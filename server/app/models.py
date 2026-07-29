import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def uuid4_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UUIDTimestampMixin:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SoftDeleteMixin:
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class User(UUIDTimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Workspace(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(100), unique=True)


class WorkspaceMember(UUIDTimestampMixin, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="VIEWER")
    workspace: Mapped[Workspace] = relationship()
    user: Mapped[User] = relationship()


class Project(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "projects"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default="#1d4ed8")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Application(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "applications"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    app_type: Mapped[str] = mapped_column(String(40), default="AI_WORKFLOW")
    status: Mapped[str] = mapped_column(String(30), default="DRAFT")
    current_version_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("workflow_versions.id", use_alter=True), nullable=True
    )
    current_branch_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("branches.id", use_alter=True), nullable=True
    )
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class WorkflowVersion(UUIDTimestampMixin, Base):
    __tablename__ = "workflow_versions"
    __table_args__ = (UniqueConstraint("application_id", "version_number"),)

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    branch_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("branches.id", use_alter=True), nullable=True, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer)
    dsl: Mapped[dict[str, Any]] = mapped_column(JSON)
    change_summary: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)


class Branch(UUIDTimestampMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("application_id", "name"),)

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    base_version_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("workflow_versions.id", use_alter=True), nullable=True
    )
    head_version_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("workflow_versions.id", use_alter=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class WorkflowVersionParent(UUIDTimestampMixin, Base):
    __tablename__ = "workflow_version_parents"
    __table_args__ = (
        UniqueConstraint("version_id", "parent_version_id"),
        UniqueConstraint("version_id", "parent_order"),
    )

    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_versions.id"), index=True)
    parent_version_id: Mapped[str] = mapped_column(
        ForeignKey("workflow_versions.id"), index=True
    )
    parent_order: Mapped[int] = mapped_column(Integer, default=0)


class PublishedApp(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "published_apps"

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_versions.id"))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    access_type: Mapped[str] = mapped_column(String(20), default="INTERNAL")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    published_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Environment(UUIDTimestampMixin, Base):
    __tablename__ = "environments"
    __table_args__ = (UniqueConstraint("application_id", "name"),)

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    name: Mapped[str] = mapped_column(String(20))
    display_name: Mapped[str] = mapped_column(String(50))
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    current_version_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("workflow_versions.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    access_type: Mapped[str] = mapped_column(String(20), default="INTERNAL")
    model_provider_mode: Mapped[str] = mapped_column(String(20), default="WORKSPACE")
    model_provider_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("model_providers.id"), nullable=True
    )
    variables: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Deployment(UUIDTimestampMixin, Base):
    __tablename__ = "deployments"

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    environment_id: Mapped[str] = mapped_column(ForeignKey("environments.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_versions.id"), index=True)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    approval_status: Mapped[str] = mapped_column(String(30), default="PENDING")
    status: Mapped[str] = mapped_column(String(30), default="PENDING_APPROVAL")
    action: Mapped[str] = mapped_column(String(20), default="DEPLOY")
    source_deployment_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("deployments.id"), nullable=True
    )
    knowledge_snapshot_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("knowledge_snapshots.id"), nullable=True
    )
    access_type: Mapped[str] = mapped_column(String(20), default="INTERNAL")
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deployed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Run(UUIDTimestampMixin, Base):
    __tablename__ = "runs"

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_versions.id"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    environment_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("environments.id"), nullable=True, index=True
    )
    knowledge_snapshot_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("knowledge_snapshots.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), default="PENDING")
    mode: Mapped[str] = mapped_column(String(20), default="FORMAL")
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    output_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    current_node_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class NodeRun(UUIDTimestampMixin, Base):
    __tablename__ = "node_runs"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    node_id: Mapped[str] = mapped_column(String(100))
    node_type: Mapped[str] = mapped_column(String(50))
    node_name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(30))
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    output_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ApprovalTask(UUIDTimestampMixin, Base):
    __tablename__ = "approval_tasks"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    node_id: Mapped[str] = mapped_column(String(100))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDING")
    title: Mapped[str] = mapped_column(String(200))
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    risk_summary: Mapped[str] = mapped_column(Text, default="")
    output_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    original_output: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    modified_output: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    assignment_type: Mapped[str] = mapped_column(String(30), default="ROLE")
    assigned_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    assigned_role: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    timeout_hours: Mapped[int] = mapped_column(Integer, default=72)
    due_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    overdue_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    overdue_marked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decision_comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_by: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class DocumentModelingSession(UUIDTimestampMixin, Base):
    __tablename__ = "document_modeling_sessions"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    application_name: Mapped[str] = mapped_column(String(160))
    domain: Mapped[str] = mapped_column(String(30))
    document_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    storage_path: Mapped[str] = mapped_column(String(500))
    document_sha256: Mapped[str] = mapped_column(String(64))
    segments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    entities: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    confirmed_entities: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(
        JSON, nullable=True
    )
    relationships: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    confirmed_relationships: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True
    )
    patch_draft: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    preview_dsl: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    validation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="UPLOADED")
    last_error: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    application_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("applications.id"), nullable=True
    )


class KnowledgeDocument(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "knowledge_documents"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    source_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    split_strategy: Mapped[str] = mapped_column(String(30), default="PARAGRAPH")
    chunk_size: Mapped[int] = mapped_column(Integer, default=800)
    overlap: Mapped[int] = mapped_column(Integer, default=100)
    status: Mapped[str] = mapped_column(String(30), default="READY")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    indexed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class KnowledgeChunk(UUIDTimestampMixin, Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)

    document_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_documents.id"), index=True
    )
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    heading_path: Mapped[list[str]] = mapped_column(JSON, default=list)
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class KnowledgeSnapshot(UUIDTimestampMixin, Base):
    __tablename__ = "knowledge_snapshots"

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_versions.id"), index=True)
    documents: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    chunks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    sha256: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class ModelProviderRecord(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "model_providers"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider: Mapped[str] = mapped_column(String(50), default="deepseek")
    display_name: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(500))
    model: Mapped[str] = mapped_column(String(100))
    fast_model: Mapped[str] = mapped_column(String(100))
    encrypted_api_key: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_test_success: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    last_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class ToolRecord(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "tools"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    tool_type: Mapped[str] = mapped_column(String(50), default="HTTP")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class FileRecord(UUIDTimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "files"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255), unique=True)
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))


class AuditLog(UUIDTimestampMixin, Base):
    __tablename__ = "audit_logs"

    workspace_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("workspaces.id"), nullable=True, index=True
    )
    actor_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource_type: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class ModelCall(UUIDTimestampMixin, Base):
    __tablename__ = "model_calls"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(80))
    success: Mapped[bool] = mapped_column(Boolean)
    latency_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error_category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
