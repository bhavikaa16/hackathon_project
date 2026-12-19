from __future__ import annotations

from datetime import date, datetime, time

from aadesh.households import M_AARAV, M_DIYA, Member
from aadesh.models import Effect, IST
from aadesh.resolver import resolve
from helpers import T, load_expected, make_claim, make_directive


def _by_id(verdict) -> dict:
    return {d.claim_id: d for d in verdict.receipt.decisions}


# 1
def test_dm_closes_nursery_to_8_and_delays_9_to_12():
    f1 = load_expected("f1_dm_circular")
    va = resolve([f1], M_AARAV, target_date=T, as_of=None)
    vd = resolve([f1], M_DIYA, target_date=T, as_of=None)

    assert va.state == "CLOSED"
    assert va.start_time is None
    assert _by_id(va)[f1.claim_id].status == "WINS"

    assert vd.state == "OPEN_LATE"
    assert vd.start_time == time(10, 0)
    assert _by_id(vd)[f1.claim_id].status == "WINS"


# 2
def test_grap_stage_iv_hybrid_scope():
    f2 = load_expected("f2_caqm_grap4")
    va = resolve([f2], M_AARAV, target_date=T, as_of=None)
    vd = resolve([f2], M_DIYA, target_date=T, as_of=None)
    m11 = Member("class11", "Class 11", 11, "CBSE", "dps-demo", "Gautam Buddh Nagar")
    v11 = resolve([f2], m11, target_date=T, as_of=None)

    assert va.state == "HYBRID"
    assert vd.state == "OPEN"
    assert _by_id(vd)[f2.claim_id].status == "NOT_APPLICABLE"
    assert _by_id(vd)[f2.claim_id].reason_code == "OUT_OF_SCOPE"
    assert v11.state == "HYBRID"


# 3
def test_strictest_wins_across_authorities():
    f1 = load_expected("f1_dm_circular")
    f2 = load_expected("f2_caqm_grap4")
    va = resolve([f1, f2], M_AARAV, target_date=T, as_of=None)
    dec = _by_id(va)

    assert va.state == "CLOSED"
    assert dec[f1.claim_id].status == "WINS"
    assert dec[f2.claim_id].status == "OVERRIDDEN"
    assert dec[f2.claim_id].reason_code == "LESS_STRICT_THAN_WINNER"


# 4
def test_school_cannot_relax_dm_closure():
    f1 = load_expected("f1_dm_circular")
    f2 = load_expected("f2_caqm_grap4")
    f3 = load_expected("f3_school_whatsapp")
    va = resolve([f1, f2, f3], M_AARAV, target_date=T, as_of=None)
    f3_dec = _by_id(va)[f3.claim_id]

    assert va.state == "CLOSED"
    assert f3_dec.status == "NOT_AUTHORIZED"
    assert f3_dec.reason_code == "CEDAR_DENY"
    assert f3_dec.cedar is not None
    assert f3_dec.cedar.determining_policy_ids == ["no_relax_below_binding"]
    assert f3_dec.cedar.context["binding_tier"] == 4


# 5
def test_equal_strictness_school_claim_is_not_a_relax():
    f1 = load_expected("f1_dm_circular")
    f3 = load_expected("f3_school_whatsapp")
    vd = resolve([f1, f3], M_DIYA, target_date=T, as_of=None)
    dec = _by_id(vd)

    assert vd.state == "OPEN_LATE"
    assert vd.start_time == time(10, 0)
    assert dec[f1.claim_id].status == "WINS"
    assert dec[f1.claim_id].reason_code == "TIES_STRICTEST"
    assert dec[f3.claim_id].status == "WINS"
    assert dec[f3.claim_id].reason_code == "TIES_STRICTEST"


