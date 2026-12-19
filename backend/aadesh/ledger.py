from __future__ import annotations

from datetime import datetime, time
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from aadesh.config import get_aws_region, get_table_name
from aadesh.models import ClaimRecord, CohortVerdict, DecisionReceipt, IST

_TABLE_CACHE: dict[tuple[str, str], Any] = {}


class ReplayRejected(Exception):
    """Raised when an append-only claim_id already exists in DynamoDB."""

    def __init__(self, claim_id: str, aws_error_code: str = "ConditionalCheckFailedException") -> None:
        super().__init__(f"Replay rejected for claim_id={claim_id} ({aws_error_code})")
        self.claim_id = claim_id
        self.aws_error_code = aws_error_code


def get_table(table_name: str | None = None, region: str | None = None) -> Any:
    name = table_name or get_table_name()
    if not name:
        raise RuntimeError("TABLE_NAME environment variable is not set")
    reg = region or get_aws_region()
    key = (reg, name)
    if key not in _TABLE_CACHE:
        resource = boto3.resource("dynamodb", region_name=reg)
        _TABLE_CACHE[key] = resource.Table(name)
    return _TABLE_CACHE[key]


def append_claim(household_id: str, claim: ClaimRecord, *, table: Any = None) -> dict[str, Any]:
    """Append a claim to the append-only ledger (Section 8a). Rejects replays with ReplayRejected."""
    tbl = table or get_table()
    ingested_iso = (claim.ingested_at or datetime.now(IST)).isoformat()
    item = {
        "PK": f"HH#{household_id}",
        "SK": f"CLAIM#{claim.claim_id}",
        "claim_id": claim.claim_id,
        "claim_json": claim.model_dump_json(),
        "source_sha256": claim.source_sha256,
        "ingested_at": ingested_iso,
    }
    try:
        tbl.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            raise ReplayRejected(claim.claim_id, code) from exc
        raise
    return item


def get_claim(
    household_id: str,
    claim_id: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> ClaimRecord | None:
    tbl = table or get_table()
    resp = tbl.get_item(
        Key={"PK": f"HH#{household_id}", "SK": f"CLAIM#{claim_id}"},
        ConsistentRead=consistent,
    )
    item = resp.get("Item")
    if not item:
        return None
    return ClaimRecord.model_validate_json(item["claim_json"])


def list_claims(
    household_id: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> list[ClaimRecord]:
    tbl = table or get_table()
    claims: list[ClaimRecord] = []
    kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("PK").eq(f"HH#{household_id}") & Key("SK").begins_with("CLAIM#"),
        "ConsistentRead": consistent,
    }
    while True:
        resp = tbl.query(**kwargs)
        for item in resp.get("Items", []):
            claims.append(ClaimRecord.model_validate_json(item["claim_json"]))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return claims


def get_verdict_item(
    household_id: str,
    member_id: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> dict[str, Any] | None:
    tbl = table or get_table()
    resp = tbl.get_item(
        Key={"PK": f"HH#{household_id}", "SK": f"VERDICT#{member_id}"},
        ConsistentRead=consistent,
    )
    return resp.get("Item")


def list_verdict_items(
    household_id: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> dict[str, dict[str, Any]]:
    tbl = table or get_table()
    out: dict[str, dict[str, Any]] = {}
    kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("PK").eq(f"HH#{household_id}") & Key("SK").begins_with("VERDICT#"),
        "ConsistentRead": consistent,
    }
    while True:
        resp = tbl.query(**kwargs)
        for item in resp.get("Items", []):
            member_id = item.get("member_id") or str(item["SK"]).removeprefix("VERDICT#")
            out[member_id] = item
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return out


def verdict_from_item(item: dict[str, Any]) -> CohortVerdict:
    receipt = DecisionReceipt.model_validate_json(item["receipt_json"])
    raw_start = item.get("start_time") or ""
    parsed_start = time.fromisoformat(raw_start) if raw_start else None
    return CohortVerdict(
        household_id=item["household_id"],
        member_id=item["member_id"],
        target_date=receipt.target_date,
        as_of=receipt.as_of,
        state=item["state"],
        start_time=parsed_start,
        determining_claim_ids=[
            d.claim_id for d in receipt.decisions if d.status == "WINS"
        ],
        pending_claim_ids=list(item.get("pending_claim_ids") or []),
        version=int(item.get("version", 0)),
        last_definite_key=item.get("last_definite_key"),
        receipt=receipt,
    )


def put_cache(
    source_sha256: str,
    raw_extraction_json: str,
    trace_json: str,
    model_id: str,
    latency_ms: int,
    *,
    table: Any = None,
) -> bool:
    """First-writer-wins extraction cache (Section 8c). Returns True if newly written."""
    tbl = table or get_table()
    item = {
        "PK": f"CACHE#{source_sha256}",
        "SK": "EXTRACT#v1",
        "source_sha256": source_sha256,
        "raw_extraction_json": raw_extraction_json,
        "trace_json": trace_json,
        "model_id": model_id,
        "latency_ms": int(latency_ms),
        "created_at": datetime.now(IST).isoformat(),
    }
    try:
        tbl.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
        return True
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            return False
        raise


def get_cache(
    source_sha256: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> dict[str, Any] | None:
    tbl = table or get_table()
    resp = tbl.get_item(
        Key={"PK": f"CACHE#{source_sha256}", "SK": "EXTRACT#v1"},
        ConsistentRead=consistent,
    )
    return resp.get("Item")
