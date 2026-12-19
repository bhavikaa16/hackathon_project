from __future__ import annotations

from dataclasses import dataclass

from aadesh.models import IssuerKind, TIER


@dataclass(frozen=True)
class IssuerInfo:
    issuer_id: str
    kind: IssuerKind
    tier: int
    district: str
    school_id: str
    alias_groups: tuple[tuple[str, ...], ...] = ()


UNKNOWN_ISSUER = IssuerInfo(
    issuer_id="unknown",
    kind="UNKNOWN",
    tier=TIER["UNKNOWN"],
    district="",
    school_id="",
    alias_groups=(),
)

REGISTRY: dict[str, IssuerInfo] = {
    "caqm": IssuerInfo(
        issuer_id="caqm",
        kind="CAQM",
        tier=TIER["CAQM"],
        district="",
        school_id="",
        alias_groups=(
            ("commission for air quality management",),
            ("caqm",),
            ("वायु गुणवत्ता प्रबंधन आयोग",),
        ),
    ),
    "dm-gbn": IssuerInfo(
        issuer_id="dm-gbn",
        kind="DM",
        tier=TIER["DM"],
        district="Gautam Buddh Nagar",
        school_id="",
        alias_groups=(
            ("district magistrate", "gautam buddh nagar"),
            ("जिलाधिकारी", "गौतम बुद्ध नगर"),
            ("dm gautam buddh nagar",),
        ),
    ),
    "school-dps-demo": IssuerInfo(
        issuer_id="school-dps-demo",
        kind="SCHOOL",
        tier=TIER["SCHOOL"],
        district="Gautam Buddh Nagar",
        school_id="dps-demo",
        alias_groups=(
            ("demo public school",),
            ("डेमो पब्लिक स्कूल",),
        ),
    ),
}

_RESOLUTION_ORDER = ("caqm", "dm-gbn", "school-dps-demo")


def resolve_issuer(issuer_raw: str | None) -> tuple[str | None, IssuerKind]:
    """Deterministically map raw printed issuer text to (issuer_id, kind).

    Tier and kind are NEVER taken from LLM output.
    """
    if not issuer_raw:
        return None, "UNKNOWN"
    text = issuer_raw.casefold()
    for issuer_id in _RESOLUTION_ORDER:
        info = REGISTRY[issuer_id]
        for group in info.alias_groups:
            if all(token.casefold() in text for token in group):
                return info.issuer_id, info.kind
    return None, "UNKNOWN"


def get_issuer(issuer_id: str | None) -> IssuerInfo:
    if issuer_id is None:
        return UNKNOWN_ISSUER
    return REGISTRY.get(issuer_id, UNKNOWN_ISSUER)


def issuer_entity(issuer_id: str | None) -> dict:
    info = get_issuer(issuer_id)
    uid_id = info.issuer_id if info is not UNKNOWN_ISSUER else (issuer_id or "unknown")
    return {
        "uid": {"type": "Issuer", "id": uid_id},
        "attrs": {
            "kind": info.kind,
            "tier": info.tier,
            "district": info.district,
            "school_id": info.school_id,
        },
        "parents": [],
    }
