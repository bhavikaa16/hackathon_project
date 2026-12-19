from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mangum import Mangum
from pydantic import BaseModel

from aadesh.config import get_target_date, is_local_dev
from aadesh.households import (
    HOUSEHOLD_ID,
    MEMBERS,
    SCRUBBER_END,
    SCRUBBER_START,
)
from aadesh.ledger import (
    ReplayRejected,
    append_claim,
    get_claim,
    list_claims,
    list_verdict_items,
    verdict_from_item,
)
from aadesh.models import (
    ClaimRecord,
    CohortVerdict,
    ConfirmField,
    DEFINITE_STATES,
    Directive,
    TimelineSnapshot,
)
from aadesh.recompute import definite_key, recompute_household
from aadesh.resolver import resolve

app = FastAPI(title="Aadesh API", version="0.1.0")

if is_local_dev():
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


class ConfirmRequest(BaseModel):
    household_id: str = HOUSEHOLD_ID
    field: ConfirmField
    value: Any


@app.get("/health")
def health() -> dict[str, bool]:
    # Must never import strands.
    return {"ok": True}


@app.get("/households/{hh}")
def get_household(hh: str) -> dict[str, Any]:
    return {
        "household_id": hh,
        "target_date": get_target_date().isoformat(),
        "scrubber_start": SCRUBBER_START.isoformat(),
        "scrubber_end": SCRUBBER_END.isoformat(),
        "members": [
            {
                "member_id": m.member_id,
                "display_name": m.display_name,
                "grade": m.grade,
                "board": m.board,
                "school_id": m.school_id,
                "district": m.district,
            }
            for m in MEMBERS.values()
        ],
    }


@app.get("/households/{hh}/verdicts")
def get_verdicts(hh: str) -> dict[str, CohortVerdict]:
    items = list_verdict_items(hh, consistent=True)
    td = get_target_date()
    out: dict[str, CohortVerdict] = {}
    for member_id, member in MEMBERS.items():
        if member_id in items:
            out[member_id] = verdict_from_item(items[member_id])
        else:
            out[member_id] = resolve([], member, target_date=td, as_of=None, household_id=hh)
    return out


@app.get("/households/{hh}/claims")
def get_claims(hh: str) -> list[ClaimRecord]:
    return list_claims(hh, consistent=True)


@app.get("/households/{hh}/timeline")
def get_timeline(
    hh: str,
    from_ts: str = Query(..., alias="from"),
    to_ts: str = Query(..., alias="to"),
    step_minutes: int = Query(1, ge=1, le=60),
) -> list[TimelineSnapshot]:
    try:
        start_dt = datetime.fromisoformat(from_ts)
        end_dt = datetime.fromisoformat(to_ts)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid ISO timestamp: {exc}") from exc
    if start_dt.tzinfo is None or end_dt.tzinfo is None:
        raise HTTPException(status_code=400, detail="Timestamps must include timezone offset")
    if end_dt < start_dt:
        raise HTTPException(status_code=400, detail="to must be >= from")

    claims = list_claims(hh, consistent=True)
    td = get_target_date()
    snapshots: list[TimelineSnapshot] = []
    prev_definite: dict[str, str] = {}
    current = start_dt
    step = timedelta(minutes=step_minutes)
    max_steps = 180

    while current <= end_dt and len(snapshots) < max_steps:
        visible = sum(
            1
            for c in claims
            if c.issued_at is None or c.issued_at <= current
        )
        verdicts: dict[str, CohortVerdict] = {}
        flips: list[str] = []
        for member_id, member in MEMBERS.items():
            v = resolve(claims, member, target_date=td, as_of=current, household_id=hh)
            verdicts[member_id] = v
            if v.state in DEFINITE_STATES:
                dk = definite_key(v.state, v.start_time)
                if member_id in prev_definite and prev_definite[member_id] != dk:
                    flips.append(member_id)
                prev_definite[member_id] = dk

        snapshots.append(
            TimelineSnapshot(
                as_of=current,
                claims_visible=visible,
                verdicts=verdicts,
                flips_from_previous=flips,
            )
        )
        current = current + step

    return snapshots


