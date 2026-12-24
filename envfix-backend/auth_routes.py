"""Account and workspace endpoints for EnvFix."""
import uuid
import os
import hashlib
import smtplib
import time
from email.message import EmailMessage
from urllib.parse import urlencode
from datetime import datetime, timezone, timedelta
from typing import Literal
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
import redis
import models
from database import get_db
from auth_security import create_access_token, hash_password, read_access_token, read_access_token_version, verify_password

router = APIRouter(tags=["SaaS accounts"])
bearer = HTTPBearer(auto_error=False)

class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    workspace_name: str = Field(min_length=2, max_length=120)

class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class InvitationCreate(BaseModel):
    email: EmailStr
    role: Literal["admin", "member"] = "member"


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class TeamCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    avg_manual_fix_minutes: int = Field(default=18, ge=0, le=1440)
    hourly_rate: int = Field(default=75, ge=0, le=100000)

def _new_key():
    return uuid.uuid4().hex + uuid.uuid4().hex

def current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
                  db: Session = Depends(get_db)) -> models.User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in required")
    user_id = read_access_token(credentials.credentials)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Session expired or invalid")
    user = db.query(models.User).filter(models.User.id == user_id,
                                        models.User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="Account unavailable")
    if read_access_token_version(credentials.credentials) != user.auth_version:
        raise HTTPException(status_code=401, detail="Session has been revoked; please sign in again")
    if os.getenv("ENVFIX_REQUIRE_EMAIL_VERIFICATION", "false").lower() == "true" and not user.email_verified:
        raise HTTPException(status_code=403, detail="Verify your email before using this account")
    return user

def _frontend_link(**params):
    # API origins are trusted deployment configuration in the frontend's
    # envfix-api-base meta tag, never a URL query parameter supplied by a visitor.
    base = os.getenv("ENVFIX_WEB_URL", "http://localhost:5173").rstrip("/")
    return f"{base}/?{urlencode(params)}"

def _send_email(recipient: str, subject: str, body: str):
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        raise RuntimeError("SMTP_HOST and SMTP_FROM must be configured")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content(body)
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    if os.getenv("SMTP_USE_SSL", "false").lower() == "true":
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            if username:
                server.login(username, password or "")
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            if username:
                server.login(username, password or "")
            server.send_message(message)


def _create_email_token(db, user, purpose: str, hours: int = 24):
    raw_token = secrets.token_urlsafe(32)
    db.add(models.EmailActionToken(
        user_id=user.id, purpose=purpose,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=hours),
    ))
    db.commit()
    return raw_token

def _user_data(user):
    return {"id": user.id, "email": user.email, "full_name": user.full_name,
            "created_at": user.created_at, "email_verified": user.email_verified}

def _memberships(user, db):
    rows = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.user_id == user.id).all()
    return [{"id": row.organization.id, "name": row.organization.name,
             "role": row.role, "created_at": row.organization.created_at} for row in rows]

@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    require_verification = os.getenv("ENVFIX_REQUIRE_EMAIL_VERIFICATION", "false").lower() == "true"
    if require_verification and (not os.getenv("SMTP_HOST") or not os.getenv("SMTP_FROM")):
        raise HTTPException(status_code=503, detail="Email verification is not configured")
    user = models.User(email=email, full_name=payload.full_name.strip(),
                       password_hash=hash_password(payload.password),
                       email_verified=not require_verification)
    org = models.Organization(name=payload.workspace_name.strip(), admin_api_key=_new_key())
    db.add_all([user, org])
    db.flush()
    team_api_key = secrets.token_urlsafe(32)
    team = models.Team(name="Engineering", api_key=_new_key(), api_key_hash=hashlib.sha256(team_api_key.encode("utf-8")).hexdigest(), org_id=org.id, plan=org.plan)
    db.add_all([models.OrganizationMembership(user_id=user.id, org_id=org.id, role="owner"), team])
    db.commit()
    db.refresh(user)
    if require_verification:
        raw_token = _create_email_token(db, user, "verify_email")
        verify_url = _frontend_link(verify=raw_token)
        try:
            _send_email(user.email, "Verify your EnvFix email", f"Verify your email: {verify_url}")
        except Exception:
            pass
        return {"verification_required": True, "message": "Check your email to verify your account.",
                "user": _user_data(user)}
    expires = 86400
    return {"access_token": create_access_token(user.id, expires, user.auth_version), "token_type": "bearer",
            "expires_in": expires, "user": _user_data(user),
            "workspace": {"id": org.id, "name": org.name, "role": "owner"},
            "team": {"id": team.id, "name": team.name, "api_key": team_api_key}}

