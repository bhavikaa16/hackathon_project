from __future__ import annotations

import base64
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import boto3
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mangum import Mangum
from pydantic import BaseModel

from aadesh.config import (
    get_aws_region,
    get_digest_function_arn,
    get_extract_function_name,
    get_orders_bucket,
    get_scheduler_role_arn,
    get_target_date,
)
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
    get_table,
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
    ExtractionTrace,
    IST,
    TimelineSnapshot,
)
from aadesh.recompute import definite_key, recompute_household
from aadesh.resolver import resolve

_FIXTURES_DATA_DIR = Path(__file__).resolve().parent / "fixtures_data"

_FIXTURE_MAP: dict[str, tuple[str, Literal["image", "text"], str]] = {
    "f1_dm_circular": ("f1_dm_circular.png", "image", "official_site"),
    "f2_caqm_grap4": ("f2_caqm_grap4.txt", "text", "official_site"),
    "f3_school_whatsapp": ("f3_school_whatsapp.txt", "text", "school_group"),
    "f4_stale_forward": ("f4_stale_forward.png", "image", "forward"),
    "f4b_rwa_forward": ("f4b_rwa_forward.txt", "text", "forward"),
    "f5_smudged_notice": ("f5_smudged_notice.png", "image", "school_group"),
    "f6_dm_extension": ("f6_dm_extension.png", "image", "official_site"),
}

app = FastAPI(title="Aadesh API", version="0.1.0")

# Single source of truth for CORS headers and OPTIONS preflights.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConfirmRequest(BaseModel):
    household_id: str = HOUSEHOLD_ID
    field: ConfirmField
    value: Any


class SourceIngestRequest(BaseModel):
    source_type: Literal["image", "text"]
    filename: str = "upload"
    content_b64: str | None = None
    text: str | None = None
    source_channel: Literal["official_site", "school_group", "forward", "unknown"] = "forward"
    suppress_alerts: bool = False


def _enqueue_extraction(
    hh: str,
    raw_bytes: bytes,
    source_type: Literal["image", "text"],
    ext: str,
    source_channel: str,
    suppress_alerts: bool,
) -> str:
    if source_type == "text":
        normalized = raw_bytes.decode("utf-8").replace("\r\n", "\n").strip()
        upload_bytes = normalized.encode("utf-8")
        source_sha = hashlib.sha256(upload_bytes).hexdigest()
    else:
        upload_bytes = raw_bytes
        source_sha = hashlib.sha256(upload_bytes).hexdigest()

    bucket = get_orders_bucket()
    extract_fn = get_extract_function_name()
    if not bucket or not extract_fn:
        raise HTTPException(
            status_code=503,
            detail="ORDERS_BUCKET or EXTRACT_FUNCTION_NAME is not configured",
        )

    s3_key = f"orders/{source_sha}.{ext.lstrip('.')}"
    region = get_aws_region()
    s3 = boto3.client("s3", region_name=region)
    content_type = "image/png" if source_type == "image" else "text/plain; charset=utf-8"
    s3.put_object(Bucket=bucket, Key=s3_key, Body=upload_bytes, ContentType=content_type)

    table = get_table()
    initial_trace = ExtractionTrace(
        source_sha256=source_sha,
        model_profile="queued",
        cache_hit=False,
    )
    table.put_item(
        Item={
            "PK": f"JOB#{hh}#{source_sha}",
            "SK": "STATUS",
            "household_id": hh,
            "job_id": source_sha,
            "status": "QUEUED",
            "trace_json": initial_trace.model_dump_json(),
            "claim_id": "",
            "error": "",
            "updated_at": datetime.now(IST).isoformat(),
        }
    )

    lam = boto3.client("lambda", region_name=region)
    payload = {
        "household_id": hh,
        "job_id": source_sha,
        "source_sha256": source_sha,
        "source_type": source_type,
        "s3_key": s3_key,
        "source_channel": source_channel,
        "suppress_alerts": suppress_alerts,
    }
    lam.invoke(
        FunctionName=extract_fn,
        InvocationType="Event",
        Payload=json.dumps(payload).encode("utf-8"),
    )
    return source_sha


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


