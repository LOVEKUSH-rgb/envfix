from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, JSON, UniqueConstraint, Float, Text, Index, CheckConstraint, LargeBinary, text
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from database import Base

class Organization(Base):
    __tablename__ = "organizations"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    plan = Column(String(20), nullable=False, default="free")
    subscription_status = Column(String(30), nullable=False, default="inactive")
    stripe_customer_id = Column(String(255), nullable=True, unique=True)
    stripe_subscription_id = Column(String(255), nullable=True, unique=True)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    admin_api_key = Column(String, unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    teams = relationship("Team", back_populates="organization")

class Team(Base):
    __tablename__ = "teams"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    api_key = Column(String, unique=True, index=True, nullable=False)
    api_key_hash = Column(String(64), nullable=True, unique=True, index=True)
    avg_manual_fix_minutes = Column(Integer, nullable=False, default=18)
    hourly_rate = Column(Integer, nullable=False, default=75)
    plan = Column(String, nullable=False, default="trial")
    trial_events_limit = Column(Integer, nullable=False, default=100)
    trial_started_at = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    organization = relationship("Organization", back_populates="teams")
    events = relationship("Event", back_populates="team")
    doctor_scans = relationship("DoctorScan", back_populates="team")

class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    error_type = Column(String, nullable=False)
    provider_used = Column(String, nullable=False)
    was_cache_hit = Column(Boolean, nullable=False, default=False)
    fix_applied = Column(Boolean, nullable=False, default=False)
    fix_worked = Column(Boolean, nullable=True)
    installation_id = Column(String, nullable=True)
    redacted_secrets_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    team = relationship("Team", back_populates="events")

class DoctorScan(Base):
    __tablename__ = "doctor_scans"
    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    installation_id = Column(String, nullable=False)
    is_clean = Column(Boolean, nullable=False)
    check_results = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    team = relationship("Team", back_populates="doctor_scans")

class CommunityFix(Base):
    __tablename__ = "community_fixes"
    id = Column(Integer, primary_key=True, index=True)
    error_signature = Column(String, index=True, nullable=False)
    category = Column(String, index=True, nullable=False)
    fix_command = Column(String, nullable=False)
    success_count = Column(Integer, default=0, nullable=False)
    failure_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(320), unique=True, index=True, nullable=False)
    full_name = Column(String(120), nullable=False)
    password_hash = Column(String(256), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    email_verified = Column(Boolean, nullable=False, default=False)
    auth_version = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (UniqueConstraint("user_id", "org_id", name="uq_user_org_membership"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False, default="member")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    user = relationship("User")
    organization = relationship("Organization")


class StripeWebhookEvent(Base):
    __tablename__ = "stripe_webhook_events"
    event_id = Column(String(255), primary_key=True)
    event_type = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class OrganizationInvitation(Base):
    __tablename__ = "organization_invitations"
    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(320), nullable=False, index=True)
    role = Column(String(20), nullable=False, default="member")
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    organization = relationship("Organization")


class EmailActionToken(Base):
    __tablename__ = "email_action_tokens"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = Column(String(30), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    user = relationship("User")


class AgentTask(Base):
    """Durable workspace-scoped request for work performed by an agent runtime."""
    __tablename__ = "agent_tasks"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_agent_task_workspace_idempotency"),
    )

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_connection_id = Column(String(36), ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    skill_package_id = Column(String(36), ForeignKey("skill_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(160), nullable=False)
    goal = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="queued", index=True)
    context_json = Column(JSON, nullable=False, default=dict)
    orchestration_enabled = Column(Boolean, nullable=False, default=False)
    free_only = Column(Boolean, nullable=False, default=False)
    model_override = Column(String(120), nullable=True)
    memory_enabled = Column(Boolean, nullable=False, default=False)
    memory_limit = Column(Integer, nullable=False, default=8)
    memory_query = Column(String(500), nullable=True)
    memory_categories_json = Column(JSON, nullable=False, default=list)
    budget_limit_usd = Column(Float, nullable=True)
    max_steps = Column(Integer, nullable=False, default=25)
    max_attempts = Column(Integer, nullable=False, default=3)
    attempt_count = Column(Integer, nullable=False, default=0)
    result_json = Column(JSON, nullable=True)
    error_summary = Column(Text, nullable=True)
    idempotency_key = Column(String(128), nullable=True)
    worker_id = Column(String(128), nullable=True, index=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    events = relationship("AgentTaskEvent", back_populates="task", cascade="all, delete-orphan", order_by="AgentTaskEvent.id")


class AgentTaskDeadLetter(Base):
    """One durable operator-visible record for a task that exhausted execution attempts."""
    __tablename__ = "agent_task_dead_letters"
    __table_args__ = (UniqueConstraint("task_id", name="uq_agent_task_dead_letter_task"),)

    id = Column(String(36), primary_key=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    failure_reason = Column(Text, nullable=False)
    failure_source = Column(String(40), nullable=False)
    attempt_count = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="open", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AgentTaskApproval(Base):
    """Immutable, task-scoped human decision for one model-requested action."""
    __tablename__ = "agent_task_approvals"
    __table_args__ = (UniqueConstraint("task_id", "step_key", name="uq_agent_task_approval_step"),)

    id = Column(String(36), primary_key=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    step_key = Column(String(120), nullable=False)
    tool_name = Column(String(120), nullable=False)
    arguments_json = Column(JSON, nullable=False, default=dict)
    summary = Column(String(500), nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class AgentTaskCheckpoint(Base):
    """Bounded durable output from one completed workflow step."""
    __tablename__ = "agent_task_checkpoints"
    __table_args__ = (
        UniqueConstraint("task_id", "step_key", name="uq_task_checkpoint_step_key"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    step_key = Column(String(120), nullable=False)
    step_index = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="completed")
    output_json = Column(JSON, nullable=False, default=dict)
    output_digest = Column(String(64), nullable=False)
    created_by_attempt = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AgentTaskEvent(Base):
    """Append-only audit event associated with a durable agent task."""
    __tablename__ = "agent_task_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(64), nullable=False)
    message = Column(String(500), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    task = relationship("AgentTask", back_populates="events")



class SkillPackage(Base):
    """Imported skill package stored as inert, inspectable text in a workspace."""
    __tablename__ = "skill_packages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", "version", name="uq_skill_workspace_slug_version"),
        Index(
            "uq_skill_one_active_version_per_workspace_slug",
            "workspace_id", "slug", unique=True,
            sqlite_where=text("enabled = 1"),
            postgresql_where=text("enabled IS TRUE"),
        ),
    )

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    slug = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False)
    version = Column(String(64), nullable=False)
    source_filename = Column(String(255), nullable=False)
    source_type = Column(String(20), nullable=False, default="upload")
    source_url = Column(String(500), nullable=True)
    sha256_digest = Column(String(64), nullable=False)
    manifest_json = Column(JSON, nullable=False)
    files_json = Column(JSON, nullable=False)
    risk_flags_json = Column(JSON, nullable=False, default=list)
    approved_capabilities_json = Column(JSON, nullable=False, default=list)
    capability_review_status = Column(String(24), nullable=False, default="not_requested")
    capability_reviewed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    capability_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_status = Column(String(32), nullable=False, default="pending_review")
    enabled = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class SkillPublication(Base):
    """A workspace-only or public listing for one immutable skill package version."""
    __tablename__ = "skill_publications"
    __table_args__ = (
        CheckConstraint("visibility IN ('private', 'workspace', 'public')", name="ck_skill_publication_visibility"),
        CheckConstraint("status IN ('published', 'withdrawn')", name="ck_skill_publication_status"),
        UniqueConstraint("skill_id", name="uq_skill_publication_skill"),
        Index("ix_skill_publications_visibility_status", "visibility", "status"),
        Index("ix_skill_publications_workspace_status", "workspace_id", "status"),
    )

    id = Column(String(36), primary_key=True)
    skill_id = Column(String(36), ForeignKey("skill_packages.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    published_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    visibility = Column(String(16), nullable=False, default="workspace")
    status = Column(String(16), nullable=False, default="published", index=True)
    published_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)



class ProviderConnection(Base):
    """Encrypted workspace-scoped connection to a cloud model provider."""
    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("workspace_id", "provider", "label", name="uq_provider_workspace_provider_label"),
    )

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    label = Column(String(80), nullable=False)
    default_model = Column(String(120), nullable=False)
    input_cost_per_million_usd = Column(Float, nullable=True)
    output_cost_per_million_usd = Column(Float, nullable=True)
    encrypted_api_key = Column(Text, nullable=False)
    key_hint = Column(String(16), nullable=False)
    is_enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)



class ModelUsage(Base):
    """Per-request token usage and optional price estimate for a workspace."""
    __tablename__ = "model_usage"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    provider_connection_id = Column(String(36), ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    provider = Column(String(32), nullable=False)
    model = Column(String(120), nullable=False)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Float, nullable=True)
    request_id = Column(String(36), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)



class WorkspaceToolGrant(Base):
    """Workspace-scoped permission allowing a user to request a registered tool."""
    __tablename__ = "workspace_tool_grants"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", "tool_name", name="uq_workspace_tool_grant"),
    )

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    tool_name = Column(String(120), nullable=False, index=True)
    granted_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_enabled = Column(Boolean, nullable=False, default=True)
    project_id = Column(String(36), ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=True, index=True)
    skill_package_id = Column(String(36), ForeignKey("skill_packages.id", ondelete="CASCADE"), nullable=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    max_invocations_per_day = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ToolApproval(Base):
    """Time-limited approval for one bounded invocation of a side-effecting tool."""
    __tablename__ = "tool_approvals"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    tool_name = Column(String(120), nullable=False, index=True)
    arguments_json = Column(JSON, nullable=False, default=dict)
    reason = Column(String(500), nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class ToolAuditEvent(Base):
    """Append-only record of permission and approval decisions; never stores secrets."""
    __tablename__ = "tool_audit_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    approval_id = Column(String(36), ForeignKey("tool_approvals.id", ondelete="SET NULL"), nullable=True, index=True)
    tool_name = Column(String(120), nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    summary = Column(String(500), nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class WorkspaceProject(Base):
    """Workspace-scoped logical project containing versioned text files."""
    __tablename__ = "workspace_projects"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class WorkspaceProjectFile(Base):
    """Current text-file snapshot; contents are data and are never executed by EnvFix."""
    __tablename__ = "workspace_project_files"
    __table_args__ = (UniqueConstraint("project_id", "path", name="uq_project_file_path"),)

    id = Column(String(36), primary_key=True)
    project_id = Column(String(36), ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    path = Column(String(240), nullable=False)
    content = Column(Text, nullable=False)
    sha256_digest = Column(String(64), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class WorkspaceProjectRevision(Base):
    """Immutable content snapshot for project file history and rollback."""
    __tablename__ = "workspace_project_revisions"

    id = Column(String(36), primary_key=True)
    project_id = Column(String(36), ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    file_id = Column(String(36), ForeignKey("workspace_project_files.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    path = Column(String(240), nullable=False)
    content = Column(Text, nullable=False)
    sha256_digest = Column(String(64), nullable=False)
    change_request_id = Column(String(36), ForeignKey("workspace_change_requests.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WorkspaceChangeRequest(Base):
    """Proposed file writes, held inert until a different workspace admin approves them."""
    __tablename__ = "workspace_change_requests"

    id = Column(String(36), primary_key=True)
    project_id = Column(String(36), ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    reviewed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(160), nullable=False)
    reason = Column(String(500), nullable=False)
    changes_json = Column(JSON, nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)


class SkillPackageAuditEvent(Base):
    """Append-only workspace audit trail for skill lifecycle decisions."""
    __tablename__ = "skill_package_audit_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = Column(String(36), nullable=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type = Column(String(48), nullable=False, index=True)
    summary = Column(String(500), nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class ModelEvaluationRun(Base):
    """Workspace-scoped, budget-capped empirical comparison of configured models."""
    __tablename__ = "model_evaluation_runs"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(24), nullable=False, default="running", index=True)
    connection_ids_json = Column(JSON, nullable=False, default=list)
    suite_json = Column(JSON, nullable=False, default=list)
    results_json = Column(JSON, nullable=False, default=list)
    max_cost_usd = Column(Float, nullable=False)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    actual_estimated_cost_usd = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

class WorkspaceMemoryEntry(Base):
    """Explicitly curated, workspace-scoped project memory with provenance."""
    __tablename__ = "workspace_memory_entries"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(160), nullable=False)
    content = Column(Text, nullable=False)
    category = Column(String(40), nullable=False, default="general", index=True)
    tags_json = Column(JSON, nullable=False, default=list)
    source_type = Column(String(32), nullable=False, default="user")
    source_reference = Column(String(500), nullable=True)
    confidence = Column(Float, nullable=False, default=1.0)
    pinned = Column(Boolean, nullable=False, default=False)
    archived_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class LocalAgentPairingCode(Base):
    __tablename__ = "local_agent_pairing_codes"
    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(80), nullable=False)
    code_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LocalAgent(Base):
    __tablename__ = "local_agents"
    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    platform = Column(String(40), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    status = Column(String(20), nullable=False, default="active", index=True)
    capabilities_json = Column(JSON, nullable=False, default=dict)
    ollama_reachable = Column(Boolean, nullable=False, default=False)
    local_models_json = Column(JSON, nullable=False, default=list)
    agent_version = Column(String(32), nullable=False, default="0.1.0")
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    credential_expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

 
class LocalAgentInferenceRequest(Base):
    """A bounded user-requested local Ollama inference job."""
    __tablename__ = "local_agent_inference_requests"
    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey("local_agents.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    model = Column(String(120), nullable=False)
    prompt = Column(Text, nullable=False)
    system_prompt = Column(Text, nullable=False, default="")
    max_output_tokens = Column(Integer, nullable=False, default=1024)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="queued", index=True)
    output_text = Column(Text, nullable=True)
    error_summary = Column(String(500), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    claim_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)



class WorkspaceConversation(Base):
    """A private, workspace-scoped conversation owned by its creator."""
    __tablename__ = "workspace_conversations"

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(120), nullable=False, default="New conversation")
    model_source = Column(String(12), nullable=False)
    model = Column(String(120), nullable=False)
    connection_id = Column(String(36), ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True)
    local_agent_id = Column(String(36), ForeignKey("local_agents.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    messages = relationship(
        "WorkspaceConversationMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="WorkspaceConversationMessage.sequence",
    )
    attachments = relationship("WorkspaceChatAttachment", back_populates="conversation", cascade="all, delete-orphan")


class WorkspaceConversationMessage(Base):
    """Persisted user or assistant message; provider credentials are never stored here."""
    __tablename__ = "workspace_conversation_messages"
    __table_args__ = (UniqueConstraint("conversation_id", "sequence", name="uq_workspace_chat_message_sequence"),)

    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), ForeignKey("workspace_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    role = Column(String(12), nullable=False)
    content = Column(Text, nullable=False)
    provider = Column(String(40), nullable=True)
    model = Column(String(120), nullable=True)
    usage_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    conversation = relationship("WorkspaceConversation", back_populates="messages")


class WorkspaceChatAttachment(Base):
    """Private, conversation-scoped attachment with bounded extracted text."""
    __tablename__ = "workspace_chat_attachments"
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), ForeignKey("workspace_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    display_name = Column(String(255), nullable=False)
    verified_mime = Column(String(100), nullable=False)
    byte_size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    extraction_status = Column(String(24), nullable=False)
    extracted_text = Column(Text, nullable=False, default="")
    content_bytes = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    conversation = relationship("WorkspaceConversation", back_populates="attachments")

class AgentWorkflow(Base):
    """Reusable, workspace-scoped configuration for a durable agent task."""
    __tablename__ = "agent_workflows"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_agent_workflow_workspace_name"),
    )

    id = Column(String(36), primary_key=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(120), nullable=False)
    description = Column(String(500), nullable=False, default="")
    goal = Column(Text, nullable=False)
    provider_connection_id = Column(String(36), ForeignKey("provider_connections.id", ondelete="RESTRICT"), nullable=False, index=True)
    skill_package_id = Column(String(36), ForeignKey("skill_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    model_override = Column(String(120), nullable=True)
    free_only = Column(Boolean, nullable=False, default=False)
    budget_limit_usd = Column(Float, nullable=True)
    max_steps = Column(Integer, nullable=False, default=25)
    orchestration_enabled = Column(Boolean, nullable=False, default=False)
    memory_enabled = Column(Boolean, nullable=False, default=False)
    graph_json = Column(JSON, nullable=True)
    graph_revision = Column(Integer, nullable=False, default=1)
    enabled = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AgentWorkflowRun(Base):
    """Immutable record linking a manual workflow invocation to its durable agent task."""
    __tablename__ = "agent_workflow_runs"
    __table_args__ = (
        UniqueConstraint("workflow_id", "idempotency_key", name="uq_agent_workflow_run_idempotency"),
    )

    id = Column(String(36), primary_key=True)
    workflow_id = Column(String(36), ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)
    idempotency_key = Column(String(128), nullable=False)
    status = Column(String(24), nullable=False, default="submitting", index=True)
    error_summary = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class AgentWorkflowSchedule(Base):
    """Single bounded recurring schedule for a reusable agent workflow."""
    __tablename__ = "agent_workflow_schedules"
    __table_args__ = (
        UniqueConstraint("workflow_id", name="uq_agent_workflow_schedule_workflow"),
        CheckConstraint("interval_minutes >= 15 AND interval_minutes <= 43200", name="ck_agent_workflow_schedule_interval"),
    )
    id = Column(String(36), primary_key=True)
    workflow_id = Column(String(36), ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    interval_minutes = Column(Integer, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True, index=True)
    next_run_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
