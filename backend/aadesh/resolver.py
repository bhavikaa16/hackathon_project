from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

from aadesh.cedar_adapter import authorize_cohort
from aadesh.households import Member
from aadesh.models import (
    ClaimDecision,
    ClaimRecord,
    CohortVerdict,
    DecisionReceipt,
    Directive,
    EFFECT_RANK,
    Effect,
    IST,
    NATIVE_ACTION,
    TIER,
)

_MIN_DT = datetime.min.replace(tzinfo=IST)
_MIN_TIME = time.min


@dataclass(frozen=True)
class _Candidate:
    claim: ClaimRecord
    directive: Directive
    effect: Effect
    start_time: time | None


def _sort_key(claim: ClaimRecord) -> tuple[datetime, str]:
    return (claim.issued_at or _MIN_DT, claim.claim_id)


def _match_directive(claim: ClaimRecord, member: Member) -> Directive | None:
    best: Directive | None = None
    best_key: tuple[bool, bool, int, bool, int, time] | None = None
    for d in claim.directives:
        s = d.scope
        if member.grade not in s.classes:
            continue
        if s.boards is not None and member.board not in s.boards:
            continue
        if s.districts is not None and member.district not in s.districts:
            continue
        if s.school_id is not None and s.school_id != member.school_id:
            continue
        key = (
            s.school_id is not None,
            s.boards is not None,
            13 - len(s.classes),
            s.districts is not None,
            EFFECT_RANK[d.effect],
            d.start_time or _MIN_TIME,
        )
        if best_key is None or key > best_key:
            best_key = key
            best = d
    return best


def _date_applies(claim: ClaimRecord, target_date: date) -> bool:
    if claim.effective_from is None:
        return False
    if claim.until_further_orders:
        return target_date >= claim.effective_from
    end = claim.effective_to if claim.effective_to is not None else claim.effective_from
    return claim.effective_from <= target_date <= end


def _strictness_key(effect: Effect, start_time: time | None) -> tuple[int, time]:
    return (EFFECT_RANK[effect], start_time or _MIN_TIME)


def _decision(
    claim: ClaimRecord,
    status: str,
    reason_code: str,
    reason_text: str,
    *,
    effect: Effect | None = None,
    start_time: time | None = None,
    cedar=None,
) -> ClaimDecision:
    return ClaimDecision(
        claim_id=claim.claim_id,
        status=status,  # type: ignore[arg-type]
        reason_code=reason_code,  # type: ignore[arg-type]
        reason_text=reason_text,
        issuer_id=claim.issuer_id,
        issuer_kind=claim.issuer_kind,
        tier=TIER[claim.issuer_kind],
        effect=effect,
        start_time=start_time,
        cedar=cedar,
    )


def _format_effect(effect: Effect, start_time: time | None) -> str:
    if effect == Effect.OPEN_LATE and start_time is not None:
        return f"OPEN_LATE {start_time.strftime('%H:%M')}"
    return effect.value


