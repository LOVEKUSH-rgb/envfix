import os
import uuid
from datetime import datetime, timezone
import secrets
import hashlib
from typing import List
from fastapi import FastAPI, Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, or_, and_, text
import redis

from database import engine, Base, get_db
import models
import schemas
from auth_routes import router as auth_router, current_user
from billing_routes import router as billing_router
from execution_routes import router as execution_router
from skill_routes import router as skill_router, catalog_router as skill_catalog_router
from provider_routes import router as provider_router
from free_model_routes import router as free_model_router
from provider_catalog_routes import router as provider_catalog_router
from model_gateway import router as model_gateway_router
from tool_gateway_routes import router as tool_gateway_router
from task_lifecycle_routes import router as task_lifecycle_router
from project_workspace_routes import router as project_workspace_router
from model_evaluation_routes import router as model_evaluation_router
from model_routing_routes import router as model_routing_router
from workspace_memory_routes import router as workspace_memory_router
from workflow_routes import router as workflow_router
from webhook_routes import router as webhook_router
from local_agent_routes import router as local_agent_router
from unified_model_catalog import router as unified_model_catalog_router
from chat_routes import router as workspace_chat_router

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="EnvFix SaaS API", version="0.6.0")
app.include_router(auth_router)
app.include_router(billing_router)
# Register static task-lifecycle paths before execution_routes' /{task_id} detail route.
app.include_router(task_lifecycle_router)
app.include_router(execution_router)
app.include_router(skill_router)
app.include_router(skill_catalog_router)
app.include_router(provider_router)
app.include_router(model_gateway_router)
app.include_router(free_model_router)
app.include_router(provider_catalog_router)
app.include_router(tool_gateway_router)
app.include_router(project_workspace_router)
app.include_router(model_evaluation_router)
app.include_router(model_routing_router)
app.include_router(workspace_memory_router)
app.include_router(workflow_router)
app.include_router(webhook_router)
app.include_router(local_agent_router)
app.include_router(unified_model_catalog_router)
app.include_router(workspace_chat_router)

@app.get("/health", tags=["operations"])
def health_check():
    """Lightweight liveness probe; does not depend on external services."""
    return {"status": "ok", "service": "envfix-api"}


