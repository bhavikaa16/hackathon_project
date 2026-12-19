from __future__ import annotations
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

IST = timezone(timedelta(hours=5, minutes=30))

class Effect(str, Enum):
    OPEN = "OPEN"            # normal operation / "open as usual"
    OPEN_LATE = "OPEN_LATE"  # physical start delayed to start_time
    HYBRID = "HYBRID"        # physical + online
    CLOSED = "CLOSED"        # no physical classes

# Modelling choice (document in README): strictness = degree of loss of normal in-person routine.
EFFECT_RANK = {Effect.OPEN: 0, Effect.OPEN_LATE: 1, Effect.HYBRID: 2, Effect.CLOSED: 3}
NATIVE_ACTION = {Effect.CLOSED: "Close", Effect.HYBRID: "Hybridize",
                 Effect.OPEN_LATE: "Delay", Effect.OPEN: "Relax"}   # OPEN is always a "Relax" request

VerdictState = Literal["OPEN", "OPEN_LATE", "HYBRID", "CLOSED", "UNCONFIRMED"]
DEFINITE_STATES = ("OPEN", "OPEN_LATE", "HYBRID", "CLOSED")
IssuerKind = Literal["CAQM", "STATE", "DM", "SCHOOL", "UNKNOWN"]
TIER = {"CAQM": 4, "STATE": 3, "DM": 2, "SCHOOL": 1, "UNKNOWN": 0}
ClaimStatus = Literal["WINS", "OVERRIDDEN", "QUARANTINED", "NOT_AUTHORIZED", "PENDING", "NOT_APPLICABLE"]
ReasonCode = Literal[
    "STRICTEST_EFFECTIVE", "TIES_STRICTEST",                                  # WINS
    "SUPERSEDED_BY_LATER_ORDER", "LESS_STRICT_THAN_WINNER", "SUPERSEDED_BY_CONFIRMATION",  # OVERRIDDEN
    "CEDAR_DENY",                                                              # NOT_AUTHORIZED (policy ids in cedar.determining_policy_ids; [] = default deny)
    "UNDATED",                                                                 # QUARANTINED
    "NEEDS_CONFIRMATION",                                                      # PENDING
    "OUT_OF_SCOPE", "DATE_NOT_APPLICABLE", "NOT_YET_ISSUED",                   # NOT_APPLICABLE
]
ConfirmField = Literal["issued_at", "effective_from", "effective_to", "directives"]

class Scope(BaseModel):
    model_config = ConfigDict(frozen=True)
    districts: Optional[list[str]] = None      # None = anywhere in issuer's jurisdiction
    classes: list[int]                         # 0 = Nursery/LKG/UKG, 1..12
    boards: Optional[list[Literal["CBSE", "STATE", "ICSE"]]] = None   # None = all boards
    school_id: Optional[str] = None            # None = all schools (for SCHOOL issuers: implicitly their own)

class Directive(BaseModel):
    model_config = ConfigDict(frozen=True)
    scope: Scope
    effect: Effect
    start_time: Optional[time] = None          # required iff effect == OPEN_LATE
    note: Optional[str] = None

    @model_validator(mode="after")
    def _check(self) -> "Directive":
        if (self.effect == Effect.OPEN_LATE) != (self.start_time is not None):
            raise ValueError("start_time is required iff effect == OPEN_LATE")
        if any(c < 0 or c > 12 for c in self.scope.classes):
            raise ValueError("classes must be within 0..12")
        return self

