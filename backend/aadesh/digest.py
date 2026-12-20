from __future__ import annotations

from collections.abc import Mapping

from aadesh.households import MEMBERS
from aadesh.models import CohortVerdict


def _ascii_safe(text: str) -> str:
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2192", "->")
        .encode("ascii", errors="replace")
        .decode("ascii")
    )


def format_digest(
    household_id: str,
    verdicts: Mapping[str, CohortVerdict],
) -> str:
    """Build a crisp, ASCII-safe morning digest body from stored verdicts."""
    lines: list[str] = [
        f"Aadesh 5:30 AM Morning Digest (simulated) - Household: {household_id}",
        "Target date: Mon 21 Dec 2026",
        "",
    ]

    disclaimer = (
        "Verdict follows from the inputs provided; authenticity of inputs is not verified. "
        "Demo orders are SYNTHETIC."
    )

    for member_id in ("aarav", "diya"):
        member = MEMBERS.get(member_id)
        name = member.display_name if member else member_id.title()
        grade = f"Class {member.grade}" if member else ""
        verdict = verdicts.get(member_id)
        if verdict is None:
            lines.append(f"{name} ({grade}): OPEN - No stored verdict yet.")
            lines.append("")
            continue

        state_label = verdict.state
        if verdict.state == "OPEN_LATE" and verdict.start_time is not None:
            state_label = f"OPEN_LATE {verdict.start_time.strftime('%H:%M')}"

        summary = _ascii_safe(verdict.receipt.summary)
        disclaimer = _ascii_safe(verdict.receipt.disclaimer)
        lines.append(f"{name} ({grade}): {state_label}")
        lines.append(f"  Summary: {summary}")
        lines.append(f"  Digest:  {verdict.receipt.ledger_digest[:12]}")
        lines.append("")

    lines.append(f"Disclaimer: {disclaimer}")
    return _ascii_safe("\n".join(lines))