@app.get("/ready", tags=["operations"])
def readiness_check(db: Session = Depends(get_db)):
    """Readiness probe for the database and the configured shared rate-limit store."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database is not ready") from exc

    cache_status = "not_configured"
    redis_url = os.getenv("REDIS_URL")
    if redis_url:
        client = None
        try:
            client = redis.Redis.from_url(
                redis_url, socket_connect_timeout=2, socket_timeout=2
            )
            client.ping()
            cache_status = "ok"
        except (redis.RedisError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="Redis is not ready") from exc
        finally:
            if client is not None:
                client.close()

    return {"status": "ok", "database": "ok", "cache": cache_status}

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("ENVFIX_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

api_key_header = APIKeyHeader(name="X-API-Key")

def get_team_by_api_key(api_key: str = Security(api_key_header), db: Session = Depends(get_db)) -> models.Team:
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    team = db.query(models.Team).filter(or_(
        models.Team.api_key_hash == key_hash,
        and_(models.Team.api_key_hash.is_(None), models.Team.api_key == api_key),
    )).first()
    if not team:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    return team

@app.post("/teams", response_model=schemas.TeamResponse)
def create_team(team: schemas.TeamCreate, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """
    Create a new team. Returns the team details including the newly generated API key.
    """
    membership = db.query(models.OrganizationMembership).filter(models.OrganizationMembership.user_id == user.id, models.OrganizationMembership.role.in_(["owner", "admin"])).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Create a workspace before creating a team")
    raw_api_key = secrets.token_urlsafe(32)
    new_team = models.Team(
        org_id=membership.org_id,
        name=team.name,
        avg_manual_fix_minutes=team.avg_manual_fix_minutes,
        hourly_rate=team.hourly_rate,
        api_key=uuid.uuid4().hex + uuid.uuid4().hex,
        api_key_hash=hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest(),
        plan=membership.organization.plan if membership.organization else "free"
    )
    db.add(new_team)
    db.commit()
    db.refresh(new_team)
    return {
        "id": new_team.id,
        "name": new_team.name,
        "api_key": raw_api_key,
        "avg_manual_fix_minutes": new_team.avg_manual_fix_minutes,
        "hourly_rate": new_team.hourly_rate,
        "plan": new_team.plan,
        "trial_events_limit": new_team.trial_events_limit,
        "trial_started_at": new_team.trial_started_at,
        "created_at": new_team.created_at,
    }

@app.patch("/teams/{team_id}", response_model=schemas.TeamResponse)
def update_team(
    team_id: int,
    team_update: schemas.TeamUpdate,
    db: Session = Depends(get_db),
    team: models.Team = Depends(get_team_by_api_key)
):
    """
    Update team settings.
    """
    if team.id != team_id:
        raise HTTPException(status_code=403, detail="Not authorized to update this team")
        
    if team_update.avg_manual_fix_minutes is not None:
        team.avg_manual_fix_minutes = team_update.avg_manual_fix_minutes
    if team_update.hourly_rate is not None:
        team.hourly_rate = team_update.hourly_rate
        
    db.commit()
    db.refresh(team)
    return team


@app.get("/teams/me")
def get_current_team(
    db: Session = Depends(get_db),
    team: models.Team = Depends(get_team_by_api_key),
):
    """Validate a CLI key and return its team/workspace identity."""
    event_count = db.query(models.Event).filter(models.Event.team_id == team.id).count()
    workspace = team.organization
    return {
        "team_id": team.id,
        "team_name": team.name,
        "team_plan": team.plan,
        "workspace_id": workspace.id if workspace else None,
        "workspace_name": workspace.name if workspace else None,
        "workspace_plan": workspace.plan if workspace else team.plan,
        "events_recorded": event_count,
    }

@app.post("/events", response_model=schemas.EventResponse)
def create_event(
    event: schemas.EventCreate, 
    db: Session = Depends(get_db), 
    team: models.Team = Depends(get_team_by_api_key)
):
    """
    Log a new envfix usage event.
    """
    workspace_plan = team.organization.plan if team.organization else team.plan
    if workspace_plan == "trial":
        event_count = db.query(models.Event).filter(models.Event.team_id == team.id).count()
        if event_count >= team.trial_events_limit:
            raise HTTPException(status_code=403, detail="Trial limit reached — contact the developer to continue.")
    else:
        monthly_limits = {"free": 100, "pro": 2000, "team": 10000, "business": 50000}
        limit = monthly_limits.get(workspace_plan, 100)
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        monthly_events = db.query(models.Event).join(
            models.Team, models.Event.team_id == models.Team.id
        ).filter(models.Event.created_at >= month_start)
        if team.org_id is not None:
            monthly_events = monthly_events.filter(models.Team.org_id == team.org_id)
        else:
            monthly_events = monthly_events.filter(models.Event.team_id == team.id)
        monthly_count = monthly_events.count()
        if monthly_count >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Monthly {workspace_plan} event limit reached ({limit}). Upgrade your workspace plan to continue.",
            )

    new_event = models.Event(
        team_id=team.id,
        error_type=event.error_type,
        provider_used=event.provider_used,
        was_cache_hit=event.was_cache_hit,
        fix_applied=event.fix_applied,
        fix_worked=event.fix_worked,
        installation_id=event.installation_id,
        redacted_secrets_count=event.redacted_secrets_count
    )
    db.add(new_event)
    db.commit()
    db.refresh(new_event)
    return new_event

@app.get("/teams/{team_id}/stats", response_model=schemas.TeamStats)
def get_team_stats(
    team_id: int, 
    db: Session = Depends(get_db), 
    team: models.Team = Depends(get_team_by_api_key)
):
    """
    Get aggregated usage statistics for a team.
    """
    if team.id != team_id:
        raise HTTPException(status_code=403, detail="Not authorized to view stats for this team")

    # Total events
    total_events = db.query(models.Event).filter(models.Event.team_id == team_id).count()

    # Accuracy & Success Rate
    attempted_events = db.query(models.Event).filter(
        models.Event.team_id == team_id,
        models.Event.fix_applied == True
    ).all()
    
    total_fixes_attempted = len(attempted_events)
    total_fixes_successful = sum(1 for e in attempted_events if e.fix_worked == True)
    total_fixes_failed = sum(1 for e in attempted_events if e.fix_worked == False)

    success_rate = None
    if total_fixes_attempted > 0:
        success_rate = (total_fixes_successful / total_fixes_attempted) * 100

    # Recent Failures
    recent_failure_events = db.query(models.Event).filter(
        models.Event.team_id == team_id,
        models.Event.fix_worked == False
    ).order_by(desc(models.Event.created_at)).limit(10).all()
    
    recent_failures = [e.error_type for e in recent_failure_events]

    # Savings Calculation
    resolved_events_count = db.query(models.Event).filter(
        models.Event.team_id == team_id,
        models.Event.fix_applied == True,
        models.Event.fix_worked == True,
        models.Event.was_cache_hit == False
    ).count()

    estimated_hours_saved = (resolved_events_count * team.avg_manual_fix_minutes) / 60.0
    estimated_dollars_saved = estimated_hours_saved * team.hourly_rate

    # Most used provider
    provider_counts = db.query(
        models.Event.provider_used, 
        func.count(models.Event.id).label("count")
    ).filter(models.Event.team_id == team_id) \
     .group_by(models.Event.provider_used) \
     .order_by(desc("count")).first()

    most_used_provider = provider_counts[0] if provider_counts else None

    # Error type breakdown
    error_types = db.query(
        models.Event.error_type, 
        func.count(models.Event.id)
    ).filter(models.Event.team_id == team_id) \
     .group_by(models.Event.error_type).all()

    error_type_breakdown = {e[0]: e[1] for e in error_types}

    return schemas.TeamStats(
        total_events=total_events,
        plan=team.plan,
        trial_events_limit=team.trial_events_limit,
        success_rate=success_rate,
        total_fixes_attempted=total_fixes_attempted,
        total_fixes_successful=total_fixes_successful,
        total_fixes_failed=total_fixes_failed,
        recent_failures=recent_failures,
        total_resolved_errors=resolved_events_count,
        estimated_hours_saved=estimated_hours_saved,
        estimated_dollars_saved=estimated_dollars_saved,
        avg_manual_fix_minutes=team.avg_manual_fix_minutes,
        hourly_rate=team.hourly_rate,
        most_used_provider=most_used_provider,
        error_type_breakdown=error_type_breakdown
    )

import time
from fastapi import Request

ip_rate_limits = {}

@app.post("/community/report")
def report_community_fix(report: schemas.CommunityReportCreate, request: Request, db: Session = Depends(get_db)):
    if os.getenv("ENVFIX_COMMUNITY_FIXES_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=503, detail="Community fixes are disabled until trust and abuse controls are enabled")
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    
    if client_ip in ip_rate_limits:
        last_time, count = ip_rate_limits[client_ip]
        if now - last_time < 3600:
            if count > 100:
                raise HTTPException(status_code=429, detail="Rate limit exceeded")
            ip_rate_limits[client_ip] = (last_time, count + 1)
        else:
            ip_rate_limits[client_ip] = (now, 1)
    else:
        ip_rate_limits[client_ip] = (now, 1)

    fix = db.query(models.CommunityFix).filter(
        models.CommunityFix.error_signature == report.signature,
        models.CommunityFix.category == report.category,
        models.CommunityFix.fix_command == report.fix_command
    ).first()
    
    if fix:
        if report.worked:
            fix.success_count += 1
        else:
            fix.failure_count += 1
    else:
        fix = models.CommunityFix(
            error_signature=report.signature,
            category=report.category,
            fix_command=report.fix_command,
            success_count=1 if report.worked else 0,
            failure_count=0 if report.worked else 1
        )
        db.add(fix)
        
    db.commit()
    return {"status": "ok"}

@app.get("/community/lookup", response_model=schemas.CommunityLookupResponse)
def lookup_community_fix(signature: str, category: str, db: Session = Depends(get_db)):
    if os.getenv("ENVFIX_COMMUNITY_FIXES_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=503, detail="Community fixes are disabled until trust and abuse controls are enabled")
    fixes = db.query(models.CommunityFix).filter(
        models.CommunityFix.error_signature == signature,
        models.CommunityFix.category == category
    ).all()
    
    valid_fixes = [f for f in fixes if (f.success_count + f.failure_count) >= 10 and f.success_count >= 8 and f.success_count / max(1, f.success_count + f.failure_count) >= 0.8]
    if not valid_fixes:
        raise HTTPException(status_code=404, detail="No trusted community fix found")
        
    best_fix = max(valid_fixes, key=lambda f: f.success_count / (f.success_count + f.failure_count))
    success_rate = best_fix.success_count / (best_fix.success_count + best_fix.failure_count)
    
    return schemas.CommunityLookupResponse(
        fix_command=best_fix.fix_command,
        success_rate=success_rate,
        sample_size=best_fix.success_count + best_fix.failure_count
    )


@app.post("/organizations", response_model=schemas.OrganizationResponse)
def create_organization(org: schemas.OrganizationCreate, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    new_org = models.Organization(
        name=org.name,
        admin_api_key=secrets.token_urlsafe(32)
    )
    db.add(new_org)
    db.flush()
    db.add(models.OrganizationMembership(user_id=user.id, org_id=new_org.id, role="owner"))
    db.commit()
    db.refresh(new_org)
    return new_org

@app.put("/organizations/{org_id}/teams/{team_id}")
def associate_team_to_org(org_id: int, team_id: int, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    org = db.query(models.Organization).filter(models.Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
        
    team = db.query(models.Team).filter(models.Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
        
    membership = db.query(models.OrganizationMembership).filter(models.OrganizationMembership.user_id == user.id, models.OrganizationMembership.org_id == org.id, models.OrganizationMembership.role.in_(["owner", "admin"])).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Organization owner or admin role required")
    if team.org_id not in (None, org.id):
        raise HTTPException(status_code=403, detail="Team already belongs to another organization")
    team.org_id = org.id
    db.commit()
    return {"status": "ok"}

@app.post("/doctor_scans")
def create_doctor_scan(scan: schemas.DoctorScanCreate, db: Session = Depends(get_db), team: models.Team = Depends(get_team_by_api_key)):
    new_scan = models.DoctorScan(
        team_id=team.id,
        installation_id=scan.installation_id,
        is_clean=scan.is_clean,
        check_results=scan.check_results
    )
    db.add(new_scan)
    db.commit()
    return {"status": "ok"}

@app.get("/organizations/{org_id}/overview", response_model=schemas.OrganizationOverview)
def get_org_overview(org_id: int, admin_api_key: str = Security(api_key_header), db: Session = Depends(get_db)):
    org = db.query(models.Organization).filter(models.Organization.id == org_id).first()
    if not org or org.admin_api_key != admin_api_key:
        raise HTTPException(status_code=401, detail="Invalid API Key or Organization")

    team_ids = [t.id for t in org.teams]
    if not team_ids:
        return schemas.OrganizationOverview(
            total_machines=0,
            doctor_scan_health={},
            redacted_secrets_count=0,
            estimated_dollars_saved=0.0,
            estimated_hours_saved=0.0,
            team_breakdown=[]
        )

    # Total distinct machines (distinct installation_id across Event and DoctorScan)
    distinct_event_installations = db.query(models.Event.installation_id).filter(
        models.Event.team_id.in_(team_ids), models.Event.installation_id.isnot(None)
    ).distinct().all()
    
    distinct_doctor_installations = db.query(models.DoctorScan.installation_id).filter(
        models.DoctorScan.team_id.in_(team_ids)
    ).distinct().all()

    all_installations = set([r[0] for r in distinct_event_installations] + [r[0] for r in distinct_doctor_installations])
    total_machines = len(all_installations)

    # Doctor scan health
    recent_scans = db.query(models.DoctorScan).filter(
        models.DoctorScan.team_id.in_(team_ids)
    ).order_by(desc(models.DoctorScan.created_at)).limit(100).all()

    scan_stats = {}
    for scan in recent_scans:
        for check in scan.check_results:
            cname = check.get("name")
            if cname not in scan_stats:
                scan_stats[cname] = {"clean": 0, "flagged": 0}
            if check.get("ok"):
                scan_stats[cname]["clean"] += 1
            else:
                scan_stats[cname]["flagged"] += 1

    doctor_scan_health = {}
    for cname, stats in scan_stats.items():
        total = stats["clean"] + stats["flagged"]
        doctor_scan_health[cname] = {
            "clean_pct": (stats["clean"] / total * 100) if total > 0 else 0,
            "flagged_pct": (stats["flagged"] / total * 100) if total > 0 else 0
        }

    # Redacted secrets count
    total_redacted = db.query(func.sum(models.Event.redacted_secrets_count)).filter(
        models.Event.team_id.in_(team_ids)
    ).scalar() or 0

    # Team Breakdown
    team_breakdown = []
    total_org_dollars_saved = 0.0
    total_org_hours_saved = 0.0

    for t in org.teams:
        t_events = db.query(models.Event).filter(models.Event.team_id == t.id).all()
        total_events = len(t_events)
        
        attempted = [e for e in t_events if e.fix_applied]
        total_attempted = len(attempted)
        total_worked = sum(1 for e in attempted if e.fix_worked)
        success_rate = (total_worked / total_attempted * 100) if total_attempted > 0 else None
        
        resolved = [e for e in attempted if e.fix_worked and not e.was_cache_hit]
        hours_saved = len(resolved) * t.avg_manual_fix_minutes / 60.0
        dollars_saved = hours_saved * t.hourly_rate
        
        total_org_dollars_saved += dollars_saved
        total_org_hours_saved += hours_saved

        team_breakdown.append(schemas.TeamSummary(
            id=t.id,
            name=t.name,
            total_events=total_events,
            success_rate=success_rate,
            estimated_dollars_saved=dollars_saved
        ))

    return schemas.OrganizationOverview(
        total_machines=total_machines,
        doctor_scan_health=doctor_scan_health,
        redacted_secrets_count=int(total_redacted),
        estimated_dollars_saved=total_org_dollars_saved,
        estimated_hours_saved=total_org_hours_saved,
        team_breakdown=team_breakdown
    )
