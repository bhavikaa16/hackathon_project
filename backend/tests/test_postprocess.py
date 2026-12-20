from __future__ import annotations

from datetime import date, datetime, time

from aadesh.extraction.postprocess import RawDirective, RawExtraction, raw_to_claim
from aadesh.models import Effect, IST, Scope


def test_issuer_resolved_from_registry_never_llm():
    # Even if raw text is an unknown RWA forward, issuer_id is None and kind is UNKNOWN.
    raw_unk = RawExtraction(
        issuer_raw="RWA Admin, Sector 62",
        issued_at=datetime(2026, 12, 20, 20, 55, tzinfo=IST),
        effective_from=date(2026, 12, 21),
        directives=[RawDirective(scope=Scope(classes=[0, 1, 2, 3, 4]), effect=Effect.CLOSED)],
        field_status={"issued_at": "ok", "effective_from": "ok", "effective_to": "missing", "directives": "ok"},
        field_confidence={"issued_at": 0.99, "effective_from": 0.99, "directives": 0.99},
    )
    claim_unk = raw_to_claim(raw_unk, source_sha256="sha-unk", source_type="text")
    assert claim_unk.claim_id == "sha-unk"
    assert claim_unk.issuer_id is None
    assert claim_unk.issuer_kind == "UNKNOWN"
    assert claim_unk.effective_to == date(2026, 12, 21)

    # Hindi DM alias resolves to dm-gbn / DM.
    raw_dm = RawExtraction(
        issuer_raw="कार्यालय जिलाधिकारी, गौतम बुद्ध नगर",
        issued_at=datetime(2026, 12, 20, 18, 10, tzinfo=IST),
        directives=[RawDirective(classes=[9, 10, 11, 12], effect=Effect.OPEN_LATE, start_time=time(10, 0))],
        field_status={"issued_at": "ok", "effective_from": "missing", "effective_to": "missing", "directives": "ok"},
        field_confidence={"issued_at": 0.95, "effective_from": 0.95, "directives": 0.95},
    )
    claim_dm = raw_to_claim(raw_dm, source_sha256="sha-dm", source_type="image")
    assert claim_dm.issuer_id == "dm-gbn"
    assert claim_dm.issuer_kind == "DM"
    assert claim_dm.effective_from == date(2026, 12, 20)
    assert claim_dm.effective_to == date(2026, 12, 20)
    assert claim_dm.needs_confirmation == []


def test_illegible_and_low_confidence_flagged_and_nulled():
    raw = RawExtraction(
        issuer_raw="डेमो पब्लिक स्कूल",
        issued_at=datetime(2026, 12, 20, 21, 20, tzinfo=IST),
        effective_from=date(2026, 12, 21),  # model tried to guess despite blot
        until_further_orders=True,
        directives=[RawDirective(classes=[9, 10, 11, 12], effect=Effect.CLOSED)],
        field_status={"issued_at": "ok", "effective_from": "illegible", "effective_to": "missing", "directives": "ok"},
        field_confidence={"issued_at": 0.98, "effective_from": 0.30, "directives": 0.95},
    )
    claim = raw_to_claim(raw, source_sha256="sha-f5", source_type="image")
    assert claim.issuer_id == "school-dps-demo"
    assert claim.issuer_kind == "SCHOOL"
    assert claim.effective_from is None
    assert claim.effective_to is None
    assert claim.until_further_orders is True
    assert claim.needs_confirmation == ["effective_from"]


def test_low_confidence_triggers_needs_confirmation_even_if_status_ok():
    raw = RawExtraction(
        issuer_raw="Demo Public School",
        issued_at=datetime(2026, 12, 20, 20, 0, tzinfo=IST),
        effective_from=date(2026, 12, 21),
        directives=[RawDirective(classes=[4], effect=Effect.CLOSED)],
        field_status={"issued_at": "ok", "effective_from": "ok", "effective_to": "ok", "directives": "ok"},
        field_confidence={"issued_at": 0.9, "effective_from": 0.72, "effective_to": 0.9, "directives": 0.95},
    )
    claim = raw_to_claim(raw, source_sha256="sha-low", source_type="text")
    assert claim.effective_from is None
    assert "effective_from" in claim.needs_confirmation


def test_undated_issued_at_stays_none():
    raw = RawExtraction(
        issuer_raw="जिला प्रशासन",
        issued_at=None,
        effective_from=None,
        directives=[RawDirective(classes=list(range(13)), effect=Effect.CLOSED)],
        field_status={"issued_at": "missing", "effective_from": "missing", "effective_to": "missing", "directives": "ok"},
        field_confidence={"issued_at": 0.9, "directives": 0.9},
    )
    claim = raw_to_claim(raw, source_sha256="sha-f4", source_type="image")
    assert claim.issued_at is None
    assert claim.effective_from is None
    assert claim.effective_to is None
    assert claim.issuer_id is None
    assert claim.issuer_kind == "UNKNOWN"
    assert "issued_at" in claim.needs_confirmation


def test_until_further_orders_excludes_effective_to():
    raw = RawExtraction(
        issuer_raw="Commission for Air Quality Management",
        issued_at=datetime(2026, 12, 20, 17, 30, tzinfo=IST),
        effective_from=date(2026, 12, 20),
        effective_to=date(2026, 12, 25),  # should be dropped when until_further_orders=True
        until_further_orders=True,
        directives=[RawDirective(classes=[0, 1, 2, 3, 4, 5], effect=Effect.HYBRID)],
        field_status={"issued_at": "ok", "effective_from": "ok", "effective_to": "ok", "directives": "ok"},
        field_confidence={"issued_at": 0.99, "effective_from": 0.99, "directives": 0.99},
    )
    claim = raw_to_claim(raw, source_sha256="sha-caqm", source_type="text")
    assert claim.issuer_id == "caqm"
    assert claim.issuer_kind == "CAQM"
    assert claim.until_further_orders is True
    assert claim.effective_to is None
    assert claim.needs_confirmation == []
