from __future__ import annotations

import random
from datetime import datetime, time

from hypothesis import HealthCheck, given, settings, strategies as st

from aadesh.households import M_AARAV, M_DIYA
from aadesh.models import ClaimRecord, EFFECT_RANK, Effect, IST, TIER
from aadesh.resolver import resolve
from helpers import T, load_claim, make_claim, make_directive

DEMO = [
    load_claim(n)
    for n in (
        "f1_dm_circular",
        "f2_caqm_grap4",
        "f3_school_whatsapp",
        "f4_stale_forward",
        "f4b_rwa_forward",
        "f5_smudged_notice",
        "f6_dm_extension",
    )
]


def fingerprint(v):
    return (
        v.state,
        v.start_time,
        tuple(sorted(v.determining_claim_ids)),
        tuple(sorted(v.pending_claim_ids)),
        tuple((d.claim_id, d.status, d.reason_code) for d in v.receipt.decisions),
    )


REFERENCE = {
    m.member_id: fingerprint(resolve(DEMO, m, target_date=T, as_of=None))
    for m in (M_AARAV, M_DIYA)
}

_ISSUERS = [
    ("caqm", "CAQM", "CAQM"),
    ("dm-gbn", "DM", "DM GBN"),
    ("school-dps-demo", "SCHOOL", "Demo Public School"),
    (None, "UNKNOWN", "RWA Admin"),
]

_EFFECTS = [Effect.OPEN, Effect.OPEN_LATE, Effect.HYBRID, Effect.CLOSED]
_LATE_TIMES = [time(9, 30), time(10, 0), time(10, 30)]


@st.composite
def random_claim(draw, idx: int) -> ClaimRecord:
    issuer_id, issuer_kind, issuer_raw = draw(st.sampled_from(_ISSUERS))
    undated = draw(st.booleans()) if issuer_kind == "UNKNOWN" else draw(st.sampled_from([False, False, False, True]))
    issued_at = None if undated else datetime(
        2026, 12, 20, draw(st.integers(17, 21)), draw(st.integers(0, 59)), tzinfo=IST
    )
    effect = draw(st.sampled_from(_EFFECTS))
    start_time = draw(st.sampled_from(_LATE_TIMES)) if effect == Effect.OPEN_LATE else None
    classes = draw(st.lists(st.integers(0, 12), min_size=1, max_size=6, unique=True))
    pending = draw(st.sampled_from([False, False, False, True]))
    needs_confirmation = ["effective_from"] if (pending and issued_at is not None) else []
    eff_from = None if needs_confirmation else T
    eff_to = None if needs_confirmation else T

    return make_claim(
        claim_id=f"rc-{idx}-{issuer_id or 'unk'}-{draw(st.integers(0, 999999))}",
        issuer_id=issuer_id,
        issuer_kind=issuer_kind,
        issuer_raw=issuer_raw,
        issued_at=issued_at,
        effective_from=eff_from,
        effective_to=eff_to,
        needs_confirmation=needs_confirmation,
        directives=[make_directive(sorted(classes), effect, start_time=start_time)],
    )


@st.composite
def random_ledger(draw) -> list[ClaimRecord]:
    n = draw(st.integers(2, 8))
    return [draw(random_claim(i)) for i in range(n)]


# P1: 1,000-shuffle invariance on the demo ledger
@settings(max_examples=1000, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.permutations(DEMO))
def test_shuffle_invariance_demo_ledger(perm):
    for m in (M_AARAV, M_DIYA):
        assert fingerprint(resolve(perm, m, target_date=T, as_of=None)) == REFERENCE[m.member_id]


# P2: 300 random ledgers, shuffle-invariant
@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ledger=random_ledger(), seed=st.integers(0, 2**32 - 1))
def test_shuffle_invariance_random_ledgers(ledger, seed):
    shuffled = list(ledger)
    random.Random(seed).shuffle(shuffled)
    for m in (M_AARAV, M_DIYA):
        assert fingerprint(resolve(ledger, m, target_date=T, as_of=None)) == fingerprint(
            resolve(shuffled, m, target_date=T, as_of=None)
        )


# P3: Duplicates never change a verdict
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ledger=random_ledger(), data=st.data())
def test_duplicates_do_not_change_verdict(ledger, data):
    extra = data.draw(st.lists(st.sampled_from(ledger), min_size=1, max_size=4))
    combined = list(ledger) + extra
    for m in (M_AARAV, M_DIYA):
        assert fingerprint(resolve(combined, m, target_date=T, as_of=None)) == fingerprint(
            resolve(ledger, m, target_date=T, as_of=None)
        )


# P4: Adding a claim from an UNKNOWN issuer never changes state/start_time
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ledger=random_ledger(), seed=st.integers(0, 100000), eff=st.sampled_from(_EFFECTS))
def test_unknown_issuer_claims_are_inert(ledger, seed, eff):
    st_time = time(10, 0) if eff == Effect.OPEN_LATE else None
    unk = make_claim(
        claim_id=f"unk-{seed}",
        issuer_id=None,
        issuer_kind="UNKNOWN",
        issuer_raw="Random Forward Group",
        directives=[make_directive(list(range(0, 13)), eff, start_time=st_time)],
    )
    for m in (M_AARAV, M_DIYA):
        base = resolve(ledger, m, target_date=T, as_of=None)
        with_unk = resolve(ledger + [unk], m, target_date=T, as_of=None)
        assert with_unk.state == base.state
        assert with_unk.start_time == base.start_time


# P5: Ratchet floor — verdict rank >= strictest effective claim from highest tier present
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ledger=random_ledger())
def test_ratchet_floor(ledger):
    for m in (M_AARAV, M_DIYA):
        v = resolve(ledger, m, target_date=T, as_of=None)
        effective = [
            d
            for d in v.receipt.decisions
            if d.status in ("WINS", "OVERRIDDEN")
            and d.reason_code in ("STRICTEST_EFFECTIVE", "TIES_STRICTEST", "LESS_STRICT_THAN_WINNER")
            and d.effect is not None
        ]
        if not effective:
            continue
        max_tier = max(TIER[d.issuer_kind] for d in effective)
        floor_rank = max(
            EFFECT_RANK[d.effect] for d in effective if TIER[d.issuer_kind] == max_tier
        )
        if v.state == "UNCONFIRMED":
            winners = [d for d in v.receipt.decisions if d.status == "WINS" and d.effect is not None]
            base_rank = max((EFFECT_RANK[d.effect] for d in winners), default=0)
            assert base_rank >= floor_rank
        else:
            assert EFFECT_RANK[Effect(v.state)] >= floor_rank
