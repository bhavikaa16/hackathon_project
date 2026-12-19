from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from aadesh.models import ClaimRecord, Directive, Effect, IST, Scope

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EXPECTED_DIR = REPO_ROOT / "backend" / "fixtures" / "expected"
FIXTURES_DATA_DIR = REPO_ROOT / "backend" / "aadesh" / "fixtures_data"

T = date(2026, 12, 21)

_TEXT_FIXTURES = {"f2_caqm_grap4", "f3_school_whatsapp", "f4b_rwa_forward"}


def _source_sha_and_type(name: str) -> tuple[str, str]:
    base_name = "f5_smudged_notice" if name == "f5_confirmed" else name
    if base_name in _TEXT_FIXTURES:
        txt_path = FIXTURES_DATA_DIR / f"{base_name}.txt"
        if txt_path.is_file():
            raw = txt_path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
            return hashlib.sha256(raw.encode("utf-8")).hexdigest(), "text"
        return hashlib.sha256(base_name.encode("utf-8")).hexdigest(), "text"
    png_path = FIXTURES_DATA_DIR / f"{base_name}.png"
    if png_path.is_file():
        return hashlib.sha256(png_path.read_bytes()).hexdigest(), "image"
    return hashlib.sha256(base_name.encode("utf-8")).hexdigest(), "image"


def load_expected(name: str) -> ClaimRecord:
    """Load a semantic expected claim JSON and hydrate ids/source metadata."""
    data = json.loads((EXPECTED_DIR / f"{name}.json").read_text(encoding="utf-8"))
    source_sha, source_type = _source_sha_and_type(name)

    if name == "f5_confirmed":
        parent_sha, _ = _source_sha_and_type("f5_smudged_notice")
        claim_id = hashlib.sha256(
            f"{source_sha}|{parent_sha}|effective_from=2026-12-22".encode("utf-8")
        ).hexdigest()
        data["parent_claim_id"] = parent_sha
        data["confirmed_by_user"] = True
    else:
        claim_id = source_sha

    data.setdefault("claim_id", claim_id)
    data.setdefault("source_sha256", source_sha)
    data.setdefault("source_type", source_type)
    data.setdefault("ingested_at", None)
    data.setdefault("synthetic", True)
    return ClaimRecord.model_validate(data)


def load_claim(name: str) -> ClaimRecord:
    return load_expected(name)


def make_claim(**overrides: Any) -> ClaimRecord:
    """Build a valid ClaimRecord for unit and property tests."""
    claim_id = overrides.pop("claim_id", None)
    if claim_id is None:
        seed = json.dumps(
            {k: str(v) for k, v in sorted(overrides.items())},
            sort_keys=True,
            ensure_ascii=False,
        )
        claim_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()

    defaults: dict[str, Any] = {
        "claim_id": claim_id,
        "source_sha256": claim_id,
        "source_type": "text",
        "source_channel": "official_site",
        "issuer_raw": "Office of the District Magistrate, Gautam Buddh Nagar",
        "issuer_id": "dm-gbn",
        "issuer_kind": "DM",
        "issued_at": datetime(2026, 12, 20, 18, 0, tzinfo=IST),
        "effective_from": T,
        "effective_to": T,
        "until_further_orders": False,
        "directives": [
            Directive(
                scope=Scope(classes=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]),
                effect=Effect.CLOSED,
                start_time=None,
            )
        ],
        "needs_confirmation": [],
        "confirmed_by_user": False,
        "parent_claim_id": None,
        "language": "en",
        "synthetic": True,
        "ingested_at": None,
    }
    defaults.update(overrides)
    return ClaimRecord.model_validate(defaults)


def make_directive(
    classes: list[int],
    effect: Effect,
    *,
    start_time: time | None = None,
    districts: list[str] | None = None,
    boards: list[str] | None = None,
    school_id: str | None = None,
) -> Directive:
    return Directive(
        scope=Scope(
            classes=classes,
            districts=districts,
            boards=boards,  # type: ignore[arg-type]
            school_id=school_id,
        ),
        effect=effect,
        start_time=start_time,
    )