_login_failure_buckets = {}

def _login_rate_limit(email: str, client_ip: str, success: bool = False, check_only: bool = False):
    identities = [hashlib.sha256(value.lower().encode("utf-8")).hexdigest() for value in (email, client_ip)]
    redis_url = os.getenv("REDIS_URL")
    if not redis_url and os.getenv("ENVFIX_ENV", "development").lower() == "production":
        raise HTTPException(status_code=503, detail="Shared login rate limiting is not configured")
    if redis_url:
        try:
            store = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=2)
            keys = [f"envfix:login:{identity}" for identity in identities]
            if success:
                store.delete(*keys)
                return
            if check_only:
                counts = [int(store.get(key) or 0) for key in keys]
                if max(counts) >= 10:
                    raise HTTPException(status_code=429, detail="Too many login attempts. Try again in 15 minutes.")
                return
            counts = []
            for key in keys:
                count = store.incr(key)
                if count == 1:
                    store.expire(key, 900)
                counts.append(count)
            if max(counts) > 10:
                raise HTTPException(status_code=429, detail="Too many login attempts. Try again in 15 minutes.")
            return
        except redis.RedisError as exc:
            raise HTTPException(status_code=503, detail="Login protection is temporarily unavailable") from exc
    now = time.time()
    keys = [f"{identity}" for identity in identities]
    if success:
        for key in keys:
            _login_failure_buckets.pop(key, None)
        return
    if check_only:
        if max((_login_failure_buckets.get(key, (now, 0))[1] for key in keys), default=0) >= 10:
            raise HTTPException(status_code=429, detail="Too many login attempts. Try again in 15 minutes.")
        return
    counts = []
    for key in keys:
        start, count = _login_failure_buckets.get(key, (now, 0))
        if now - start >= 900:
            start, count = now, 0
        count += 1
        _login_failure_buckets[key] = (start, count)
        counts.append(count)
    if max(counts) > 10:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again in 15 minutes.")

@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    _login_rate_limit(email, client_ip, check_only=True)
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        _login_rate_limit(email, client_ip, success=False)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    _login_rate_limit(email, client_ip, success=True)
    if os.getenv("ENVFIX_REQUIRE_EMAIL_VERIFICATION", "false").lower() == "true" and not user.email_verified:
        raise HTTPException(status_code=403, detail="Verify your email before signing in")
    expires = 86400
    return {"access_token": create_access_token(user.id, expires, user.auth_version), "token_type": "bearer",
            "expires_in": expires, "user": _user_data(user), "workspaces": _memberships(user, db)}

