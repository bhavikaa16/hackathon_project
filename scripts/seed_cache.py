from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import boto3

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from aadesh.extraction.postprocess import RawDirective, RawExtraction  # noqa: E402
from aadesh.models import ExtractionTrace, IST, TraceStep  # noqa: E402

EXPECTED_DIR = BACKEND_DIR / "fixtures" / "expected"
FIXTURES_DATA_DIR = BACKEND_DIR / "aadesh" / "fixtures_data"

FIXTURES: dict[str, tuple[str, str]] = {
    "f1_dm_circular": ("f1_dm_circular.png", "image"),
    "f2_caqm_grap4": ("f2_caqm_grap4.txt", "text"),
    "f3_school_whatsapp": ("f3_school_whatsapp.txt", "text"),
    "f4_stale_forward": ("f4_stale_forward.png", "image"),
    "f4b_rwa_forward": ("f4b_rwa_forward.txt", "text"),
    "f5_smudged_notice": ("f5_smudged_notice.png", "image"),
    "f6_dm_extension": ("f6_dm_extension.png", "image"),
}


def compute_source_sha(filename: str, source_type: str) -> str:
    path = FIXTURES_DATA_DIR / filename
    if source_type == "text":
        normalized = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_to_raw(exp: dict) -> RawExtraction:
    needs = set(exp.get("needs_confirmation") or [])
    field_status: dict[str, str] = {}
    field_confidence: dict[str, float] = {}

    if exp.get("issued_at") is None:
        field_status["issued_at"] = "missing"
        field_confidence["issued_at"] = 0.95
    else:
        field_status["issued_at"] = "ok"
        field_confidence["issued_at"] = 0.98

    if "effective_from" in needs:
        field_status["effective_from"] = "illegible"
        field_confidence["effective_from"] = 0.25
    elif exp.get("effective_from") is None:
        field_status["effective_from"] = "missing"
        field_confidence["effective_from"] = 0.95
    else:
        field_status["effective_from"] = "ok"
        field_confidence["effective_from"] = 0.98

    if exp.get("until_further_orders"):
        field_status["effective_to"] = "missing"
        field_confidence["effective_to"] = 0.95
    elif exp.get("effective_to") is None:
        field_status["effective_to"] = "missing"
        field_confidence["effective_to"] = 0.95
    else:
        field_status["effective_to"] = "ok"
        field_confidence["effective_to"] = 0.98

    field_status["directives"] = "ok"
    field_confidence["directives"] = 0.98

    directives = [
        RawDirective(
            scope=d["scope"],
            effect=d["effect"],
            start_time=d.get("start_time"),
            note=d.get("note"),
        )
        for d in exp.get("directives", [])
    ]
    return RawExtraction(
        issuer_raw=exp["issuer_raw"],
        issued_at=exp.get("issued_at"),
        effective_from=exp.get("effective_from"),
        effective_to=exp.get("effective_to"),
        until_further_orders=bool(exp.get("until_further_orders", False)),
        directives=directives,
        language=exp.get("language", "mixed"),
        field_status=field_status,  # type: ignore[arg-type]
        field_confidence=field_confidence,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed DynamoDB raw extraction cache from expected fixtures.")
    parser.add_argument("--table", default="AadeshTable")
    parser.add_argument("--region", default="ap-south-1")
    parser.add_argument("--all", action="store_true", help="Seed all 7 fixtures")
    parser.add_argument("--exclude", nargs="*", default=[], help="Fixture IDs to exclude (e.g. f1_dm_circular)")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing cache entries")
    args = parser.parse_args()

    exclude = set(args.exclude or [])
    targets = list(FIXTURES.keys()) if args.all else [k for k in FIXTURES if k not in exclude]
    targets = [k for k in targets if k not in exclude]

    table = boto3.resource("dynamodb", region_name=args.region).Table(args.table)
    seeded = 0
    skipped = 0

    for fid in targets:
        filename, source_type = FIXTURES[fid]
        sha = compute_source_sha(filename, source_type)
        exp = json.loads((EXPECTED_DIR / f"{fid}.json").read_text(encoding="utf-8"))
        raw = expected_to_raw(exp)
        now = datetime.now(IST)
        trace = ExtractionTrace(
            source_sha256=sha,
            model_profile="seeded",
            model_id="seeded-expected-v1",
            cache_hit=True,
            steps=[
                TraceStep(
                    step=1,
                    kind="cache_hit",
                    name="seed_cache",
                    started_at=now,
                    duration_ms=0,
                    summary=f"Pre-seeded raw extraction for {fid}.",
                    payload={"fixture_id": fid},
                )
            ],
            total_ms=0,
            outcome="needs_confirmation" if exp.get("needs_confirmation") else "ok",
            claim_id=sha,
        )
        item = {
            "PK": f"CACHE#{sha}",
            "SK": "EXTRACT#v1",
            "source_sha256": sha,
            "raw_extraction_json": raw.model_dump_json(),
            "trace_json": trace.model_dump_json(),
            "model_id": "seeded-expected-v1",
            "latency_ms": 0,
            "created_at": now.isoformat(),
        }
        try:
            if args.overwrite:
                table.put_item(Item=item)
            else:
                table.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
            seeded += 1
            print(f"[SEEDED] {fid} sha={sha[:12]}")
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            skipped += 1
            print(f"[EXISTS] {fid} sha={sha[:12]}")

    print(f"Done: seeded={seeded} skipped={skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
