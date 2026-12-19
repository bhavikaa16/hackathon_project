from __future__ import annotations

from datetime import datetime
from typing import Any

import boto3
from botocore.exceptions import ClientError

from aadesh.config import get_alert_topic_arn, get_aws_region
from aadesh.ledger import get_table
from aadesh.models import IST

_SNS_CACHE: dict[str, Any] = {}


def get_sns_client(region: str | None = None) -> Any:
    reg = region or get_aws_region()
    if reg not in _SNS_CACHE:
        _SNS_CACHE[reg] = boto3.client("sns", region_name=reg)
    return _SNS_CACHE[reg]


def send_flip_alert(
    household_id: str,
    member_id: str,
    version: int,
    from_key: str,
    to_key: str,
    subject: str,
    body: str,
    *,
    table: Any = None,
    sns_client: Any = None,
    topic_arn: str | None = None,
) -> dict[str, Any]:
    """Idempotent flip alert using DynamoDB conditional write (Section 8d).

    Returns {"outcome": "ALERT_SENT" | "ALERT_DUPLICATE_SUPPRESSED", "sns_message_id": str | None}.
    """
    tbl = table or get_table()
    arn = topic_arn if topic_arn is not None else get_alert_topic_arn()
    if not arn:
        raise RuntimeError("ALERT_TOPIC_ARN environment variable is not set")
    sns = sns_client or get_sns_client()

    pk = f"ALERT#{household_id}"
    sk = f"{member_id}#v{version}"
    now_iso = datetime.now(IST).isoformat()
    claimed = False

    try:
        tbl.put_item(
            Item={
                "PK": pk,
                "SK": sk,
                "household_id": household_id,
                "member_id": member_id,
                "version": int(version),
                "from_key": from_key,
                "to_key": to_key,
                "status": "PENDING",
                "created_at": now_iso,
            },
            ConditionExpression="attribute_not_exists(PK)",
        )
        claimed = True
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code != "ConditionalCheckFailedException":
            raise
        existing = tbl.get_item(Key={"PK": pk, "SK": sk}, ConsistentRead=True).get("Item") or {}
        if existing.get("status") == "SENT":
            return {
                "outcome": "ALERT_DUPLICATE_SUPPRESSED",
                "sns_message_id": existing.get("sns_message_id"),
            }
        # Existing status is PENDING -> resume publish & mark SENT.
        claimed = True

    if claimed:
        resp = sns.publish(TopicArn=arn, Subject=subject[:100], Message=body)
        msg_id = resp.get("MessageId", "")
        sent_iso = datetime.now(IST).isoformat()
        tbl.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET #s=:sent, sns_message_id=:m, sent_at=:t",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":sent": "SENT",
                ":m": msg_id,
                ":t": sent_iso,
            },
        )
        return {
            "outcome": "ALERT_SENT",
            "sns_message_id": msg_id,
        }

    return {"outcome": "ALERT_DUPLICATE_SUPPRESSED", "sns_message_id": None}
