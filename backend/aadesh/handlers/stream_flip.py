from __future__ import annotations

import json
from typing import Any

from boto3.dynamodb.types import TypeDeserializer

from aadesh.alerts import send_flip_alert
from aadesh.households import MEMBERS
from aadesh.models import DecisionReceipt

_DESER = TypeDeserializer()


def _unmarshal(image: dict[str, Any] | None) -> dict[str, Any]:
    if not image:
        return {}
    return {k: _DESER.deserialize(v) for k, v in image.items()}


def _format_key_label(key: str) -> str:
    if not key:
        return "UNKNOWN"
    state, _, start_time = key.partition("@")
    if state == "OPEN_LATE" and start_time:
        return f"OPEN_LATE {start_time[:5]}"
    return state


def _build_body(receipt_json: str) -> str:
    try:
        receipt = DecisionReceipt.model_validate_json(receipt_json)
        lines = [receipt.summary]
        winners = [d for d in receipt.decisions if d.status == "WINS"]
        for w in winners[:2]:
            lines.append(f"- {w.issuer_kind} ({w.issuer_id or 'unknown'}): {w.reason_text}")
        while len(lines) < 3:
            lines.append(f"- Ledger digest: {receipt.ledger_digest[:12]}")
        return "\n".join(lines[:3]) + f"\n\n{receipt.disclaimer}"
    except Exception:
        return (
            "A school order verdict changed.\n"
            "Check the Aadesh Order Court dashboard for full receipts.\n"
            "Verdict follows from the inputs provided; authenticity of inputs is not verified. "
            "Demo orders are SYNTHETIC."
        )


def _log(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    processed = 0
    for record in event.get("Records", []):
        event_name = record.get("eventName", "")
        if event_name not in ("INSERT", "MODIFY"):
            continue
        ddb = record.get("dynamodb", {})
        new_img = _unmarshal(ddb.get("NewImage"))
        old_img = _unmarshal(ddb.get("OldImage"))

        sk = str(new_img.get("SK", ""))
        if not sk.startswith("VERDICT#"):
            continue

        processed += 1
        hh = str(new_img.get("household_id", ""))
        member_id = str(new_img.get("member_id", sk.removeprefix("VERDICT#")))
        version = int(new_img.get("version", 0))
        new_state = str(new_img.get("state", ""))
        new_dk = str(new_img.get("definite_key", ""))
        old_ldk = str(old_img.get("last_definite_key", "")) if old_img else ""
        suppress = bool(new_img.get("suppress_alert", False))

        if not old_img:
            _log({
                "event": "BASELINE_SUPPRESSED",
                "reason": "INSERT_NO_OLD_IMAGE",
                "household_id": hh,
                "member_id": member_id,
                "version": version,
                "state": new_state,
            })
            continue

        if suppress:
            _log({
                "event": "BASELINE_SUPPRESSED",
                "reason": "SUPPRESS_ALERT_TRUE",
                "household_id": hh,
                "member_id": member_id,
                "version": version,
                "state": new_state,
            })
            continue

        if new_state == "UNCONFIRMED":
            _log({
                "event": "UNCONFIRMED_NO_ALERT",
                "household_id": hh,
                "member_id": member_id,
                "version": version,
                "pending_claim_ids": list(new_img.get("pending_claim_ids") or []),
            })
            continue

        if new_dk == old_ldk:
            _log({
                "event": "NO_FLIP_ALERT_SUPPRESSED",
                "household_id": hh,
                "member_id": member_id,
                "version": version,
                "definite_key": new_dk,
            })
            continue

        member = MEMBERS.get(member_id)
        display_name = member.display_name if member else member_id
        from_label = _format_key_label(old_ldk)
        to_label = _format_key_label(new_dk)
        # SNS Publish requires ASCII-only Subject under 100 characters.
        subject = f"Aadesh: {display_name} - {from_label} -> {to_label} for Mon 21 Dec"
        body = _build_body(str(new_img.get("receipt_json", "")))

        result = send_flip_alert(
            household_id=hh,
            member_id=member_id,
            version=version,
            from_key=old_ldk,
            to_key=new_dk,
            subject=subject,
            body=body,
        )
        _log({
            "event": result["outcome"],
            "household_id": hh,
            "member_id": member_id,
            "version": version,
            "from_key": old_ldk,
            "to_key": new_dk,
            "sns_message_id": result.get("sns_message_id"),
        })

    return {"processed": processed}
