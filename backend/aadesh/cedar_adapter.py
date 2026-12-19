from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from cedarpy import Decision, PolicySet, Schema, is_authorized, validate_policies

from aadesh.households import Member, cohort_entity, get_member
from aadesh.issuers import issuer_entity
from aadesh.models import CedarDecision

_CEDAR_DIR = Path(__file__).resolve().parent / "cedar"
_POLICY_TEXT = (_CEDAR_DIR / "aadesh.cedar").read_text(encoding="utf-8")
_SCHEMA_TEXT = (_CEDAR_DIR / "aadesh.cedarschema").read_text(encoding="utf-8")
_POLICIES = PolicySet.from_str(_POLICY_TEXT)

_ID_RE = re.compile(r'@id\("([^"]+)"\)\s*(?:permit|forbid)\b')
_POSITIONAL_ID_MAP: dict[str, str] = {
    f"policy{i}": pid for i, pid in enumerate(_ID_RE.findall(_POLICY_TEXT))
}


def _determining_ids(diagnostics: Any) -> list[str]:
    reasons = list(getattr(diagnostics, "reasons", []) or [])
    id_map = getattr(diagnostics, "id_annotations_by_reason", None)
    if isinstance(id_map, dict) and id_map:
        return [id_map.get(r, _POSITIONAL_ID_MAP.get(r, r)) for r in reasons]
    return [_POSITIONAL_ID_MAP.get(r, r) for r in reasons]


def validate_loaded_policies() -> tuple[bool, list[str]]:
    """Validate aadesh.cedar against aadesh.cedarschema (used by tests)."""
    schema = Schema.from_str(_SCHEMA_TEXT)
    result = validate_policies(_POLICY_TEXT, schema)
    errors = [str(e) for e in (getattr(result, "validation_errors", None) or [])]
    return bool(result.validation_passed), errors


def evaluate_raw(
    request: dict[str, Any],
    entities: list[dict[str, Any]],
    action: str,
    binding_tier: int,
) -> CedarDecision:
    """Evaluate an arbitrary Cedar request fail-closed (any error => Deny)."""
    context = {"binding_tier": binding_tier}
    try:
        res = is_authorized(request, _POLICIES, entities)
        errors = [str(e) for e in (getattr(res.diagnostics, "errors", []) or [])]
        if errors:
            return CedarDecision(
                action=action,
                decision="Deny",
                determining_policy_ids=[],
                context=context,
                errors=errors,
            )
        allowed = res.decision == Decision.Allow
        ids = _determining_ids(res.diagnostics)
        return CedarDecision(
            action=action,
            decision="Allow" if allowed else "Deny",
            determining_policy_ids=ids,
            context=context,
            errors=[],
        )
    except Exception as exc:
        return CedarDecision(
            action=action,
            decision="Deny",
            determining_policy_ids=[],
            context=context,
            errors=[f"{type(exc).__name__}: {exc}"],
        )


@lru_cache(maxsize=4096)
def authorize_cohort(
    issuer_id: str | None,
    action: str,
    member_id: str,
    district: str,
    board: str,
    grade: int,
    school_id: str,
    binding_tier: int,
) -> CedarDecision:
    """Cached, fail-closed authorization for an issuer acting on any cohort."""
    uid_id = issuer_id if issuer_id is not None else "unknown"
    member = Member(
        member_id=member_id,
        display_name=member_id,
        grade=grade,
        board=board,
        school_id=school_id,
        district=district,
    )
    request = {
        "principal": f'Issuer::"{uid_id}"',
        "action": f'Action::"{action}"',
        "resource": f'Cohort::"{member_id}"',
        "context": {"binding_tier": binding_tier},
    }
    entities = [issuer_entity(issuer_id), cohort_entity(member)]
    return evaluate_raw(request, entities, action, binding_tier)


@lru_cache(maxsize=4096)
def authorize(
    issuer_id: str | None,
    action: str,
    member_id: str,
    binding_tier: int,
) -> CedarDecision:
    """Public cached Cedar authorization entrypoint per CLAUDE.md Section 6."""
    try:
        member = get_member(member_id)
    except Exception as exc:
        return CedarDecision(
            action=action,
            decision="Deny",
            determining_policy_ids=[],
            context={"binding_tier": binding_tier},
            errors=[f"{type(exc).__name__}: {exc}"],
        )
    return authorize_cohort(
        issuer_id,
        action,
        member.member_id,
        member.district,
        member.board,
        member.grade,
        member.school_id,
        binding_tier,
    )
