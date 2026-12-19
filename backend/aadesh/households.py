from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from aadesh.models import IST

HOUSEHOLD_ID = "demo"
TARGET_DATE = date(2026, 12, 21)

SCRUBBER_START = datetime(2026, 12, 20, 21, 30, tzinfo=IST)
SCRUBBER_END = datetime(2026, 12, 20, 21, 46, tzinfo=IST)

GRAP_SCHOOL_DISTRICTS: tuple[str, ...] = (
    "Delhi",
    "Gurugram",
    "Faridabad",
    "Ghaziabad",
    "Gautam Buddh Nagar",
)


@dataclass(frozen=True)
class Member:
    member_id: str
    display_name: str
    grade: int
    board: str
    school_id: str
    district: str


M_AARAV = Member(
    member_id="aarav",
    display_name="Aarav",
    grade=4,
    board="STATE",
    school_id="dps-demo",
    district="Gautam Buddh Nagar",
)

M_DIYA = Member(
    member_id="diya",
    display_name="Diya",
    grade=10,
    board="CBSE",
    school_id="dps-demo",
    district="Gautam Buddh Nagar",
)

MEMBERS: dict[str, Member] = {
    M_AARAV.member_id: M_AARAV,
    M_DIYA.member_id: M_DIYA,
}


def get_member(member_id: str) -> Member:
    if member_id not in MEMBERS:
        raise KeyError(f"Unknown member_id: {member_id}")
    return MEMBERS[member_id]


def cohort_entity(member: Member) -> dict:
    return {
        "uid": {"type": "Cohort", "id": member.member_id},
        "attrs": {
            "district": member.district,
            "board": member.board,
            "grade": member.grade,
            "school_id": member.school_id,
            "ncr": member.district in GRAP_SCHOOL_DISTRICTS,
        },
        "parents": [],
    }
