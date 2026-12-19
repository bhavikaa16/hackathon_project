from __future__ import annotations

from aadesh.cedar_adapter import authorize, evaluate_raw, validate_loaded_policies
from aadesh.households import M_AARAV, cohort_entity


def test_policies_validate_against_schema():
    passed, errors = validate_loaded_policies()
    assert passed is True, f"Cedar schema validation failed: {errors}"
    assert errors == []


def test_all_four_policy_ids_exercised():
    seen: set[str] = set()

    r_caqm = authorize("caqm", "Hybridize", "aarav", 0)
    assert r_caqm.decision == "Allow"
    seen.update(r_caqm.determining_policy_ids)

    r_dm = authorize("dm-gbn", "Close", "aarav", 0)
    assert r_dm.decision == "Allow"
    seen.update(r_dm.determining_policy_ids)

    r_school = authorize("school-dps-demo", "Relax", "aarav", 0)
    assert r_school.decision == "Allow"
    seen.update(r_school.determining_policy_ids)

    r_ratchet = authorize("school-dps-demo", "Relax", "aarav", 2)
    assert r_ratchet.decision == "Deny"
    seen.update(r_ratchet.determining_policy_ids)

    assert seen == {
        "caqm_binds_ncr",
        "dm_binds_own_district",
        "school_binds_own_cohort",
        "no_relax_below_binding",
    }


def test_unknown_issuer_default_deny():
    res = authorize(None, "Close", "aarav", 0)
    assert res.decision == "Deny"
    assert res.determining_policy_ids == []
    assert res.errors == []


def test_dm_other_district_denied_by_default():
    entities = [
        {
            "uid": {"type": "Issuer", "id": "dm-meerut"},
            "attrs": {
                "kind": "DM",
                "tier": 2,
                "district": "Meerut",
                "school_id": "",
            },
            "parents": [],
        },
        cohort_entity(M_AARAV),
    ]
    request = {
        "principal": 'Issuer::"dm-meerut"',
        "action": 'Action::"Close"',
        "resource": 'Cohort::"aarav"',
        "context": {"binding_tier": 0},
    }
    res = evaluate_raw(request, entities, "Close", 0)
    assert res.decision == "Deny"
    assert res.determining_policy_ids == []
    assert res.errors == []


def test_malformed_request_fails_closed():
    res = evaluate_raw(
        {"principal": "NOT_A_VALID_ENTITY", "action": 'Action::"Close"', "resource": 'Cohort::"aarav"', "context": {}},
        [],
        "Close",
        0,
    )
    assert res.decision == "Deny"
    assert len(res.errors) >= 1