class ClaimRecord(BaseModel):
    model_config = ConfigDict(frozen=True)
    claim_id: str                              # fresh: == source_sha256. confirmed copy: sha256(source_sha256|parent|canonical patched fields)
    source_sha256: str                         # sha256 of image bytes, or of normalized UTF-8 text (strip, \n newlines)
    source_type: Literal["image", "text"]
    source_channel: Literal["official_site", "school_group", "forward", "unknown"] = "forward"  # display only; never affects verdicts
    s3_key: Optional[str] = None
    issuer_raw: str                            # exactly as printed
    issuer_id: Optional[str] = None            # from registry; None => UNKNOWN
    issuer_kind: IssuerKind = "UNKNOWN"        # from registry, NEVER from the LLM
    issued_at: Optional[datetime] = None       # tz-aware IST; None => undated => QUARANTINED
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    until_further_orders: bool = False         # "agle aadesh tak": window is [effective_from, +inf)
    directives: list[Directive]
    needs_confirmation: list[ConfirmField] = Field(default_factory=list)
    confirmed_by_user: bool = False
    parent_claim_id: Optional[str] = None      # set on a user-confirmed copy; parent is dropped by the resolver
    language: Literal["en", "hi", "mixed"] = "mixed"
    extraction_confidence: float = 1.0
    synthetic: bool = True
    ingested_at: Optional[datetime] = None     # metadata ONLY. The resolver must never read it.

    @model_validator(mode="after")
    def _check(self) -> "ClaimRecord":
        if self.until_further_orders and self.effective_to is not None:
            raise ValueError("until_further_orders excludes effective_to")
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to < effective_from")
        if self.issued_at is not None and self.issued_at.tzinfo is None:
            raise ValueError("issued_at must be timezone-aware")
        return self

class TraceStep(BaseModel):
    step: int
    kind: Literal["cache_hit", "cache_miss", "model_call", "tool_call", "validation", "retry", "confirm", "error"]
    name: str                                  # e.g. "validate_claim_json", "reextract_field(effective_from)"
    started_at: datetime
    duration_ms: int
    summary: str                               # one human line for the UI
    payload: dict[str, Any] = Field(default_factory=dict)

class ExtractionTrace(BaseModel):
    source_sha256: str
    model_profile: str                         # primary | fallback | cache_only | local_ollama
    model_id: Optional[str] = None
    cache_hit: bool
    steps: list[TraceStep] = Field(default_factory=list)
    total_ms: int = 0
    validation_errors: list[str] = Field(default_factory=list)
    outcome: Literal["ok", "needs_confirmation", "failed"] = "ok"
    claim_id: Optional[str] = None

class CedarDecision(BaseModel):
    model_config = ConfigDict(frozen=True)
    action: str                                # Close | Hybridize | Delay | Relax
    decision: Literal["Allow", "Deny"]
    determining_policy_ids: list[str]          # @id annotations; [] on Deny => default deny
    context: dict[str, Any]                    # {"binding_tier": int}
    errors: list[str] = Field(default_factory=list)   # any error => Deny (fail closed)

class ClaimDecision(BaseModel):
    claim_id: str
    status: ClaimStatus
    reason_code: ReasonCode
    reason_text: str                           # one plain-English sentence for the "Why" drawer
    issuer_id: Optional[str]
    issuer_kind: IssuerKind
    tier: int
    effect: Optional[Effect] = None            # the directive that applied to this member (if any)
    start_time: Optional[time] = None
    cedar: Optional[CedarDecision] = None

class DecisionReceipt(BaseModel):
    member_id: str
    target_date: date
    as_of: Optional[datetime]
    ruleset_version: str = "aadesh-rules-v1"
    decisions: list[ClaimDecision]             # sorted by (issued_at or datetime.min, claim_id)
    summary: str
    ledger_digest: str                         # sha256("\n".join(sorted(claim_ids)))
    disclaimer: str = ("Verdict follows from the inputs provided; authenticity of inputs is not verified. "
                       "Demo orders are SYNTHETIC.")

class CohortVerdict(BaseModel):
    household_id: str
    member_id: str
    target_date: date
    as_of: Optional[datetime] = None
    state: VerdictState
    start_time: Optional[time] = None
    determining_claim_ids: list[str] = Field(default_factory=list)
    pending_claim_ids: list[str] = Field(default_factory=list)
    version: int = 0                           # DynamoDB OCC counter; 0 when computed purely
    last_definite_key: Optional[str] = None    # f"{state}@{start_time or ''}" of the last non-UNCONFIRMED state
    receipt: DecisionReceipt

class TimelineSnapshot(BaseModel):
    as_of: datetime
    claims_visible: int
    verdicts: dict[str, CohortVerdict]         # keyed by member_id
    flips_from_previous: list[str] = Field(default_factory=list)   # member_ids whose definite state changed

class AlertRecord(BaseModel):
    household_id: str
    member_id: str
    version: int
    from_key: str
    to_key: str
    status: Literal["PENDING", "SENT"]
    sns_message_id: Optional[str] = None
    created_at: datetime
    sent_at: Optional[datetime] = None
