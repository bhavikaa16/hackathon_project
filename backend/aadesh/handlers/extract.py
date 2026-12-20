from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any

import boto3

from aadesh.config import get_aws_region, get_model_profile, get_orders_bucket
from aadesh.extraction.agent import run_extraction_agent
from aadesh.extraction.cache import get_cached_extraction, put_cached_extraction
from aadesh.extraction.postprocess import RawExtraction, raw_to_claim
from aadesh.ledger import ReplayRejected, append_claim, get_table
from aadesh.models import ExtractionTrace, IST, TraceStep
from aadesh.recompute import recompute_household


def _update_job(
    table: Any,
    household_id: str,
    job_id: str,
    *,
    status: str,
    trace: ExtractionTrace,
    claim_id: str | None = None,
    error: str | None = None,
) -> None:
    now_iso = datetime.now(IST).isoformat()
    table.put_item(
        Item={
            "PK": f"JOB#{household_id}#{job_id}",
            "SK": "STATUS",
            "household_id": household_id,
            "job_id": job_id,
            "status": status,
            "trace_json": trace.model_dump_json(),
            "claim_id": claim_id or "",
            "error": error or "",
            "updated_at": now_iso,
        }
    )


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    hh = str(event["household_id"])
    job_id = str(event.get("job_id") or event["source_sha256"])
    source_sha256 = str(event["source_sha256"])
    source_type = str(event["source_type"])
    s3_key = str(event["s3_key"])
    source_channel = str(event.get("source_channel", "forward"))
    suppress_alerts = bool(event.get("suppress_alerts", False))

    table = get_table()
    t0 = time.perf_counter()
    trace = ExtractionTrace(
        source_sha256=source_sha256,
        model_profile=get_model_profile(),
        cache_hit=False,
    )

    def _push_step(cur_trace: ExtractionTrace) -> None:
        cur_trace.total_ms = int((time.perf_counter() - t0) * 1000)
        _update_job(table, hh, job_id, status="EXTRACTING", trace=cur_trace)

    try:
        # Step 1: Check SHA-256 raw extraction cache (Section 8c).
        s_lookup = datetime.now(IST)
        t_lookup = time.perf_counter()
        cached = get_cached_extraction(source_sha256, consistent=True, table=table)
        lookup_ms = int((time.perf_counter() - t_lookup) * 1000)

        if cached is not None:
            trace.cache_hit = True
            trace.model_id = str(cached.get("model_id") or "cache")
            trace.steps.append(
                TraceStep(
                    step=1,
                    kind="cache_hit",
                    name="cache_lookup",
                    started_at=s_lookup,
                    duration_ms=lookup_ms,
                    summary=f"Cache HIT for {source_sha256[:12]} (model={trace.model_id}).",
                    payload={"source_sha256": source_sha256, "model_id": trace.model_id},
                )
            )
            trace.total_ms = int((time.perf_counter() - t0) * 1000)
            _update_job(table, hh, job_id, status="CACHE_HIT", trace=trace)
            raw = RawExtraction.model_validate_json(cached["raw_extraction_json"])
        else:
            trace.steps.append(
                TraceStep(
                    step=1,
                    kind="cache_miss",
                    name="cache_lookup",
                    started_at=s_lookup,
                    duration_ms=lookup_ms,
                    summary=f"Cache MISS for {source_sha256[:12]}; starting extraction.",
                    payload={"source_sha256": source_sha256},
                )
            )
            _update_job(table, hh, job_id, status="EXTRACTING", trace=trace)

            s3 = boto3.client("s3", region_name=get_aws_region())
            obj = s3.get_object(Bucket=get_orders_bucket(), Key=s3_key)
            raw_bytes = obj["Body"].read()
            source_bytes = raw_bytes if source_type == "image" else None
            source_text = raw_bytes.decode("utf-8") if source_type == "text" else None

            raw, model_id, latency_ms = run_extraction_agent(
                source_sha256=source_sha256,
                source_type=source_type,
                source_bytes=source_bytes,
                source_text=source_text,
                trace=trace,
                on_step=_push_step,
            )
            trace.model_id = model_id
            trace.total_ms = int((time.perf_counter() - t0) * 1000)
            put_cached_extraction(
                source_sha256=source_sha256,
                raw_extraction_json=raw.model_dump_json(),
                trace_json=trace.model_dump_json(),
                model_id=model_id,
                latency_ms=latency_ms,
                table=table,
            )

        # Step 2: Deterministic post-processing (issuer registry + needs_confirmation).
        s_val = datetime.now(IST)
        t_val = time.perf_counter()
        _update_job(table, hh, job_id, status="VALIDATING", trace=trace)

        claim = raw_to_claim(
            raw,
            source_sha256=source_sha256,
            source_type=source_type,  # type: ignore[arg-type]
            source_channel=source_channel,  # type: ignore[arg-type]
            s3_key=s3_key,
            synthetic=True,
        )
        val_ms = int((time.perf_counter() - t_val) * 1000)
        trace.steps.append(
            TraceStep(
                step=len(trace.steps) + 1,
                kind="validation",
                name="postprocess.raw_to_claim",
                started_at=s_val,
                duration_ms=val_ms,
                summary=(
                    f"Resolved issuer={claim.issuer_id or 'UNKNOWN'} ({claim.issuer_kind}), "
                    f"directives={len(claim.directives)}, needs_confirmation={claim.needs_confirmation}."
                ),
                payload={
                    "issuer_id": claim.issuer_id,
                    "issuer_kind": claim.issuer_kind,
                    "needs_confirmation": claim.needs_confirmation,
                },
            )
        )

        # Step 3: Append to append-only ledger (handle duplicate replay gracefully).
        replayed = False
        try:
            append_claim(hh, claim, table=table)
        except ReplayRejected:
            replayed = True

        # Step 4: Recompute household verdicts (OCC).
        recomp = recompute_household(hh, suppress_alerts=suppress_alerts, table=table)

        final_status = "NEEDS_CONFIRMATION" if claim.needs_confirmation else "DONE"
        trace.outcome = "needs_confirmation" if claim.needs_confirmation else "ok"
        trace.claim_id = claim.claim_id
        trace.total_ms = int((time.perf_counter() - t0) * 1000)
        _update_job(
            table,
            hh,
            job_id,
            status=final_status,
            trace=trace,
            claim_id=claim.claim_id,
        )
        print(json.dumps({
            "event": "EXTRACT_COMPLETE",
            "household_id": hh,
            "job_id": job_id,
            "claim_id": claim.claim_id,
            "status": final_status,
            "cache_hit": trace.cache_hit,
            "replayed": replayed,
            "recompute": recomp,
        }))
        return {"ok": True, "status": final_status, "claim_id": claim.claim_id, "cache_hit": trace.cache_hit}

    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        trace.outcome = "failed"
        trace.validation_errors.append(err_msg)
        trace.steps.append(
            TraceStep(
                step=len(trace.steps) + 1,
                kind="error",
                name="extract_failed",
                started_at=datetime.now(IST),
                duration_ms=0,
                summary=err_msg[:200],
                payload={"error": err_msg[:500]},
            )
        )
        trace.total_ms = int((time.perf_counter() - t0) * 1000)
        _update_job(table, hh, job_id, status="FAILED", trace=trace, error=err_msg[:500])
        print(json.dumps({
            "event": "EXTRACT_FAILED",
            "household_id": hh,
            "job_id": job_id,
            "error": err_msg[:500],
        }))
        return {"ok": False, "status": "FAILED", "error": err_msg[:500]}
