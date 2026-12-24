"""Optional Stripe Checkout and verified subscription webhook integration."""
import os
from datetime import datetime, timezone
from typing import Optional

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/billing", tags=["Billing"])

PLAN_PRICE_ENV = {
    "pro": "STRIPE_PRICE_ID_PRO",
    "team": "STRIPE_PRICE_ID_TEAM",
    "business": "STRIPE_PRICE_ID_BUSINESS",
}
ALLOWED_PLANS = set(PLAN_PRICE_ENV)
MAX_STRIPE_WEBHOOK_BYTES = 1024 * 1024


async def _read_bounded_webhook_body(request: Request) -> bytes:
    """Read Stripe's raw signed payload without buffering unbounded request data."""
    declared = request.headers.get("content-length")
    if declared:
        try:
            declared_size = int(declared)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid webhook content length") from exc
        if declared_size < 0:
            raise HTTPException(status_code=400, detail="Invalid webhook content length")
        if declared_size > MAX_STRIPE_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="Stripe webhook payload exceeds the 1 MB limit")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_STRIPE_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="Stripe webhook payload exceeds the 1 MB limit")
        body.extend(chunk)
    return bytes(body)


class CheckoutRequest(BaseModel):
    workspace_id: int = Field(gt=0)
    plan: str


def _stripe_configured() -> bool:
    return bool(os.getenv("STRIPE_SECRET_KEY") and os.getenv("STRIPE_WEBHOOK_SECRET"))


def _workspace_for_admin(workspace_id: int, user: models.User, db: Session):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found or insufficient permissions")
    return db.query(models.Organization).filter(models.Organization.id == workspace_id).first()


@router.post("/checkout")
def create_checkout_session(
    payload: CheckoutRequest,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Create a hosted Stripe Checkout session; disabled until configured."""
    plan = payload.plan.strip().lower()
    if plan not in ALLOWED_PLANS:
        raise HTTPException(status_code=422, detail="Choose a paid plan: pro, team, or business")
    if not _stripe_configured():
        raise HTTPException(status_code=503, detail="Online billing is not configured yet")
    price_id = os.getenv(PLAN_PRICE_ENV[plan])
    if not price_id:
        raise HTTPException(status_code=503, detail=f"Stripe price for {plan} is not configured")
    workspace = _workspace_for_admin(payload.workspace_id, user, db)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    web_url = os.getenv("ENVFIX_WEB_URL", "http://localhost:5173").rstrip("/")
    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            customer=workspace.stripe_customer_id or None,
            customer_email=None if workspace.stripe_customer_id else user.email,
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=f"{web_url}/?billing=success&session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{web_url}/?billing=cancelled",
            client_reference_id=str(workspace.id),
            metadata={"workspace_id": str(workspace.id), "plan": plan},
            subscription_data={"metadata": {"workspace_id": str(workspace.id), "plan": plan}},
            allow_promotion_codes=True,
        )
    except stripe.StripeError as exc:
        raise HTTPException(status_code=502, detail="Unable to start checkout with the billing provider") from exc
    return {"checkout_url": session.url, "session_id": session.id}


@router.get("/workspace/{workspace_id}")
def get_workspace_billing(
    workspace_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    workspace = _workspace_for_admin(workspace_id, user, db)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return {
        "workspace_id": workspace.id,
        "plan": workspace.plan,
        "subscription_status": workspace.subscription_status,
        "current_period_end": workspace.current_period_end,
        "billing_configured": _stripe_configured(),
        "has_customer": bool(workspace.stripe_customer_id),
    }



@router.post("/portal")
def create_billing_portal(
    workspace_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Open Stripe's hosted customer portal for an existing subscription."""
    if not _stripe_configured():
        raise HTTPException(status_code=503, detail="Online billing is not configured yet")
    workspace = _workspace_for_admin(workspace_id, user, db)
    if not workspace or not workspace.stripe_customer_id:
        raise HTTPException(status_code=404, detail="No billing customer exists for this workspace")
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    web_url = os.getenv("ENVFIX_WEB_URL", "http://localhost:5173").rstrip("/")
    try:
        session = stripe.billing_portal.Session.create(
            customer=workspace.stripe_customer_id,
            return_url=f"{web_url}/",
        )
    except stripe.StripeError as exc:
        raise HTTPException(status_code=502, detail="Unable to open the billing portal") from exc
    return {"portal_url": session.url}

@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: Optional[str] = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
):
    """Verify Stripe's signature before applying subscription state changes."""
    secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    if not secret or not os.getenv("STRIPE_SECRET_KEY"):
        raise HTTPException(status_code=503, detail="Billing webhook is not configured")
    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe signature")
    payload = await _read_bounded_webhook_body(request)
    try:
        event = stripe.Webhook.construct_event(payload, stripe_signature, secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook signature or payload") from exc

    event_id = event["id"]
    event_type = event["type"]
    if db.query(models.StripeWebhookEvent).filter(models.StripeWebhookEvent.event_id == event_id).first():
        return {"received": True, "processed": True, "duplicate": True}
    obj = event["data"]["object"]
    metadata = obj.get("metadata") or {}
    workspace_id = metadata.get("workspace_id")
    if not workspace_id and event_type == "checkout.session.completed":
        workspace_id = obj.get("client_reference_id")
    if not workspace_id:
        return {"received": True, "processed": False}
    try:
        workspace_id = int(workspace_id)
    except (TypeError, ValueError):
        return {"received": True, "processed": False}
    workspace = db.query(models.Organization).filter(models.Organization.id == workspace_id).first()
    if not workspace:
        return {"received": True, "processed": False}

    if event_type == "checkout.session.completed":
        workspace.stripe_customer_id = obj.get("customer") or workspace.stripe_customer_id
        workspace.stripe_subscription_id = obj.get("subscription") or workspace.stripe_subscription_id
        # Grant paid entitlements only after the subscription lifecycle webhook confirms status.
        workspace.subscription_status = "pending"
    elif event_type in ("customer.subscription.updated", "customer.subscription.deleted"):
        workspace.stripe_customer_id = obj.get("customer") or workspace.stripe_customer_id
        workspace.stripe_subscription_id = obj.get("id") or workspace.stripe_subscription_id
        workspace.subscription_status = obj.get("status", "canceled")
        if event_type == "customer.subscription.deleted":
            workspace.subscription_status = "canceled"
            workspace.plan = "free"
        elif workspace.subscription_status in ("active", "trialing"):
            workspace.plan = metadata.get("plan", workspace.plan)
        else:
            workspace.plan = "free"
        period_end = obj.get("current_period_end")
        workspace.current_period_end = (
            datetime.fromtimestamp(period_end, tz=timezone.utc) if period_end else None
        )
    else:
        return {"received": True, "processed": False}

    db.add(models.StripeWebhookEvent(event_id=event_id, event_type=event_type))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"received": True, "processed": True, "duplicate": True}
    return {"received": True, "processed": True}
