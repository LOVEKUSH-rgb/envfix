"""Durable webhook trigger subscriptions and delivery audit records."""
from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, JSON, Text, UniqueConstraint
from sqlalchemy.sql import func
from database import Base


class AgentWorkflowWebhook(Base):
    __tablename__ = "agent_workflow_webhooks"
    __table_args__ = (UniqueConstraint("workflow_id", "name", name="uq_workflow_webhook_name"),)

    id = Column(String(36), primary_key=True)
    workflow_id = Column(String(36), ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(120), nullable=False)
    secret_hash = Column(String(64), nullable=False)
    event_types_json = Column(JSON, nullable=False, default=list)
    enabled = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AgentWorkflowWebhookDelivery(Base):
    __tablename__ = "agent_workflow_webhook_deliveries"
    __table_args__ = (UniqueConstraint("subscription_id", "event_id", name="uq_workflow_webhook_delivery_event"),)

    id = Column(String(36), primary_key=True)
    subscription_id = Column(String(36), ForeignKey("agent_workflow_webhooks.id", ondelete="CASCADE"), nullable=False, index=True)
    workflow_id = Column(String(36), ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(String(128), nullable=False)
    event_type = Column(String(120), nullable=False)
    payload_json = Column(JSON, nullable=False, default=dict)
    payload_sha256 = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="received", index=True)
    run_id = Column(String(36), ForeignKey("agent_workflow_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    error_summary = Column(String(500), nullable=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)
