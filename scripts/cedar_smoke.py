from __future__ import annotations

import re
import sys
from pathlib import Path

from cedarpy import Decision, PolicySet, Schema, is_authorized, validate_policies

REPO_ROOT = Path(__file__).resolve().parent.parent
CEDAR_DIR = REPO_ROOT / "backend" / "aadesh" / "cedar"
SCHEMA_PATH = CEDAR_DIR / "aadesh.cedarschema"
POLICY_PATH = CEDAR_DIR / "aadesh.cedar"

ID_RE = re.compile(r'@id\("([^"]+)"\)\s*(?:permit|forbid)\b')


def _build_positional_id_map(policy_text: str) -> dict[str, str]:
    ids = ID_RE.findall(policy_text)
    return {f"policy{i}": pid for i, pid in enumerate(ids)}


def _entities(issuer_id: str, kind: str, tier: int, district: str, school_id: str,
              member_id: str, m_district: str, board: str, grade: int,
              m_school_id: str, ncr: bool) -> list[dict]:
    return [
        {
            "uid": {"type": "Issuer", "id": issuer_id},
            "attrs": {
                "kind": kind,
                "tier": tier,
                "district": district,
                "school_id": school_id,
            },
            "parents": [],
        },
        {
            "uid": {"type": "Cohort", "id": member_id},
            "attrs": {
                "district": m_district,
                "board": board,
                "grade": grade,
                "school_id": m_school_id,
                "ncr": ncr,
            },
            "parents": [],
        },
    ]


def _extract_ids(res, positional_map: dict[str, str]) -> tuple[list[str], bool]:
    reasons = list(getattr(res.diagnostics, "reasons", []) or [])
    id_map = getattr(res.diagnostics, "id_annotations_by_reason", None)
    direct_available = isinstance(id_map, dict) and len(id_map) > 0
    if direct_available and all(r in id_map for r in reasons):
        return [id_map[r] for r in reasons], True
    if direct_available:
        return [id_map.get(r, positional_map.get(r, r)) for r in reasons], False
    return [positional_map.get(r, r) for r in reasons], False


def main() -> int:
    schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
    policy_text = POLICY_PATH.read_text(encoding="utf-8")

    schema = Schema.from_str(schema_text)
    validation = validate_policies(policy_text, schema)
    print(f"schema_validation_passed: {validation.validation_passed}")
    if not validation.validation_passed:
        print(f"schema_validation_errors: {validation.validation_errors}")
        return 1

    policies = PolicySet.from_str(policy_text)
    positional_map = _build_positional_id_map(policy_text)
    print(f"positional_id_map: {positional_map}")

    cases = [
        (
            "dm_close_aarav",
            {"principal": 'Issuer::"dm-gbn"', "action": 'Action::"Close"',
             "resource": 'Cohort::"aarav"', "context": {"binding_tier": 0}},
            _entities("dm-gbn", "DM", 2, "Gautam Buddh Nagar", "",
                      "aarav", "Gautam Buddh Nagar", "STATE", 4, "dps-demo", True),
            Decision.Allow,
            ["dm_binds_own_district"],
        ),
        (
            "caqm_hybridize_aarav",
            {"principal": 'Issuer::"caqm"', "action": 'Action::"Hybridize"',
             "resource": 'Cohort::"aarav"', "context": {"binding_tier": 0}},
            _entities("caqm", "CAQM", 4, "", "",
                      "aarav", "Gautam Buddh Nagar", "STATE", 4, "dps-demo", True),
            Decision.Allow,
            ["caqm_binds_ncr"],
        ),
        (
            "school_relax_diya_no_binding",
            {"principal": 'Issuer::"school-dps-demo"', "action": 'Action::"Relax"',
             "resource": 'Cohort::"diya"', "context": {"binding_tier": 0}},
            _entities("school-dps-demo", "SCHOOL", 1, "Gautam Buddh Nagar", "dps-demo",
                      "diya", "Gautam Buddh Nagar", "CBSE", 10, "dps-demo", True),
            Decision.Allow,
            ["school_binds_own_cohort"],
        ),
        (
            "school_relax_aarav_blocked_by_ratchet",
            {"principal": 'Issuer::"school-dps-demo"', "action": 'Action::"Relax"',
             "resource": 'Cohort::"aarav"', "context": {"binding_tier": 4}},
            _entities("school-dps-demo", "SCHOOL", 1, "Gautam Buddh Nagar", "dps-demo",
                      "aarav", "Gautam Buddh Nagar", "STATE", 4, "dps-demo", True),
            Decision.Deny,
            ["no_relax_below_binding"],
        ),
        (
            "unknown_default_deny",
            {"principal": 'Issuer::"unknown"', "action": 'Action::"Close"',
             "resource": 'Cohort::"aarav"', "context": {"binding_tier": 0}},
            _entities("unknown", "UNKNOWN", 0, "", "",
                      "aarav", "Gautam Buddh Nagar", "STATE", 4, "dps-demo", True),
            Decision.Deny,
            [],
        ),
    ]

    direct_modes: list[bool] = []
    has_attr = False
    for name, request, entities, expected_decision, expected_ids in cases:
        res = is_authorized(request, policies, entities)
        errors = list(getattr(res.diagnostics, "errors", []) or [])
        reasons = list(getattr(res.diagnostics, "reasons", []) or [])
        if hasattr(res.diagnostics, "id_annotations_by_reason"):
            has_attr = True
        raw_id_map = getattr(res.diagnostics, "id_annotations_by_reason", None)
        ids, used_direct = _extract_ids(res, positional_map)
        if reasons:
            direct_modes.append(used_direct)

        print(
            f"case={name} decision={res.decision} reasons={reasons} "
            f"id_annotations_by_reason={raw_id_map!r} resolved_ids={ids} errors={errors}"
        )

        if errors:
            print(f"FAIL: unexpected errors in {name}: {errors}")
            return 1
        if res.decision != expected_decision:
            print(f"FAIL: {name} expected {expected_decision}, got {res.decision}")
            return 1
        if ids != expected_ids:
            print(f"FAIL: {name} expected ids {expected_ids}, got {ids}")
            return 1

    if has_attr and direct_modes and all(direct_modes):
        print("ID_ANNOTATION_MODE: DIRECT (diagnostics.id_annotations_by_reason works)")
    else:
        print("ID_ANNOTATION_MODE: REGEX_FALLBACK (positional policyN mapping required)")

    print("CEDAR_SMOKE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
