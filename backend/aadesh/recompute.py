from __future__ import annotations

import random
import time as pytime
from datetime import date, datetime, time
from typing import Any

from botocore.exceptions import ClientError

from aadesh.config import get_target_date
from aadesh.households import MEMBERS, Member
from aadesh.ledger import get_table, get_verdict_item, list_claims
from aadesh.models import DEFINITE_STATES, IST
from aadesh.resolver import resolve


def definite_key(state: str, start_time: time | None) -> str:
    return f"{state}@{start_time or ''}"


def recompute_member(
    household_id: str,
    member: Member,
    *,
    suppress_alerts: bool = False,
    target_date: date | None = None,
    table: Any = None,
    max_attempts: int = 8,
    before_write_hook: Any = None,
) -> dict[str, Any]:
    """Read version -> read ledger (consistent) -> resolve -> OCC write (Section 8b)."""
    tbl = table or get_table()
    td = target_date or get_target_date()
    occ_conflicts = 0

    for attempt in range(1, max_attempts + 1):
        prev = get_verdict_item(household_id, member.member_id, consistent=True, table=tbl)
        expected_version = int(prev["version"]) if prev else 0
        prev_digest = prev.get("ledger_digest") if prev else None
        prev_last_def = prev.get("last_definite_key") if prev else None

        claims = list_claims(household_id, consistent=True, table=tbl)
        verdict = resolve(claims, member, target_date=td, as_of=None, household_id=household_id)

        if prev is not None and prev_digest == verdict.receipt.ledger_digest:
            return {
                "attempts": attempt,
                "occ_conflicts": occ_conflicts,
                "version": expected_version,
                "state": verdict.state,
                "skipped": True,
            }

        dk = definite_key(verdict.state, verdict.start_time)
        if verdict.state in DEFINITE_STATES:
            ldk = dk
        else:
            ldk = prev_last_def if prev_last_def is not None else "OPEN@"

        if before_write_hook is not None:
            before_write_hook(attempt, expected_version)

        try:
            tbl.update_item(
                Key={"PK": f"HH#{household_id}", "SK": f"VERDICT#{member.member_id}"},
                UpdateExpression=(
                    "SET #st=:st, start_time=:stt, definite_key=:dk, last_definite_key=:ldk, "
                    "ledger_digest=:ld, receipt_json=:rj, pending_claim_ids=:pc, target_date=:td, "
                    "computed_at=:ca, suppress_alert=:sa, household_id=:hh, member_id=:mid, #v=:next"
                ),
                ConditionExpression="attribute_not_exists(PK) OR #v = :expected",
                ExpressionAttributeNames={"#st": "state", "#v": "version"},
                ExpressionAttributeValues={
                    ":st": verdict.state,
                    ":stt": str(verdict.start_time) if verdict.start_time is not None else "",
                    ":dk": dk,
                    ":ldk": ldk,
                    ":ld": verdict.receipt.ledger_digest,
                    ":rj": verdict.receipt.model_dump_json(),
                    ":pc": list(verdict.pending_claim_ids),
                    ":td": td.isoformat(),
                    ":ca": datetime.now(IST).isoformat(),
                    ":sa": bool(suppress_alerts),
                    ":hh": household_id,
                    ":mid": member.member_id,
                    ":expected": expected_version,
                    ":next": expected_version + 1,
                },
            )
            return {
                "attempts": attempt,
                "occ_conflicts": occ_conflicts,
                "version": expected_version + 1,
                "state": verdict.state,
                "skipped": False,
            }
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                occ_conflicts += 1
                pytime.sleep(random.uniform(0.02, 0.08))
                continue
            raise

    raise RuntimeError(
        f"OCC retry limit ({max_attempts}) exceeded for {household_id}/{member.member_id}"
    )


def recompute_household(
    household_id: str,
    suppress_alerts: bool = False,
    *,
    target_date: date | None = None,
    table: Any = None,
) -> dict[str, dict[str, Any]]:
    tbl = table or get_table()
    out: dict[str, dict[str, Any]] = {}
    for member_id, member in MEMBERS.items():
        out[member_id] = recompute_member(
            household_id,
            member,
            suppress_alerts=suppress_alerts,
            target_date=target_date,
            table=tbl,
        )
    return out