@app.post("/households/{hh}/sources")
def ingest_source(hh: str, body: SourceIngestRequest):
    if body.source_type == "image":
        if not body.content_b64:
            raise HTTPException(status_code=400, detail="content_b64 is required for image sources")
        try:
            raw_bytes = base64.b64decode(body.content_b64)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid base64 payload: {exc}") from exc
        ext = Path(body.filename).suffix.lstrip(".") or "png"
    else:
        if body.text is None or not body.text.strip():
            raise HTTPException(status_code=400, detail="text is required for text sources")
        raw_bytes = body.text.encode("utf-8")
        ext = "txt"

    job_id = _enqueue_extraction(
        hh,
        raw_bytes,
        body.source_type,
        ext,
        body.source_channel,
        body.suppress_alerts,
    )
    return JSONResponse(status_code=202, content={"job_id": job_id})


@app.post("/households/{hh}/fixtures/{fixture_id}/ingest")
def ingest_fixture(
    hh: str,
    fixture_id: str,
    suppress_alerts: bool = Query(False),
):
    if fixture_id not in _FIXTURE_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown fixture_id: {fixture_id}")
    filename, source_type, source_channel = _FIXTURE_MAP[fixture_id]
    path = _FIXTURES_DATA_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Fixture file missing: {filename}")
    raw_bytes = path.read_bytes()
    ext = path.suffix.lstrip(".") or ("png" if source_type == "image" else "txt")

    job_id = _enqueue_extraction(
        hh,
        raw_bytes,
        source_type,
        ext,
        source_channel,
        suppress_alerts,
    )
    return JSONResponse(status_code=202, content={"job_id": job_id, "fixture_id": fixture_id})


@app.get("/households/{hh}/jobs/{job_id}")
def get_job(hh: str, job_id: str):
    table = get_table()
    item = table.get_item(
        Key={"PK": f"JOB#{hh}#{job_id}", "SK": "STATUS"},
        ConsistentRead=True,
    ).get("Item")
    if not item:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    raw_trace = item.get("trace_json")
    trace_obj = json.loads(raw_trace) if raw_trace else None
    return {
        "job_id": item.get("job_id", job_id),
        "status": item.get("status", "UNKNOWN"),
        "trace": trace_obj,
        "claim_id": item.get("claim_id") or None,
        "error": item.get("error") or None,
        "updated_at": item.get("updated_at"),
    }


class SimulateDigestRequest(BaseModel):
    household_id: str = HOUSEHOLD_ID


@app.post("/demo/simulate-digest")
def simulate_digest(body: SimulateDigestRequest | None = None):
    hh = (body.household_id if body else HOUSEHOLD_ID) or HOUSEHOLD_ID
    digest_arn = get_digest_function_arn()
    role_arn = get_scheduler_role_arn()
    if not digest_arn or not role_arn:
        raise HTTPException(
            status_code=503,
            detail="DIGEST_FUNCTION_ARN or SCHEDULER_ROLE_ARN is not configured",
        )

    now_utc = datetime.now(timezone.utc)
    fires_at = now_utc + timedelta(seconds=60)
    epoch = int(now_utc.timestamp())
    schedule_name = f"aadesh-digest-{epoch}"
    schedule_expr = f"at({fires_at:%Y-%m-%dT%H:%M:%S})"

    scheduler = boto3.client("scheduler", region_name=get_aws_region())
    scheduler.create_schedule(
        Name=schedule_name,
        ScheduleExpression=schedule_expr,
        ScheduleExpressionTimezone="UTC",
        FlexibleTimeWindow={"Mode": "OFF"},
        ActionAfterCompletion="DELETE",
        Target={
            "Arn": digest_arn,
            "RoleArn": role_arn,
            "Input": json.dumps({"household_id": hh}),
        },
    )
    return {
        "schedule_name": schedule_name,
        "fires_at_utc": fires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "household_id": hh,
    }


handler = Mangum(app, lifespan="off")