# 6
def test_school_may_tighten():
    dm = make_claim(
        claim_id="dm-delay",
        issuer_id="dm-gbn",
        issuer_kind="DM",
        issued_at=datetime(2026, 12, 20, 18, 0, tzinfo=IST),
        directives=[make_directive([9, 10, 11, 12], Effect.OPEN_LATE, start_time=time(10, 0))],
    )
    school = make_claim(
        claim_id="school-close",
        issuer_id="school-dps-demo",
        issuer_kind="SCHOOL",
        issuer_raw="Demo Public School",
        issued_at=datetime(2026, 12, 20, 19, 0, tzinfo=IST),
        directives=[make_directive([9, 10, 11, 12], Effect.CLOSED)],
    )
    vd = resolve([dm, school], M_DIYA, target_date=T, as_of=None)
    assert vd.state == "CLOSED"
    assert vd.determining_claim_ids == ["school-close"]
    assert _by_id(vd)["school-close"].status == "WINS"


# 7
def test_dm_cannot_relax_caqm():
    caqm = make_claim(
        claim_id="caqm-hybrid",
        issuer_id="caqm",
        issuer_kind="CAQM",
        issuer_raw="CAQM",
        issued_at=datetime(2026, 12, 20, 17, 30, tzinfo=IST),
        directives=[make_directive([4], Effect.HYBRID)],
    )
    dm_open = make_claim(
        claim_id="dm-open",
        issuer_id="dm-gbn",
        issuer_kind="DM",
        issued_at=datetime(2026, 12, 20, 20, 0, tzinfo=IST),
        directives=[make_directive([4], Effect.OPEN)],
    )
    va = resolve([caqm, dm_open], M_AARAV, target_date=T, as_of=None)
    dm_dec = _by_id(va)["dm-open"]

    assert va.state == "HYBRID"
    assert dm_dec.status == "NOT_AUTHORIZED"
    assert dm_dec.cedar is not None
    assert dm_dec.cedar.determining_policy_ids == ["no_relax_below_binding"]


# 8
def test_unknown_issuer_default_deny():
    f4b = load_expected("f4b_rwa_forward")
    va = resolve([f4b], M_AARAV, target_date=T, as_of=None)
    dec = _by_id(va)[f4b.claim_id]

    assert va.state == "OPEN"
    assert dec.status == "NOT_AUTHORIZED"
    assert dec.reason_code == "CEDAR_DENY"
    assert dec.cedar is not None
    assert dec.cedar.determining_policy_ids == []


# 9
def test_dm_of_other_district_denied():
    other_dm = make_claim(
        claim_id="dm-other-claim",
        issuer_id="dm-other",
        issuer_kind="DM",
        issuer_raw="District Magistrate, Meerut",
        directives=[make_directive([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], Effect.CLOSED)],
    )
    va = resolve([other_dm], M_AARAV, target_date=T, as_of=None)
    dec = _by_id(va)["dm-other-claim"]

    assert va.state == "OPEN"
    assert dec.status == "NOT_AUTHORIZED"
    assert dec.cedar is not None
    assert "dm_binds_own_district" not in dec.cedar.determining_policy_ids


# 10
def test_undated_forward_quarantined_before_authorization():
    f4 = load_expected("f4_stale_forward")
    va = resolve([f4], M_AARAV, target_date=T, as_of=None)
    dec = _by_id(va)[f4.claim_id]

    assert va.state == "OPEN"
    assert dec.status == "QUARANTINED"
    assert dec.reason_code == "UNDATED"


# 11
def test_later_order_same_issuer_supersedes():
    f1 = load_expected("f1_dm_circular")
    f6 = load_expected("f6_dm_extension")
    vd = resolve([f1, f6], M_DIYA, target_date=T, as_of=None)
    dec = _by_id(vd)

    assert vd.state == "CLOSED"
    assert dec[f1.claim_id].status == "OVERRIDDEN"
    assert dec[f1.claim_id].reason_code == "SUPERSEDED_BY_LATER_ORDER"
    assert dec[f6.claim_id].status == "WINS"


# 12
def test_as_of_boundary_is_inclusive():
    f1 = load_expected("f1_dm_circular")
    f3 = load_expected("f3_school_whatsapp")
    f6 = load_expected("f6_dm_extension")

    v_before = resolve(
        [f1, f3, f6],
        M_DIYA,
        target_date=T,
        as_of=datetime(2026, 12, 20, 21, 44, tzinfo=IST),
    )
    assert v_before.state == "OPEN_LATE"
    assert v_before.start_time == time(10, 0)
    assert _by_id(v_before)[f6.claim_id].status == "NOT_APPLICABLE"
    assert _by_id(v_before)[f6.claim_id].reason_code == "NOT_YET_ISSUED"

    v_at = resolve(
        [f1, f3, f6],
        M_DIYA,
        target_date=T,
        as_of=datetime(2026, 12, 20, 21, 45, tzinfo=IST),
    )
    assert v_at.state == "CLOSED"