@app.post("/households/{hh}/claims")
def post_claim(
    hh: str,
    claim: ClaimRecord,
    suppress_alerts: bool = Query(False),
):
    try:
        append_claim(hh, claim)
    except ReplayRejected as exc:
        return JSONResponse(
            status_code=409,
            content={
                "error": "REPLAY",
                "aws_error_code": exc.aws_error_code,
                "claim_id": exc.claim_id,
            },
        )
    recompute = recompute_household(hh, suppress_alerts=suppress_alerts)
    return JSONResponse(
        status_code=201,
        content={
            "accepted": True,
            "claim_id": claim.claim_id,
            "recompute": recompute,
        },
    )


@app.post("/claims/{claim_id}/confirm")
def confirm_claim(claim_id: str, body: ConfirmRequest):
    parent = get_claim(body.household_id, claim_id, consistent=True)
    if parent is None:
        raise HTTPException(status_code=404, detail=f"Claim not found: {claim_id}")

    patch: dict[str, Any] = {
        "needs_confirmation": [],
        "confirmed_by_user": True,
        "parent_claim_id": parent.claim_id,
    }
    if body.field == "issued_at":
        parsed = datetime.fromisoformat(str(body.value))
        patch["issued_at"] = parsed
        canonical_val = parsed.isoformat()
    elif body.field == "effective_from":
        parsed_d = date.fromisoformat(str(body.value))
        patch["effective_from"] = parsed_d
        canonical_val = parsed_d.isoformat()
    elif body.field == "effective_to":
        parsed_d = date.fromisoformat(str(body.value))
        patch["effective_to"] = parsed_d
        patch["until_further_orders"] = False
        canonical_val = parsed_d.isoformat()
    elif body.field == "directives":
        dirs = [Directive.model_validate(d) for d in body.value]
        patch["directives"] = dirs
        canonical_val = json.dumps([d.model_dump(mode="json") for d in dirs], sort_keys=True)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported field: {body.field}")

    new_id = hashlib.sha256(
        f"{parent.source_sha256}|{parent.claim_id}|{body.field}={canonical_val}".encode("utf-8")
    ).hexdigest()
    patch["claim_id"] = new_id

    confirmed = parent.model_copy(update=patch)
    confirmed = ClaimRecord.model_validate(confirmed.model_dump())

    try:
        append_claim(body.household_id, confirmed)
    except ReplayRejected as exc:
        return JSONResponse(
            status_code=409,
            content={
                "error": "REPLAY",
                "aws_error_code": exc.aws_error_code,
                "claim_id": exc.claim_id,
            },
        )

    recompute = recompute_household(body.household_id, suppress_alerts=False)
    return JSONResponse(
        status_code=201,
        content={
            "accepted": True,
            "claim_id": confirmed.claim_id,
            "parent_claim_id": parent.claim_id,
            "recompute": recompute,
        },
    )


# Stubs for Phases 3 and 4
@app.post("/households/{hh}/sources")
def ingest_source_stub(hh: str):
    raise HTTPException(status_code=501, detail="Source extraction is implemented in Phase 3")


@app.post("/households/{hh}/fixtures/{fixture_id}/ingest")
def ingest_fixture_stub(hh: str, fixture_id: str):
    raise HTTPException(status_code=501, detail="Fixture ingestion is implemented in Phase 3")


@app.get("/households/{hh}/jobs/{job_id}")
def get_job_stub(hh: str, job_id: str):
    raise HTTPException(status_code=501, detail="Extraction job status is implemented in Phase 3")


@app.post("/demo/simulate-digest")
def simulate_digest_stub():
    raise HTTPException(status_code=501, detail="Digest scheduler is implemented in Phase 4")


handler = Mangum(app, lifespan="off")
