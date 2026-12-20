from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aadesh.issuers import resolve_issuer
from aadesh.models import ClaimRecord, ConfirmField, Directive, Effect, IST, Scope

FieldStatusValue = Literal["ok", "missing", "illegible"]
CONFIRM_FIELDS: tuple[ConfirmField, ...] = (
    "issued_at",
    "effective_from",
    "effective_to",
    "directives",
)
CONFIDENCE_THRESHOLD = 0.8


class RawDirective(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scope: Optional[Scope] = None
    classes: Optional[list[int]] = None
    boards: Optional[list[Literal["CBSE", "STATE", "ICSE"]]] = None
    districts: Optional[list[str]] = None
    school_id: Optional[str] = None
    effect: Effect
    start_time: Optional[time] = None
    note: Optional[str] = None

    def to_scope(self) -> Scope:
        if self.scope is not None:
            return self.scope
        return Scope(
            classes=self.classes or [],
            boards=self.boards,
            districts=self.districts,
            school_id=self.school_id,
        )


class RawExtraction(BaseModel):
    """Schema emitted by the extraction LLM (CLAUDE.md Section 11)."""

    model_config = ConfigDict(extra="ignore")
    issuer_raw: str = ""
    issued_at: Optional[datetime] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    until_further_orders: bool = False
    directives: list[RawDirective] = Field(default_factory=list)
    language: Literal["en", "hi", "mixed"] = "mixed"
    field_status: dict[str, FieldStatusValue] = Field(default_factory=dict)
    field_confidence: dict[str, float] = Field(default_factory=dict)

    @field_validator("issued_at", mode="after")
    @classmethod
    def _ensure_tz(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            return v.replace(tzinfo=IST)
        return v


def _field_flagged(raw: RawExtraction, field: ConfirmField) -> bool:
    status = raw.field_status.get(field, "ok")
    if status == "illegible":
        return True
    conf = raw.field_confidence.get(field)
    if conf is not None and conf < CONFIDENCE_THRESHOLD:
        return True
    return False


def _normalize_directives(raw_directives: list[RawDirective]) -> tuple[list[Directive], bool]:
    out: list[Directive] = []
    needs_confirm = False
    for rd in raw_directives:
        scope = rd.to_scope()
        if not scope.classes:
            needs_confirm = True
            continue
        if any(c < 0 or c > 12 for c in scope.classes):
            needs_confirm = True
            continue
        start_time = rd.start_time if rd.effect == Effect.OPEN_LATE else None
        if rd.effect == Effect.OPEN_LATE and start_time is None:
            needs_confirm = True
            continue
        out.append(
            Directive(
                scope=scope,
                effect=rd.effect,
                start_time=start_time,
                note=rd.note,
            )
        )
    return out, needs_confirm


def raw_to_claim(
    raw: RawExtraction,
    *,
    source_sha256: str,
    source_type: Literal["image", "text"],
    source_channel: Literal["official_site", "school_group", "forward", "unknown"] = "forward",
    s3_key: Optional[str] = None,
    synthetic: bool = True,
) -> ClaimRecord:
    """Deterministic post-processing: RawExtraction -> ClaimRecord (CLAUDE.md Section 11).

    Issuer identity and kind come ONLY from issuers.resolve_issuer(), never from LLM output.
    """
    issuer_id, issuer_kind = resolve_issuer(raw.issuer_raw)

    issued_at = raw.issued_at
    effective_from = raw.effective_from
    effective_to = raw.effective_to
    until_further_orders = bool(raw.until_further_orders)
    needs_confirmation: list[ConfirmField] = []

    def _add_confirm(f: ConfirmField) -> None:
        if f not in needs_confirmation:
            needs_confirmation.append(f)

    # Flag illegible or low-confidence (< 0.8) fields and clear their values.
    if _field_flagged(raw, "issued_at"):
        issued_at = None
        _add_confirm("issued_at")

    if _field_flagged(raw, "effective_from"):
        effective_from = None
        _add_confirm("effective_from")

    if _field_flagged(raw, "effective_to"):
        effective_to = None
        _add_confirm("effective_to")

    directives_flagged = _field_flagged(raw, "directives")
    if directives_flagged:
        directives: list[Directive] = []
        _add_confirm("directives")
    else:
        directives, dir_needs_confirm = _normalize_directives(raw.directives)
        if dir_needs_confirm:
            _add_confirm("directives")

    # Missing issued_at stays None (resolver quarantines undated claims before auth).
    if issued_at is None:
        _add_confirm("issued_at")

    # Missing effective_from (when legible and not flagged) defaults to issued_at.date().
    if (
        effective_from is None
        and "effective_from" not in needs_confirmation
        and issued_at is not None
    ):
        effective_from = issued_at.date()

    # Handle until_further_orders vs effective_to defaults cleanly.
    if until_further_orders:
        effective_to = None
    elif (
        effective_to is None
        and "effective_to" not in needs_confirmation
        and effective_from is not None
    ):
        effective_to = effective_from

    # Guard against inverted date ranges.
    if effective_from is not None and effective_to is not None and effective_to < effective_from:
        effective_to = None
        _add_confirm("effective_to")

    conf_vals = [float(v) for v in raw.field_confidence.values() if isinstance(v, (int, float))]
    extraction_confidence = max(0.0, min(1.0, min(conf_vals))) if conf_vals else 1.0

    return ClaimRecord(
        claim_id=source_sha256,
        source_sha256=source_sha256,
        source_type=source_type,
        source_channel=source_channel,
        s3_key=s3_key,
        issuer_raw=raw.issuer_raw.strip() or "UNKNOWN",
        issuer_id=issuer_id,
        issuer_kind=issuer_kind,
        issued_at=issued_at,
        effective_from=effective_from,
        effective_to=effective_to,
        until_further_orders=until_further_orders,
        directives=directives,
        needs_confirmation=needs_confirmation,
        confirmed_by_user=False,
        parent_claim_id=None,
        language=raw.language,
        extraction_confidence=extraction_confidence,
        synthetic=synthetic,
        ingested_at=None,
    )