# 13
def test_claim_for_another_date_is_ignored():
    tomorrow_only = make_claim(
        claim_id="dm-22dec",
        effective_from=date(2026, 12, 22),
        effective_to=date(2026, 12, 22),
    )
    va = resolve([tomorrow_only], M_AARAV, target_date=T, as_of=None)
    dec = _by_id(va)["dm-22dec"]

    assert va.state == "OPEN"
    assert dec.status == "NOT_APPLICABLE"
    assert dec.reason_code == "DATE_NOT_APPLICABLE"


# 14
def test_pending_claim_makes_unconfirmed_then_confirmation_resolves():
    f1 = load_expected("f1_dm_circular")
    f3 = load_expected("f3_school_whatsapp")
    f5 = load_expected("f5_smudged_notice")
    f5c = load_expected("f5_confirmed")

    v_pending = resolve([f1, f3, f5], M_DIYA, target_date=T, as_of=None)
    assert v_pending.state == "UNCONFIRMED"
    assert v_pending.pending_claim_ids == [f5.claim_id]

    v_confirmed = resolve([f1, f3, f5, f5c], M_DIYA, target_date=T, as_of=None)
    assert v_confirmed.state == "OPEN_LATE"
    assert v_confirmed.start_time == time(10, 0)
    assert v_confirmed.pending_claim_ids == []
    dec = _by_id(v_confirmed)
    assert dec[f5.claim_id].status == "OVERRIDDEN"
    assert dec[f5.claim_id].reason_code == "SUPERSEDED_BY_CONFIRMATION"
    assert dec[f5c.claim_id].status == "NOT_APPLICABLE"
    assert dec[f5c.claim_id].reason_code == "DATE_NOT_APPLICABLE"


# 15
def test_pending_claim_that_cannot_change_verdict_is_ignored():
    f1 = load_expected("f1_dm_circular")
    f5 = load_expected("f5_smudged_notice")
    f6 = load_expected("f6_dm_extension")

    vd = resolve([f1, f6, f5], M_DIYA, target_date=T, as_of=None)
    assert vd.state == "CLOSED"
    assert vd.pending_claim_ids == []
    assert _by_id(vd)[f5.claim_id].status == "PENDING"
    assert _by_id(vd)[f5.claim_id].reason_code == "NEEDS_CONFIRMATION"


# Bonus 1
def test_narrower_scope_inside_one_claim_wins():
    m12 = Member("class12", "Class 12", 12, "CBSE", "dps-demo", "Gautam Buddh Nagar")
    claim = make_claim(
        claim_id="dm-practical-exception",
        directives=[
            make_directive([9, 10, 11, 12], Effect.OPEN_LATE, start_time=time(10, 0)),
            make_directive([12], Effect.OPEN),
        ],
    )
    v12 = resolve([claim], m12, target_date=T, as_of=None)
    assert v12.state == "OPEN"
    assert v12.start_time is None


# Bonus 2
def test_empty_ledger_defaults_open():
    va = resolve([], M_AARAV, target_date=T, as_of=None)
    assert va.state == "OPEN"
    assert va.determining_claim_ids == []
    assert va.pending_claim_ids == []
    assert va.receipt.decisions == []


# Bonus 3
def test_duplicate_claim_ids_are_idempotent():
    f1 = load_expected("f1_dm_circular")
    v_once = resolve([f1], M_AARAV, target_date=T, as_of=None)
    v_dup = resolve([f1, f1, f1], M_AARAV, target_date=T, as_of=None)

    assert v_dup.state == v_once.state
    assert v_dup.start_time == v_once.start_time
    assert v_dup.determining_claim_ids == v_once.determining_claim_ids
    assert v_dup.receipt.ledger_digest == v_once.receipt.ledger_digest
    assert len(v_dup.receipt.decisions) == 1
