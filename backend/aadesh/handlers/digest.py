from __future__ import annotations

import json
from typing import Any

import boto3

from aadesh.config import get_alert_topic_arn, get_aws_region, get_target_date
from aadesh.digest import format_digest
from aadesh.households import HOUSEHOLD_ID, MEMBERS
from aadesh.ledger import list_verdict_items, verdict_from_item
from aadesh.models import CohortVerdict
from aadesh.resolver import resolve

DIGEST_SUBJECT = "Aadesh 5:30 AM digest (simulated)"


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    hh = str((event or {}).get("household_id") or HOUSEHOLD_ID)
    topic_arn = get_alert_topic_arn()
    if not topic_arn:
        raise RuntimeError("ALERT_TOPIC_ARN environment variable is not set")

    items = list_verdict_items(hh, consistent=True)
    td = get_target_date()
    verdicts: dict[str, CohortVerdict] = {}
    for member_id, member in MEMBERS.items():
        if member_id in items:
            verdicts[member_id] = verdict_from_item(items[member_id])
        else:
            verdicts[member_id] = resolve([], member, target_date=td, as_of=None, household_id=hh)

    body = format_digest(hh, verdicts)
    sns = boto3.client("sns", region_name=get_aws_region())
    resp = sns.publish(TopicArn=topic_arn, Subject=DIGEST_SUBJECT, Message=body)
    msg_id = resp.get("MessageId", "")

    print(
        json.dumps(
            {
                "event": "DIGEST_SENT",
                "household_id": hh,
                "sns_message_id": msg_id,
                "states": {mid: v.state for mid, v in verdicts.items()},
            }
        )
    )
    return {"ok": True, "household_id": hh, "sns_message_id": msg_id}