def resolve(
    claims: Sequence[ClaimRecord],
    member: Member,
    *,
    target_date: date,
    as_of: datetime | None,
    household_id: str = "demo",
) -> CohortVerdict:
    """Pure deterministic resolver implementing CLAUDE.md Section 7."""
    # Step 0: Canonicalise (dedupe by claim_id keeping first, mark superseded parents, sort).
    unique_by_id: dict[str, ClaimRecord] = {}
    for c in claims:
        if c.claim_id not in unique_by_id:
            unique_by_id[c.claim_id] = c

    canonical = sorted(unique_by_id.values(), key=_sort_key)
    superseded_parents = {
        c.parent_claim_id for c in canonical if c.parent_claim_id is not None
    }

    decisions_by_id: dict[str, ClaimDecision] = {}
    active_candidates: list[_Candidate] = []
    pending_authorized: list[_Candidate] = []

    for claim in canonical:
        if claim.claim_id in superseded_parents:
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "OVERRIDDEN",
                "SUPERSEDED_BY_CONFIRMATION",
                "Superseded by a user-confirmed copy of this order.",
            )
            continue

        # Step 1: Time gate (inclusive).
        if as_of is not None and claim.issued_at is not None and claim.issued_at > as_of:
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "NOT_APPLICABLE",
                "NOT_YET_ISSUED",
                f"Issued at {claim.issued_at.strftime('%H:%M')}, after the selected clock time.",
            )
            continue

        # Step 2: Quarantine undated claims BEFORE authorization.
        if claim.issued_at is None and not claim.confirmed_by_user:
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "QUARANTINED",
                "UNDATED",
                "Missing issue date; quarantined until dated and confirmed.",
            )
            continue

        # Step 3: Scope match (keep most specific directive).
        matched = _match_directive(claim, member)
        if matched is None:
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "NOT_APPLICABLE",
                "OUT_OF_SCOPE",
                f"Does not apply to Class {member.grade} ({member.board}, {member.district}).",
            )
            continue

        is_pending = bool(claim.needs_confirmation) and not claim.confirmed_by_user

        # Step 4: Date applicability (pending claims with missing effective_from skip to step 5).
        if claim.effective_from is None and is_pending:
            pass
        elif not _date_applies(claim, target_date):
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "NOT_APPLICABLE",
                "DATE_NOT_APPLICABLE",
                f"Does not cover {target_date.isoformat()}.",
                effect=matched.effect,
                start_time=matched.start_time,
            )
            continue

        cand = _Candidate(
            claim=claim,
            directive=matched,
            effect=matched.effect,
            start_time=matched.start_time,
        )

        # Step 6: Jurisdiction (Cedar pass 1, binding_tier=0).
        native_action = NATIVE_ACTION[matched.effect]
        cedar_pass1 = authorize_cohort(
            claim.issuer_id,
            native_action,
            member.member_id,
            member.district,
            member.board,
            member.grade,
            member.school_id,
            0,
        )
        if cedar_pass1.decision == "Deny":
            policy_label = (
                ", ".join(cedar_pass1.determining_policy_ids)
                if cedar_pass1.determining_policy_ids
                else "default_deny"
            )
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "NOT_AUTHORIZED",
                "CEDAR_DENY",
                f"Issuer is not authorized to bind this cohort ({policy_label}).",
                effect=matched.effect,
                start_time=matched.start_time,
                cedar=cedar_pass1,
            )
            continue

        # Step 5 (kept aside after passing jurisdiction per Section 7 step 6).
        if is_pending:
            fields = ", ".join(claim.needs_confirmation)
            pending_authorized.append(cand)
            decisions_by_id[claim.claim_id] = _decision(
                claim,
                "PENDING",
                "NEEDS_CONFIRMATION",
                f"Awaiting confirmation for illegible/missing field(s): {fields}.",
                effect=matched.effect,
                start_time=matched.start_time,
                cedar=cedar_pass1,
            )
            continue

        active_candidates.append(cand)

    # Step 7: Supersession per issuer.
    by_issuer: dict[str | None, list[_Candidate]] = {}
    for cand in active_candidates:
        by_issuer.setdefault(cand.claim.issuer_id, []).append(cand)

    effective_set: list[_Candidate] = []
    for issuer_group in by_issuer.values():
        issuer_group_sorted = sorted(
            issuer_group,
            key=lambda c: (
                c.claim.issued_at or _MIN_DT,
                EFFECT_RANK[c.effect],
                c.start_time or _MIN_TIME,
                c.claim.claim_id,
            ),
        )
        winner = issuer_group_sorted[-1]
        effective_set.append(winner)
        for earlier in issuer_group_sorted[:-1]:
            decisions_by_id[earlier.claim.claim_id] = _decision(
                earlier.claim,
                "OVERRIDDEN",
                "SUPERSEDED_BY_LATER_ORDER",
                f"Superseded by a later order from the same issuer ({winner.claim.claim_id[:12]}).",
                effect=earlier.effect,
                start_time=earlier.start_time,
            )

    # Step 8: Ratchet (Cedar pass 2 — tighten-only).
    survivors: list[_Candidate] = []
    for cand in effective_set:
        c_tier = TIER[cand.claim.issuer_kind]
        c_rank = EFFECT_RANK[cand.effect]
        higher = [
            other
            for other in effective_set
            if TIER[other.claim.issuer_kind] > c_tier
            and EFFECT_RANK[other.effect] > c_rank
        ]
        if higher:
            binding_tier = max(TIER[other.claim.issuer_kind] for other in higher)
            cedar_pass2 = authorize_cohort(
                cand.claim.issuer_id,
                "Relax",
                member.member_id,
                member.district,
                member.board,
                member.grade,
                member.school_id,
                binding_tier,
            )
            if cedar_pass2.decision == "Deny":
                policy_label = (
                    ", ".join(cedar_pass2.determining_policy_ids)
                    if cedar_pass2.determining_policy_ids
                    else "default_deny"
                )
                decisions_by_id[cand.claim.claim_id] = _decision(
                    cand.claim,
                    "NOT_AUTHORIZED",
                    "CEDAR_DENY",
                    f"Lower authority (tier {c_tier}) cannot relax a stricter tier-{binding_tier} order ({policy_label}).",
                    effect=cand.effect,
                    start_time=cand.start_time,
                    cedar=cedar_pass2,
                )
                continue
        survivors.append(cand)

    # Step 9: Verdict (strictest effective wins).
    if not survivors:
        base_effect = Effect.OPEN
        base_start_time: time | None = None
        base_key = _strictness_key(base_effect, base_start_time)
        determining_claim_ids: list[str] = []
        summary = f"{member.display_name}: OPEN — No binding order applies for {target_date.isoformat()}."
    else:
        base_key = max(_strictness_key(s.effect, s.start_time) for s in survivors)
        winners = [s for s in survivors if _strictness_key(s.effect, s.start_time) == base_key]
        win_reason = "STRICTEST_EFFECTIVE" if len(winners) == 1 else "TIES_STRICTEST"
        for w in winners:
            label = _format_effect(w.effect, w.start_time)
            text = (
                f"Strictest effective order ({label})."
                if win_reason == "STRICTEST_EFFECTIVE"
                else f"Ties as strictest effective order ({label})."
            )
            decisions_by_id[w.claim.claim_id] = _decision(
                w.claim,
                "WINS",
                win_reason,
                text,
                effect=w.effect,
                start_time=w.start_time,
            )
        for s in survivors:
            if _strictness_key(s.effect, s.start_time) != base_key:
                decisions_by_id[s.claim.claim_id] = _decision(
                    s.claim,
                    "OVERRIDDEN",
                    "LESS_STRICT_THAN_WINNER",
                    f"Less strict ({_format_effect(s.effect, s.start_time)}) than the winning order.",
                    effect=s.effect,
                    start_time=s.start_time,
                )
        base_effect = winners[0].effect
        base_start_time = winners[0].start_time
        determining_claim_ids = sorted(w.claim.claim_id for w in winners)
        summary = (
            f"{member.display_name}: {_format_effect(base_effect, base_start_time)} "
            f"based on {len(determining_claim_ids)} effective order(s) for {target_date.isoformat()}."
        )

    # Step 10: UNCONFIRMED if any authorized pending claim could strictly tighten the verdict.
    pending_claim_ids: list[str] = []
    for p in pending_authorized:
        if _strictness_key(p.effect, p.start_time) > base_key:
            pending_claim_ids.append(p.claim.claim_id)
    pending_claim_ids.sort()

    if pending_claim_ids:
        final_state = "UNCONFIRMED"
        final_start_time: time | None = None
        summary = (
            f"{member.display_name}: UNCONFIRMED — {len(pending_claim_ids)} pending notice(s) "
            f"could tighten {_format_effect(base_effect, base_start_time)} once confirmed."
        )
    else:
        final_state = base_effect.value
        final_start_time = base_start_time

    # Step 11: Receipt.
    sorted_decisions = [decisions_by_id[c.claim_id] for c in canonical]
    ledger_digest = hashlib.sha256(
        "\n".join(sorted(unique_by_id.keys())).encode("utf-8")
    ).hexdigest()

    receipt = DecisionReceipt(
        member_id=member.member_id,
        target_date=target_date,
        as_of=as_of,
        decisions=sorted_decisions,
        summary=summary,
        ledger_digest=ledger_digest,
    )

    return CohortVerdict(
        household_id=household_id,
        member_id=member.member_id,
        target_date=target_date,
        as_of=as_of,
        state=final_state,  # type: ignore[arg-type]
        start_time=final_start_time,
        determining_claim_ids=determining_claim_ids,
        pending_claim_ids=pending_claim_ids,
        version=0,
        last_definite_key=None,
        receipt=receipt,
    )
