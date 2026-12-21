"""Workspace-visible empirical evidence for automatic model routing."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db
from model_router import build_quality_profiles, MIN_QUALITY_CASES, MIN_QUALITY_SAMPLES

router = APIRouter(tags=["model routing"])


@router.get("/api/workspaces/{workspace_id}/models/routing-profiles")
def get_routing_profiles(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Return safe provider metadata and transparent evaluation evidence."""
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")

    connections = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.workspace_id == workspace_id,
        models.ProviderConnection.is_enabled.is_(True),
    ).order_by(models.ProviderConnection.id.asc()).all()
    runs = db.query(models.ModelEvaluationRun).filter(
        models.ModelEvaluationRun.workspace_id == workspace_id,
        models.ModelEvaluationRun.status.in_(["completed", "partial"]),
    ).order_by(models.ModelEvaluationRun.created_at.desc()).limit(100).all()
    profiles = build_quality_profiles(runs)

    return {
        "minimum_quality_samples": MIN_QUALITY_SAMPLES,
        "minimum_distinct_cases": MIN_QUALITY_CASES,
        "evidence_window_runs": len(runs),
        "connections": [
            {
                "connection_id": connection.id,
                "provider": connection.provider,
                "model": connection.default_model,
                "has_complete_pricing": (
                    connection.input_cost_per_million_usd is not None
                    and connection.output_cost_per_million_usd is not None
                ),
                "quality": profiles.get(str(connection.id), {
                    "quality_score": None,
                    "sample_count": 0,
                    "distinct_case_count": 0,
                    "run_count": 0,
                    "eligible": False,
                }),
            }
            for connection in connections
        ],
        "notes": [
            "Quality scores are averages of deterministic checks supplied by workspace users.",
            "They are not semantic quality guarantees or vendor-wide rankings.",
            "Only connections with complete workspace-configured prices can be auto-routed.",
        ],
    }
