from __future__ import annotations

from datetime import datetime
from typing import Any

from botocore.exceptions import ClientError

from aadesh.config import get_extractor_version
from aadesh.ledger import get_table
from aadesh.models import IST


def _cache_sk() -> str:
    return f"EXTRACT#{get_extractor_version()}"


def get_cached_extraction(
    source_sha256: str,
    *,
    consistent: bool = True,
    table: Any = None,
) -> dict[str, Any] | None:
    """Look up raw extraction cache by source_sha256 (Section 8c)."""
    tbl = table or get_table()
    resp = tbl.get_item(
        Key={"PK": f"CACHE#{source_sha256}", "SK": _cache_sk()},
        ConsistentRead=consistent,
    )
    return resp.get("Item")


def put_cached_extraction(
    source_sha256: str,
    raw_extraction_json: str,
    trace_json: str,
    model_id: str,
    latency_ms: int,
    *,
    table: Any = None,
) -> bool:
    """First-writer-wins raw extraction cache write (Section 8c).

    Stores RAW extraction JSON (never post-processed ClaimRecord).
    Returns True if newly stored, False if already cached.
    """
    tbl = table or get_table()
    item = {
        "PK": f"CACHE#{source_sha256}",
        "SK": _cache_sk(),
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