@router.post("/auth/verification/resend")
def resend_verification(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    user = db.query(models.User).filter(models.User.email == email, models.User.is_active.is_(True),
                                        models.User.email_verified.is_(False)).first()
    if user and os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"):
        raw_token = _create_email_token(db, user, "verify_email")
        verify_url = _frontend_link(verify=raw_token)
        try:
            _send_email(user.email, "Verify your EnvFix email", f"Verify your email: {verify_url}")
        except Exception:
            pass
    return {"message": "If the account needs verification and email delivery is configured, a new link will be sent."}

@router.get("/auth/verify-email")
def verify_email(token: str, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    record = db.query(models.EmailActionToken).filter(
        models.EmailActionToken.token_hash == token_hash,
        models.EmailActionToken.purpose == "verify_email",
        models.EmailActionToken.used_at.is_(None),
        models.EmailActionToken.expires_at > datetime.now(timezone.utc),
    ).first()
    if not record:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired")
    record.user.email_verified = True
    record.used_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "verified", "message": "Email verified. You can now sign in."}


@router.post("/auth/password/forgot")
def forgot_password(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    user = db.query(models.User).filter(models.User.email == email, models.User.is_active.is_(True)).first()
    if user and os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"):
        raw_token = _create_email_token(db, user, "password_reset", hours=1)
        reset_url = _frontend_link(reset=raw_token)
        try:
            _send_email(user.email, "Reset your EnvFix password", f"Reset your password within one hour: {reset_url}")
        except Exception:
            pass
    return {"message": "If the account exists and email delivery is configured, password reset instructions will be sent."}


@router.post("/auth/password/reset")
def reset_password(payload: PasswordResetConfirm, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    record = db.query(models.EmailActionToken).filter(
        models.EmailActionToken.token_hash == token_hash,
        models.EmailActionToken.purpose == "password_reset",
        models.EmailActionToken.used_at.is_(None),
        models.EmailActionToken.expires_at > datetime.now(timezone.utc),
    ).first()
    if not record:
        raise HTTPException(status_code=400, detail="Password reset link is invalid or expired")
    record.user.password_hash = hash_password(payload.new_password)
    record.user.auth_version += 1
    now = datetime.now(timezone.utc)
    for outstanding in db.query(models.EmailActionToken).filter(
        models.EmailActionToken.user_id == record.user_id,
        models.EmailActionToken.used_at.is_(None),
    ).all():
        outstanding.used_at = now
    db.commit()
    return {"status": "password_updated", "message": "Password updated. Sign in with your new password."}

@router.post("/auth/logout")
def logout(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Revoke all active sessions for this account."""
    user.auth_version += 1
    db.commit()
    return {"status": "signed_out", "message": "All active sessions have been revoked."}

@router.get("/auth/me")
def me(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return {"user": _user_data(user), "workspaces": _memberships(user, db)}

@router.get("/auth/workspaces")
def list_workspaces(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return {"items": _memberships(user, db)}

@router.post("/auth/workspaces", status_code=status.HTTP_201_CREATED)
def create_workspace(payload: WorkspaceCreate, user: models.User = Depends(current_user),
                     db: Session = Depends(get_db)):
    org = models.Organization(name=payload.name.strip(), admin_api_key=_new_key())
    db.add(org)
    db.flush()

    # Show the generated CLI credential once, matching the registration and
    # dedicated team-creation flows. Only its hash is used for authentication.
    team_api_key = secrets.token_urlsafe(32)
    team = models.Team(
        name="Engineering",
        api_key=_new_key(),
        api_key_hash=hashlib.sha256(team_api_key.encode("utf-8")).hexdigest(),
        org_id=org.id,
        plan=org.plan,
    )
    db.add_all([
        models.OrganizationMembership(user_id=user.id, org_id=org.id, role="owner"),
        team,
    ])
    db.commit()
    db.refresh(org)
    db.refresh(team)
    return {
        "id": org.id,
        "name": org.name,
        "role": "owner",
        "created_at": org.created_at,
        "team": {"id": team.id, "name": team.name, "api_key": team_api_key, "plan": team.plan},
    }




@router.get("/auth/workspaces/{workspace_id}/members")
def list_workspace_members(
    workspace_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    rows = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id
    ).all()
    return {"current_user_role": membership.role, "items": [
        {"user_id": row.user.id, "email": row.user.email,
         "full_name": row.user.full_name, "role": row.role,
         "joined_at": row.created_at}
        for row in rows
    ]}


@router.delete("/auth/workspaces/{workspace_id}/members/{member_user_id}")
def remove_workspace_member(
    workspace_id: int,
    member_user_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    admin = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not admin:
        raise HTTPException(status_code=404, detail="Workspace not found or insufficient permissions")
    target = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == member_user_id,
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Workspace member not found")
    if target.role == "owner":
        raise HTTPException(status_code=403, detail="Workspace owners cannot be removed")
    db.delete(target)
    db.commit()
    return {"status": "removed", "user_id": member_user_id}

@router.post("/auth/workspaces/{workspace_id}/invitations", status_code=status.HTTP_201_CREATED)
def create_workspace_invitation(
    workspace_id: int,
    payload: InvitationCreate,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found or insufficient permissions")
    workspace = db.query(models.Organization).filter(models.Organization.id == workspace_id).first()
    email = str(payload.email).strip().lower()
    existing_user = db.query(models.User).filter(models.User.email == email).first()
    if existing_user and db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == existing_user.id,
    ).first():
        raise HTTPException(status_code=409, detail="This user is already a workspace member")
    pending_duplicate = db.query(models.OrganizationInvitation).filter(
        models.OrganizationInvitation.org_id == workspace_id,
        models.OrganizationInvitation.email == email,
        models.OrganizationInvitation.accepted_at.is_(None),
        models.OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).first()
    if pending_duplicate:
        raise HTTPException(status_code=409, detail="An active invitation already exists for this email")
    limits = {"free": 1, "pro": 1, "team": 10, "business": 50}
    member_limit = limits.get(workspace.plan, 1)
    member_count = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id
    ).count()
    pending_count = db.query(models.OrganizationInvitation).filter(
        models.OrganizationInvitation.org_id == workspace_id,
        models.OrganizationInvitation.accepted_at.is_(None),
        models.OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).count()
    if member_count + pending_count >= member_limit:
        raise HTTPException(status_code=403, detail=f"The {workspace.plan} plan allows {member_limit} member(s). Upgrade to invite more.")
    token = secrets.token_urlsafe(32)
    invitation = models.OrganizationInvitation(
        org_id=workspace_id,
        email=email,
        role=payload.role,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invitation)
    db.commit()
    invitation_url = _frontend_link(invite=token)
    delivery = "copy_link"
    if os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"):
        try:
            _send_email(
                email,
                "You have been invited to an EnvFix workspace",
                f"You were invited to join {workspace.name} as a {payload.role}. Accept the invitation within seven days: {invitation_url}",
            )
            delivery = "email"
        except Exception:
            # The workspace owner still receives a manual link if email delivery fails.
            delivery = "copy_link"
    return {
        "id": invitation.id,
        "email": email,
        "role": payload.role,
        "expires_at": invitation.expires_at,
        "invitation_url": invitation_url,
        "delivery": delivery,
    }


@router.post("/auth/invitations/accept")
def accept_workspace_invitation(
    payload: InvitationAccept,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    invitation = db.query(models.OrganizationInvitation).filter(
        models.OrganizationInvitation.token_hash == token_hash,
        models.OrganizationInvitation.accepted_at.is_(None),
        models.OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).first()
    if not invitation:
        raise HTTPException(status_code=404, detail="Invitation is invalid or expired")
    if invitation.email.lower() != user.email.lower():
        raise HTTPException(status_code=403, detail="Sign in with the email address this invitation was sent to")
    existing = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == invitation.org_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not existing:
        workspace = db.query(models.Organization).filter(
            models.Organization.id == invitation.org_id
        ).first()
        limits = {"free": 1, "pro": 1, "team": 10, "business": 50}
        member_limit = limits.get(workspace.plan, 1)
        member_count = db.query(models.OrganizationMembership).filter(
            models.OrganizationMembership.org_id == invitation.org_id
        ).count()
        if member_count >= member_limit:
            raise HTTPException(status_code=403, detail="Workspace has reached its member limit")
        db.add(models.OrganizationMembership(
            user_id=user.id, org_id=invitation.org_id, role=invitation.role
        ))
    invitation.accepted_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "accepted", "workspace_id": invitation.org_id, "role": invitation.role}


@router.post("/auth/workspaces/{workspace_id}/teams", status_code=status.HTTP_201_CREATED)
def create_workspace_team(
    workspace_id: int,
    payload: TeamCreateRequest,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Create a team only inside a workspace the caller administers."""
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found or insufficient permissions")
    team_api_key = secrets.token_urlsafe(32)
    team = models.Team(
        name=payload.name.strip(),
        org_id=workspace_id,
        avg_manual_fix_minutes=payload.avg_manual_fix_minutes,
        hourly_rate=payload.hourly_rate,
        api_key=_new_key(),
        api_key_hash=hashlib.sha256(team_api_key.encode("utf-8")).hexdigest(),
        plan=db.query(models.Organization).filter(models.Organization.id == workspace_id).first().plan,
    )
    db.add(team)
    db.commit()
    db.refresh(team)
    return {"id": team.id, "name": team.name, "api_key": team_api_key, "plan": team.plan}


@router.post("/auth/workspaces/{workspace_id}/teams/{team_id}/rotate-key")
def rotate_team_api_key(
    workspace_id: int,
    team_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Rotate a team's CLI key; the replacement is returned only once."""
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found or insufficient permissions")
    team = db.query(models.Team).filter(
        models.Team.id == team_id, models.Team.org_id == workspace_id
    ).first()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    new_api_key = secrets.token_urlsafe(32)
    team.api_key = _new_key()
    team.api_key_hash = hashlib.sha256(new_api_key.encode("utf-8")).hexdigest()
    db.commit()
    return {"team_id": team.id, "api_key": new_api_key}


@router.get("/auth/overview")
def account_overview(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Return aggregate workspace and team metrics for the signed-in account."""
    workspaces = _memberships(user, db)
    overview = []
    totals = {"teams": 0, "events": 0, "fixes_attempted": 0, "fixes_successful": 0}
    for workspace in workspaces:
        teams = db.query(models.Team).filter(models.Team.org_id == workspace["id"]).all()
        team_rows = []
        for team in teams:
            events = db.query(models.Event).filter(models.Event.team_id == team.id)
            event_count = events.count()
            attempted = events.filter(models.Event.fix_applied.is_(True)).count()
            successful = events.filter(
                models.Event.fix_applied.is_(True),
                models.Event.fix_worked.is_(True)
            ).count()
            team_rows.append({
                "id": team.id,
                "name": team.name,
                "plan": team.plan,
                "events": event_count,
                "fixes_attempted": attempted,
                "fixes_successful": successful,
            })
            totals["teams"] += 1
            totals["events"] += event_count
            totals["fixes_attempted"] += attempted
            totals["fixes_successful"] += successful
        overview.append({**workspace, "teams": team_rows})
    return {"user": _user_data(user), "workspaces": overview, "totals": totals}

@router.get("/billing/plans")
def billing_plans():
    configured = bool(os.getenv("STRIPE_SECRET_KEY") and os.getenv("STRIPE_WEBHOOK_SECRET"))
    return {"currency": "USD", "billing_status": "configured" if configured else "not_configured", "plans": [
        {"id": "free", "name": "Free", "price_monthly": 0, "limits": {"events": 100, "members": 1},
         "features": ["Local diagnostics", "Core fix suggestions", "Personal history"]},
        {"id": "pro", "name": "Pro", "price_monthly": 12, "checkout_enabled": configured and bool(os.getenv("STRIPE_PRICE_ID_PRO")), "limits": {"events": 2000, "members": 1},
         "features": ["Cloud diagnostics", "Project insights", "Priority processing"]},
        {"id": "team", "name": "Team", "price_monthly": 39, "checkout_enabled": configured and bool(os.getenv("STRIPE_PRICE_ID_TEAM")), "limits": {"events": 10000, "members": 10},
         "features": ["Shared workspaces", "Team analytics", "Centralized usage"]},
        {"id": "business", "name": "Business", "price_monthly": 99, "checkout_enabled": configured and bool(os.getenv("STRIPE_PRICE_ID_BUSINESS")), "limits": {"events": 50000, "members": 50},
         "features": ["Organization analytics", "Policy controls", "Usage reporting"]}]}
