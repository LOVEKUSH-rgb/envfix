"""Budget-capped, empirical comparisons of workspace model connections.

The evaluator uses only user-supplied test cases and deterministic checks. It
does not publish vendor rankings or claim semantic quality from an LLM judge.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from credential_vault import decrypt_provider_secret
from database import get_db
from model_gateway import _call_provider

router = APIRouter(prefix="/api/workspaces/{workspace_id}/model-evaluations", tags=["model evaluations"])
SYSTEM_PROMPT = "Answer the test case directly and follow its requested format."


class EvaluationCase(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=12000)
    expected_contains: list[str] = Field(default_factory=list, max_length=10)
    require_json: bool = False

    @field_validator("id", "prompt")
    @classmethod
    def non_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value

    @field_validator("expected_contains")
    @classmethod
    def valid_expectations(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values]
        if any(not item for item in cleaned):
            raise ValueError("expected_contains entries cannot be blank")
        if any(len(item) > 256 for item in cleaned):
            raise ValueError("expected_contains entries must be 256 characters or fewer")
        return cleaned


class EvaluationCreate(BaseModel):
    connection_ids: list[str] = Field(min_length=1, max_length=3)
    cases: list[EvaluationCase] = Field(min_length=1, max_length=5)
    max_cost_usd: float = Field(gt=0, le=1)
    max_output_tokens: int = Field(default=512, ge=16, le=1024)

    @field_validator("connection_ids")
    @classmethod
    def unique_connections(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("connection_ids must be unique")
        return values

    @field_validator("cases")
    @classmethod
    def unique_case_ids(cls, values: list[EvaluationCase]) -> list[EvaluationCase]:
        if len({item.id for item in values}) != len(values):
            raise ValueError("case IDs must be unique")
        return values


def _require_admin(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required for paid model evaluations")


def _run_response(run: models.ModelEvaluationRun) -> dict:
    return {
        "id": run.id,
        "workspace_id": run.workspace_id,
        "status": run.status,
        "connection_ids": run.connection_ids_json,
        "suite": run.suite_json,
        "results": run.results_json,
        "max_cost_usd": run.max_cost_usd,
        "estimated_cost_usd": run.estimated_cost_usd,
        "actual_estimated_cost_usd": run.actual_estimated_cost_usd,
        "cost_estimates_complete": all(
            item.get("status") != "succeeded" or item.get("estimated_cost_usd") is not None
            for item in (run.results_json or [])
        ),
        "created_at": run.created_at,
        "completed_at": run.completed_at,
        "scoring_note": "Scores reflect only the deterministic checks supplied with each case; review outputs manually for semantic quality.",
    }


@router.post("", status_code=201)
async def create_evaluation(
    workspace_id: int,
    payload: EvaluationCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_admin(db, workspace_id, user)
    connections = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.workspace_id == workspace_id,
        models.ProviderConnection.id.in_(payload.connection_ids),
        models.ProviderConnection.is_enabled.is_(True),
    ).all()
    if len(connections) != len(payload.connection_ids):
        raise HTTPException(status_code=404, detail="One or more enabled workspace provider connections were not found")
    if any(c.input_cost_per_million_usd is None or c.output_cost_per_million_usd is None for c in connections):
        raise HTTPException(status_code=400, detail="Configure input and output token prices for every connection before benchmarking")

    system_prompt_bytes = len(SYSTEM_PROMPT.encode("utf-8"))
    total_input_bytes = sum(len(case.prompt.encode("utf-8")) + system_prompt_bytes for case in payload.cases)
    if total_input_bytes > 40000:
        raise HTTPException(status_code=400, detail="The combined benchmark prompts must be 40 KB or smaller")
    if sum(len(case.expected_contains) for case in payload.cases) > 50:
        raise HTTPException(status_code=400, detail="A benchmark suite may contain at most 50 deterministic text checks")
    estimated_cost = sum(
        (total_input_bytes * c.input_cost_per_million_usd
         + len(payload.cases) * payload.max_output_tokens * c.output_cost_per_million_usd) / 1_000_000
        for c in connections
    )
    if estimated_cost > payload.max_cost_usd:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "The conservative benchmark estimate exceeds max_cost_usd; reduce the suite/output cap or raise the explicit budget.",
                "estimated_cost_usd": round(estimated_cost, 8),
                "max_cost_usd": payload.max_cost_usd,
            },
        )

    run = models.ModelEvaluationRun(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        status="running",
        connection_ids_json=list(payload.connection_ids),
        suite_json=[case.model_dump() for case in payload.cases],
        results_json=[],
        max_cost_usd=payload.max_cost_usd,
        estimated_cost_usd=estimated_cost,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    results = []
    actual_total = 0.0
    priced_usage_count = 0
    budget_exhausted = False
    for connection in connections:
        if budget_exhausted:
            break
        try:
            api_key = decrypt_provider_secret(connection.encrypted_api_key)
        except RuntimeError:
            results.append({
                "connection_id": connection.id, "provider": connection.provider,
                "model": connection.default_model, "status": "failed",
                "error": "Saved credential could not be decrypted",
            })
            continue
        for case in payload.cases:
            per_call_estimate = (
                (len(case.prompt.encode("utf-8")) + system_prompt_bytes) * connection.input_cost_per_million_usd
                + payload.max_output_tokens * connection.output_cost_per_million_usd
            ) / 1_000_000
            if actual_total + per_call_estimate > payload.max_cost_usd:
                results.append({
                    "connection_id": connection.id, "provider": connection.provider,
                    "model": connection.default_model, "case_id": case.id,
                    "status": "skipped", "error": "Remaining benchmark budget is below the conservative estimate for this call",
                })
                budget_exhausted = True
                break
            try:
                output, input_tokens, output_tokens = await _call_provider(
                    connection.provider, api_key, connection.default_model,
                    case.prompt, payload.max_output_tokens, 0.0,
                    system_prompt=SYSTEM_PROMPT,
                )
                checks = {
                    "expected_contains": [
                        {"text": expected, "passed": expected.casefold() in output.casefold()}
                        for expected in case.expected_contains
                    ],
                    "json_valid": None,
                }
                if case.require_json:
                    import json
                    try:
                        json.loads(output)
                        checks["json_valid"] = True
                    except (ValueError, TypeError):
                        checks["json_valid"] = False
                evaluated = [item["passed"] for item in checks["expected_contains"]]
                if checks["json_valid"] is not None:
                    evaluated.append(checks["json_valid"])
                score = (sum(evaluated) / len(evaluated)) if evaluated else None
                cost = (
                    (input_tokens * connection.input_cost_per_million_usd
                     + output_tokens * connection.output_cost_per_million_usd) / 1_000_000
                    if input_tokens or output_tokens else None
                )
                if cost is None:
                    # Missing provider usage means spend cannot be measured safely;
                    # stop further paid calls rather than treating unknown as $0.
                    budget_exhausted = True
                else:
                    actual_total += cost
                    priced_usage_count += 1
                    if actual_total > payload.max_cost_usd:
                        budget_exhausted = True
                request_id = str(uuid.uuid4())
                db.add(models.ModelUsage(
                    id=str(uuid.uuid4()), request_id=request_id, workspace_id=workspace_id,
                    created_by_user_id=user.id, provider_connection_id=connection.id,
                    provider=connection.provider, model=connection.default_model,
                    prompt_tokens=input_tokens, completion_tokens=output_tokens,
                    total_tokens=input_tokens + output_tokens, estimated_cost_usd=cost,
                ))
                results.append({
                    "connection_id": connection.id, "provider": connection.provider,
                    "model": connection.default_model, "case_id": case.id,
                    "status": "succeeded", "output": output[:12000],
                    "prompt_tokens": input_tokens, "completion_tokens": output_tokens,
                    "estimated_cost_usd": cost, "checks": checks, "score": score,
                    "manual_review_required": True,
                })
                if budget_exhausted:
                    break
            except HTTPException as exc:
                results.append({
                    "connection_id": connection.id, "provider": connection.provider,
                    "model": connection.default_model, "case_id": case.id,
                    "status": "failed", "error": exc.detail,
                })
            except Exception:
                results.append({
                    "connection_id": connection.id, "provider": connection.provider,
                    "model": connection.default_model, "case_id": case.id,
                    "status": "failed", "error": "Unexpected evaluation error",
                })

    if budget_exhausted:
        completed_pairs = {(item.get("connection_id"), item.get("case_id")) for item in results}
        for connection in connections:
            for case in payload.cases:
                if (connection.id, case.id) not in completed_pairs:
                    results.append({
                        "connection_id": connection.id, "provider": connection.provider,
                        "model": connection.default_model, "case_id": case.id,
                        "status": "skipped", "error": "Benchmark stopped at the configured budget boundary",
                    })
    success_count = sum(1 for item in results if item["status"] == "succeeded")
    run.results_json = results
    run.actual_estimated_cost_usd = actual_total if priced_usage_count else None
    run.status = "completed" if success_count == len(connections) * len(payload.cases) else (
        "partial" if success_count else "failed"
    )
    run.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)
    return _run_response(run)


@router.get("")
def list_evaluations(
    workspace_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    member = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Workspace not found")
    rows = db.query(models.ModelEvaluationRun).filter(
        models.ModelEvaluationRun.workspace_id == workspace_id
    ).order_by(models.ModelEvaluationRun.created_at.desc()).limit(limit).all()
    return [_run_response(row) for row in rows]


@router.get("/{run_id}")
def get_evaluation(
    workspace_id: int,
    run_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    member = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Workspace not found")
    run = db.query(models.ModelEvaluationRun).filter(
        models.ModelEvaluationRun.id == run_id,
        models.ModelEvaluationRun.workspace_id == workspace_id,
    ).first()
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    return _run_response(run)
