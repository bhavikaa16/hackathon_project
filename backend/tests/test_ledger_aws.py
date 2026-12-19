from __future__ import annotations

import os
import threading
import uuid
from datetime import datetime

import boto3
import pytest
from boto3.dynamodb.conditions import Key

from aadesh.alerts import send_flip_alert
from aadesh.households import M_AARAV
from aadesh.ledger import ReplayRejected, append_claim, get_cache, put_cache
from aadesh.models import IST
from aadesh.recompute import recompute_member
from helpers import T, load_expected, make_claim


class _FakeSNS:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self._lock = threading.Lock()

    def publish(self, **kwargs) -> dict:
        with self._lock:
            self.calls.append(kwargs)
            return {"MessageId": f"fake-msg-{len(self.calls)}"}


@pytest.fixture
def live_table():
    table_name = os.environ.get("TABLE_NAME")
    if not table_name:
        pytest.skip("TABLE_NAME not set; export stack outputs via scripts/env_from_stack.ps1")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    ddb = boto3.resource("dynamodb", region_name=region)
    return ddb.Table(table_name)


def _cleanup_pk(table, pk: str) -> None:
    kwargs = {"KeyConditionExpression": Key("PK").eq(pk)}
    while True:
        resp = table.query(**kwargs)
        items = resp.get("Items", [])
        if items:
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


@pytest.mark.aws
def test_append_only_replay_rejected(live_table):
    hh = f"test-replay-{uuid.uuid4().hex[:8]}"
    pk = f"HH#{hh}"
    claim = load_expected("f1_dm_circular")
    try:
        append_claim(hh, claim, table=live_table)
        with pytest.raises(ReplayRejected) as exc_info:
            append_claim(hh, claim, table=live_table)
        assert exc_info.value.aws_error_code == "ConditionalCheckFailedException"
        assert exc_info.value.claim_id == claim.claim_id
    finally:
        _cleanup_pk(live_table, pk)


@pytest.mark.aws
def test_occ_conflict_detected_and_retried(live_table):
    hh = f"test-occ-{uuid.uuid4().hex[:8]}"
    pk = f"HH#{hh}"
    c1 = load_expected("f1_dm_circular")
    c2 = make_claim(
        claim_id=f"occ-second-{uuid.uuid4().hex[:8]}",
        issued_at=datetime(2026, 12, 20, 21, 50, tzinfo=IST),
    )
    injected = {"done": False}

    def hook(attempt: int, expected_version: int) -> None:
        if attempt == 1 and not injected["done"]:
            injected["done"] = True
            # Simulate a competing writer advancing the verdict between read and write.
            append_claim(hh, c2, table=live_table)
            recompute_member(
                hh,
                M_AARAV,
                suppress_alerts=True,
                target_date=T,
                table=live_table,
            )

    try:
        append_claim(hh, c1, table=live_table)
        result = recompute_member(
            hh,
            M_AARAV,
            suppress_alerts=True,
            target_date=T,
            table=live_table,
            before_write_hook=hook,
        )
        assert result["occ_conflicts"] >= 1
        assert result["attempts"] >= 2
        assert result["state"] == "CLOSED"
    finally:
        _cleanup_pk(live_table, pk)


@pytest.mark.aws
def test_cache_first_writer_wins(live_table):
    sha = f"test-cache-{uuid.uuid4().hex}"
    pk = f"CACHE#{sha}"
    try:
        first = put_cache(sha, '{"first": true}', '{"steps": []}', "model-a", 120, table=live_table)
        second = put_cache(sha, '{"first": false}', '{"steps": []}', "model-b", 50, table=live_table)
        assert first is True
        assert second is False
        item = get_cache(sha, consistent=True, table=live_table)
        assert item is not None
        assert item["raw_extraction_json"] == '{"first": true}'
        assert item["model_id"] == "model-a"
    finally:
        _cleanup_pk(live_table, pk)


@pytest.mark.aws
def test_alert_idempotency_sent_and_pending_resume(live_table):
    hh = f"test-alert-{uuid.uuid4().hex[:8]}"
    pk = f"ALERT#{hh}"
    sns = _FakeSNS()
    try:
        r1 = send_flip_alert(
            hh,
            "diya",
            2,
            "OPEN_LATE@10:00:00",
            "CLOSED@",
            "Aadesh: Diya - OPEN_LATE 10:00 -> CLOSED for Mon 21 Dec",
            "Test alert body",
            table=live_table,
            sns_client=sns,
            topic_arn="arn:aws:sns:ap-south-1:000000000000:fake",
        )
        assert r1["outcome"] == "ALERT_SENT"
        assert len(sns.calls) == 1

        r2 = send_flip_alert(
            hh,
            "diya",
            2,
            "OPEN_LATE@10:00:00",
            "CLOSED@",
            "Aadesh: Diya - OPEN_LATE 10:00 -> CLOSED for Mon 21 Dec",
            "Test alert body",
            table=live_table,
            sns_client=sns,
            topic_arn="arn:aws:sns:ap-south-1:000000000000:fake",
        )
        assert r2["outcome"] == "ALERT_DUPLICATE_SUPPRESSED"
        assert len(sns.calls) == 1

        # Simulate a crashed attempt stuck in PENDING -> next delivery must resume & mark SENT.
        live_table.put_item(
            Item={
                "PK": pk,
                "SK": "aarav#v3",
                "household_id": hh,
                "member_id": "aarav",
                "version": 3,
                "from_key": "OPEN@",
                "to_key": "CLOSED@",
                "status": "PENDING",
                "created_at": datetime.now(IST).isoformat(),
            }
        )
        r3 = send_flip_alert(
            hh,
            "aarav",
            3,
            "OPEN@",
            "CLOSED@",
            "Aadesh: Aarav - OPEN -> CLOSED for Mon 21 Dec",
            "Resume body",
            table=live_table,
            sns_client=sns,
            topic_arn="arn:aws:sns:ap-south-1:000000000000:fake",
        )
        assert r3["outcome"] == "ALERT_SENT"
        assert len(sns.calls) == 2

        r4 = send_flip_alert(
            hh,
            "aarav",
            3,
            "OPEN@",
            "CLOSED@",
            "Aadesh: Aarav - OPEN -> CLOSED for Mon 21 Dec",
            "Resume body",
            table=live_table,
            sns_client=sns,
            topic_arn="arn:aws:sns:ap-south-1:000000000000:fake",
        )
        assert r4["outcome"] == "ALERT_DUPLICATE_SUPPRESSED"
        assert len(sns.calls) == 2
    finally:
        _cleanup_pk(live_table, pk)
