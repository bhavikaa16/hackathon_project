# AADESH (आदेश) — CLAUDE.md

> Read this entire file before every task. It overrides your defaults. If a request conflicts with it, stop and ask the human. Never "improve" the locked design.
> Using Cursor / Windsurf / Copilot instead of Claude Code? Paste this file into `.cursor/rules/aadesh.mdc`, `.windsurfrules` or `.github/copilot-instructions.md` too.

## 0. What this is

**Aadesh** answers one question for one household: *"Which school order actually counts for tomorrow?"*
It ingests messy cold-wave / GRAP orders (images + pasted text, Hindi + English), turns each into a typed **claim**, and a **deterministic, unit-tested resolver + Cedar policies** produce one verdict per child with an auditable "Why" receipt. An alert fires **only when a verdict actually flips**.

Honest framing (use in UI, README, video): **"the verdict that follows from these inputs, with receipts."** We never claim a screenshot is authentic. Every demo order is **SYNTHETIC** and watermarked.

Hackathon: WeMakeDevs x AWS Winter Hacks. Deadline Sunday 20 Dec 2026 11:59 PM IST. Solo builder, live AWS account, Windows + PowerShell + Docker. Region **us-east-1** unless `.preflight.json` says otherwise.

## 1. Locked scope

IN: fixed 2-child household, extraction (Strands + Bedrock), hash cache, deterministic resolver, Cedar tighten-only ratchet, DynamoDB ledger + optimistic concurrency + Streams, SNS email on verdict flip, EventBridge Scheduler one-time digest, React/Vite "Order Court" with time-travel scrubber, property tests, race/replay harness, demo reset script.

### DO NOT BUILD (hard no, even if "easy")
- office WFH advisories, vehicle bans (BS-III/IV), commuter rules, any non-school domain
- login/auth/Cognito, user accounts, multi-household UI, profile editors (household is a constant)
- PDF parsing, Textract, Tesseract, RAG, vector DBs, embeddings
- Amplify, CloudFront, custom domains, Route53, WAF
- SMS (needs DLT in India), WhatsApp/Telegram bots, push notifications, websockets (poll instead)
- Step Functions (ONLY as optional Phase 6B, and only when the human says go)
- an LLM that decides, ranks, or "sanity-checks" a verdict. **The LLM only extracts.**
- mobile layouts, i18n of the UI, dark mode, animations beyond CSS transitions
- extra Cedar rules, extra verdict states, extra issuer tiers beyond section 6/7

## 2. Fixed scenario constants (single source: `backend/aadesh/households.py`)

| Constant | Value |
|---|---|
| `HOUSEHOLD_ID` | `demo` |
| `TARGET_DATE` | `2026-12-21` (Monday). Env override `SCENARIO_TARGET_DATE` |
| Timezone | IST (+05:30) for all datetimes |
| Member `aarav` | Class 4, board `STATE`, school `dps-demo`, district `Gautam Buddh Nagar` |
| Member `diya` | Class 10, board `CBSE`, school `dps-demo`, district `Gautam Buddh Nagar` |
| Scrubber range | 2026-12-20 21:30 → 21:46 IST, 1-minute steps |
| Class encoding | Nursery/LKG/UKG = `0`, Class 1..12 = `1..12` |

Issuer registry (static; **tier is NEVER taken from LLM output**):

| issuer_id | kind | tier | district | school_id | aliases (case-insensitive substring; match ALL tokens in a group) |
|---|---|---|---|---|---|
| `caqm` | CAQM | 4 | "" | "" | "commission for air quality management", "caqm", "वायु गुणवत्ता प्रबंधन आयोग" |
| `dm-gbn` | DM | 2 | Gautam Buddh Nagar | "" | ["district magistrate","gautam buddh nagar"], ["जिलाधिकारी","गौतम बुद्ध नगर"], "dm gautam buddh nagar" |
| `school-dps-demo` | SCHOOL | 1 | Gautam Buddh Nagar | dps-demo | "demo public school", "डेमो पब्लिक स्कूल" |
| *(anything else)* | UNKNOWN | 0 | "" | "" | e.g. "RWA Admin", "जिला प्रशासन" → `issuer_id=None` |

`GRAP_SCHOOL_DISTRICTS = ["Delhi","Gurugram","Faridabad","Ghaziabad","Gautam Buddh Nagar"]`. A cohort has `ncr=True` iff its district is in that list.

GRAP school measures modelled (verified against CAQM coverage 19 Dec 2026; re-check caqm.nic.in before submission):
- **Stage III**: classes **up to V** hybrid (Delhi + Gurugram, Faridabad, Ghaziabad, Gautam Buddh Nagar).
- **Stage IV** (on top of III): classes **VI–IX and XI** hybrid; **X and XII stay physical**.
Note: "classes ≤5 hybrid" is a *Stage III* measure that continues under Stage IV. Do not attribute it to Stage IV alone.

## 3. Repo tree (create exactly this)

```
aadesh/
├─ CLAUDE.md
├─ README.md
├─ template.yaml                      # ONE SAM template for everything
├─ samconfig.toml
├─ .gitignore                         # .venv, .aws-sam, node_modules, dist, __pycache__, .preflight.json, *.env, out.json
├─ backend/
│  ├─ requirements.txt                # Lambda runtime deps (pinned below)
│  ├─ requirements-dev.txt
│  ├─ requirements.lock               # created in Phase 0 via pip freeze, never hand-edited
│  ├─ pytest.ini
│  ├─ aadesh/
│  │  ├─ __init__.py
│  │  ├─ preflight.py                 # Phase 0 only; delete in Phase 6
│  │  ├─ config.py                    # env vars, model profiles
│  │  ├─ models.py                    # canonical Pydantic models (section 5)
│  │  ├─ issuers.py                   # registry + resolve_issuer()
│  │  ├─ households.py                # constants, Member, cohort entity builders
│  │  ├─ cedar/
│  │  │  ├─ aadesh.cedarschema
│  │  │  └─ aadesh.cedar
│  │  ├─ cedar_adapter.py             # ONLY file that imports cedarpy
│  │  ├─ resolver.py                  # PURE (section 7)
│  │  ├─ ledger.py                    # ONLY file (with cache/alerts) that touches DynamoDB
│  │  ├─ recompute.py                 # read version -> read ledger -> resolve -> OCC write
│  │  ├─ alerts.py                    # alert idempotency + SNS publish
│  │  ├─ digest.py                    # builds digest text from stored verdicts
│  │  ├─ extraction/
│  │  │  ├─ __init__.py
│  │  │  ├─ prompts.py
│  │  │  ├─ agent.py                  # Strands agent (lazy-imported only here)
│  │  │  ├─ postprocess.py            # raw extraction -> ClaimRecord (deterministic)
│  │  │  └─ cache.py
│  │  ├─ api.py                       # FastAPI app + Mangum `handler`
│  │  ├─ fixtures_data/               # bundled synthetic sources (png/txt) so Lambda can serve them
│  │  └─ handlers/
│  │     ├─ extract.py                # ExtractFunction handler (async job)
│  │     ├─ stream_flip.py            # DynamoDB Streams -> SNS
│  │     └─ digest.py                 # EventBridge Scheduler target
│  ├─ fixtures/
│  │  ├─ html/                        # f1..f6 source HTML (renderable)
│  │  ├─ text/                        # f2, f3, f4b pasted text
│  │  └─ expected/                    # f1..f6 + f4b expected semantic claims (JSON)
│  └─ tests/
│     ├─ conftest.py
│     ├─ helpers.py                   # load_expected(), make_claim()
│     ├─ test_resolver.py             # 15 unit tests + 3 bonus
│     ├─ test_cedar.py
│     ├─ test_property.py             # Hypothesis
│     ├─ test_purity.py               # AST purity lint
│     ├─ test_postprocess.py
│     └─ test_ledger_aws.py           # @pytest.mark.aws (real DynamoDB)
├─ scripts/
│  ├─ gate.py                         # `python scripts/gate.py N` -> PASS/FAIL per phase
│  ├─ cedar_smoke.py
│  ├─ bedrock_probe.py
│  ├─ probe_hindi.html
│  ├─ render_fixtures.ps1             # Edge headless -> PNGs
│  ├─ env_from_stack.ps1              # exports stack outputs as env vars
│  ├─ set_model_profile.ps1           # 1-var fallback switch (runbook)
│  ├─ seed_cache.py
│  ├─ race_replay.py
│  ├─ reset_demo.py
│  └─ converse_test.json
├─ frontend/                          # Vite + React + TS
│  └─ src/{main.tsx,App.tsx,api.ts,types.ts,components/*,styles.css}
└─ docs/architecture.md               # Mermaid + ASCII
```

## 4. Environment, dependencies, build (Windows / PowerShell)

Pinned (versions below were verified to exist on 19 Dec 2026):

`backend/requirements.txt`
```
fastapi>=0.115,<1.0
mangum>=0.19,<0.21
pydantic>=2.9,<3
boto3>=1.40,<2
python-dateutil>=2.9
cedarpy==4.12.2          # Cedar engine 4.12.0; community binding (not an official AWS package); manylinux wheels exist for py3.10-3.15
strands-agents==1.70.0   # released 2026-12-15
```
`backend/requirements-dev.txt`
```
-r requirements.txt
uvicorn[standard]>=0.30
pytest>=8.2
pytest-timeout>=2.3
hypothesis>=6.100,<7
requests>=2.32
```
Phase 0 freezes exact versions to `backend/requirements.lock`. After Phase 0, **never bump a dependency** without asking.

Setup (repo must live OUTSIDE OneDrive, e.g. `C:\dev\aadesh`):
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements-dev.txt          # Phase 0
pip freeze > backend\requirements.lock                # Phase 0 only
pip install -r backend\requirements.lock              # every later machine/session
$env:AWS_REGION = "us-east-1"; $env:AWS_DEFAULT_REGION = "us-east-1"
```
Run tests: `cd backend; pytest -q -m "not aws"`. Run API locally against REAL AWS: `. .\scripts\env_from_stack.ps1; cd backend; uvicorn aadesh.api:app --port 8000 --reload`.

### Building cedarpy for Lambda from Windows (the one native dependency)
cedarpy ships a Rust wheel. `pip` on Windows would vendor the **win_amd64** wheel into the Lambda zip and the function would crash on import. Rules:
1. Always build with **`sam build --use-container`** (Docker Desktop running). The container is Amazon Linux, so pip resolves `manylinux_2_17_x86_64`.
2. `Architectures: [x86_64]` and `Runtime: python3.12` for every function (matches the wheel + build image `public.ecr.aws/sam/build-python3.12`).
3. Pre-pull once: `docker pull public.ecr.aws/sam/build-python3.12`.
4. Escape hatch if the zip exceeds 250 MB unzipped or the import fails: Lambda **container image** (Dockerfile in the runbook, file 04). Switch only on the human's say-so.
5. Only `cedar_adapter.py` imports `cedarpy`. Only `extraction/agent.py` imports `strands` (lazily, inside functions) so the API cold start stays fast.

## 5. Canonical Pydantic models (`backend/aadesh/models.py`) — copy verbatim

```python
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
```

`households.py` also defines `Member(member_id, display_name, grade, board, school_id, district)` and `cohort_entity(member)` for Cedar.

## 6. Cedar (tighten-only ratchet) — `backend/aadesh/cedar/`

Cedar answers exactly two questions: **(1) may this issuer bind this cohort at all?** (jurisdiction) and **(2) is this issuer trying to *relax* something a higher authority has made stricter?** (ratchet). Python computes the context; Cedar decides. Time ordering and scope specificity stay in Python.

`aadesh.cedarschema` (Cedar human-readable syntax; used by `validate_policies` in tests, not at runtime):
```
entity Issuer = {
  kind: String,
  tier: Long,
  district: String,
  school_id: String,
};

entity Cohort = {
  district: String,
  board: String,
  grade: Long,
  school_id: String,
  ncr: Bool,
};

type OrderContext = {
  binding_tier: Long,
};

action Close, Hybridize, Delay, Relax appliesTo {
  principal: [Issuer],
  resource: [Cohort],
  context: OrderContext,
};
```

`aadesh.cedar`:
```cedar
// ---- Jurisdiction: who may bind whom (everything else is default-deny) ----
@id("caqm_binds_ncr")
permit (principal, action, resource)
when { principal.kind == "CAQM" && resource.ncr };

@id("dm_binds_own_district")
permit (principal, action, resource)
when { principal.kind == "DM" && principal.district == resource.district };

@id("school_binds_own_cohort")
permit (principal, action, resource)
when { principal.kind == "SCHOOL" && principal.school_id == resource.school_id };

// ---- Tighten-only ratchet: no lower authority may relax a higher one ----
@id("no_relax_below_binding")
forbid (principal, action == Action::"Relax", resource)
when { principal.tier < context.binding_tier };
```
(An unknown issuer, e.g. an RWA forward, has `kind == "UNKNOWN"`: no permit matches, so Cedar returns Deny with no determining policy. The UI shows `default_deny`.)

`cedar_adapter.py` contract (verified cedarpy 4.12.2 API):
```python
from cedarpy import PolicySet, is_authorized, Decision      # is_authorized(request, policies, entities, schema=None)
_POLICIES = PolicySet.from_str(<text of aadesh.cedar>)        # parsed ONCE at import
request  = {"principal": 'Issuer::"dm-gbn"', "action": 'Action::"Close"',
            "resource": 'Cohort::"aarav"', "context": {"binding_tier": 0}}
entities = [ {"uid": {"type": "Issuer", "id": "dm-gbn"}, "attrs": {...}, "parents": []},
             {"uid": {"type": "Cohort", "id": "aarav"}, "attrs": {...}, "parents": []} ]
res = is_authorized(request, _POLICIES, entities)             # no schema at runtime
allowed = res.decision == Decision.Allow
ids = [res.diagnostics.id_annotations_by_reason.get(r, r) for r in res.diagnostics.reasons]
errors = list(res.diagnostics.errors)                          # non-empty => treat as Deny (fail closed)
```
- Public function: `authorize(issuer_id: str | None, action: str, member_id: str, binding_tier: int) -> CedarDecision`, wrapped in `functools.lru_cache(maxsize=4096)` (args are hashable primitives). `issuer_id=None` maps to `Issuer::"unknown"` (kind `UNKNOWN`, tier 0, district "", school_id "").
- Fail closed: any exception or any `diagnostics.errors` => `Deny`, `errors=[...]`.
- If `id_annotations_by_reason` is missing/empty in the installed version, fall back to a positional map built by regex over the policy text (`policy0` = first policy, …). `scripts/cedar_smoke.py` must print which mode works.
- Test (in `test_cedar.py`): `validate_policies(policies_text, Schema.from_str(schema_text)).validation_passed is True`.

## 7. Resolver spec (`backend/aadesh/resolver.py`) — PURE

```python
def resolve(claims: Sequence[ClaimRecord], member: Member, *, target_date: date,
            as_of: datetime | None, household_id: str = "demo") -> CohortVerdict
```
`as_of=None` means "include everything in the ledger". The function must be a pure function of its arguments: no clock, no randomness, no I/O, no env vars, no globals that change. Cedar evaluation is pure and allowed.

Ordered algorithm (implement exactly; every step has a test):
0. **Canonicalise.** Drop duplicate `claim_id`s (keep first). Drop any claim whose `claim_id` is the `parent_claim_id` of another claim in the set (status `OVERRIDDEN / SUPERSEDED_BY_CONFIRMATION`). Sort by `(issued_at or datetime.min.replace(tzinfo=IST), claim_id)`. `ingested_at` is never read.
1. **Time gate.** If `as_of` is set and `issued_at > as_of` → `NOT_APPLICABLE / NOT_YET_ISSUED` (inclusive: `issued_at == as_of` is visible).
2. **Quarantine.** `issued_at is None` and not `confirmed_by_user` → `QUARANTINED / UNDATED`. (Checked BEFORE authorization: an undated claim from an unknown issuer is quarantined, not "not authorized".)
3. **Scope match.** For each directive: `member.grade in scope.classes` AND (`scope.boards` is None or `member.board in scope.boards`) AND (`scope.districts` is None or `member.district in scope.districts`) AND (`scope.school_id` is None or `== member.school_id`). No directive matches → `NOT_APPLICABLE / OUT_OF_SCOPE`. If several match, keep the **most specific** by `(school_id is not None, boards is not None, 13 - len(classes), districts is not None)` descending; tie → stricter effect (higher rank), then later `start_time`.
4. **Date applicability.** Window = `[effective_from, +inf)` if `until_further_orders` else `[effective_from, effective_to]`. Claims with `effective_from is None` and pending confirmation skip this step (handled in 5). `target_date` outside window → `NOT_APPLICABLE / DATE_NOT_APPLICABLE`.
5. **Pending.** `needs_confirmation` non-empty and not `confirmed_by_user` → `PENDING / NEEDS_CONFIRMATION` (kept aside; used in step 10).
6. **Jurisdiction (Cedar pass 1).** For each remaining claim: action = `NATIVE_ACTION[effect]`, `binding_tier = 0`. `Deny` → `NOT_AUTHORIZED / CEDAR_DENY` (drop). Pending claims are also checked here (for step 10) but never supersede or bind.
7. **Supersession (per issuer).** Among authorized, non-pending claims with a matching directive, per `issuer_id`, the latest by `(issued_at, effect rank, start_time, claim_id)` wins; earlier ones → `OVERRIDDEN / SUPERSEDED_BY_LATER_ORDER`. Result = effective set `E` (one claim per issuer).
8. **Ratchet (Cedar pass 2).** For each `c` in `E`: `higher = [e for e in E if TIER(e.kind) > TIER(c.kind) and rank(e.effect) > rank(c.effect)]`. If `higher` is non-empty: action = `Relax`, `binding_tier = max tier in higher`, call Cedar again. (Cedar will return `Deny` via `no_relax_below_binding`; record its policy ids; status `NOT_AUTHORIZED / CEDAR_DENY`; drop.) Using `E` (not the post-denial set) is equivalent to a fixpoint because both orderings are strict and transitive. Equal strictness is NOT a relax.
9. **Verdict.** Survivors `S`. If empty → `OPEN` (summary: "No binding order applies"). Else strictest by `(rank, start_time)` (for `OPEN_LATE` the later start is stricter). All survivors with the same key → `WINS / TIES_STRICTEST` (single → `STRICTEST_EFFECTIVE`); others → `OVERRIDDEN / LESS_STRICT_THAN_WINNER`.
10. **UNCONFIRMED.** For each pending claim `p` that Cedar authorizes (action = native, `binding_tier = 0`) with a matching directive: if its potential effect is strictly stricter than the verdict from step 9 (by `(rank, start_time)`) → verdict state = `UNCONFIRMED`, `pending_claim_ids` filled, `determining_claim_ids` stays from step 9. A pending claim that cannot change the verdict does NOT cause `UNCONFIRMED` (it stays `PENDING` in the receipt).
11. **Receipt.** One `ClaimDecision` per input claim, sorted canonically; `summary` one sentence; `ledger_digest = sha256("\n".join(sorted(claim_ids)))`; `last_definite_key` is computed by `recompute.py` (needs the previous stored item), not here.

Confirmation flow: `POST /claims/{claim_id}/confirm` appends a NEW `ClaimRecord` copy with the patched field, `needs_confirmation=[]`, `confirmed_by_user=True`, `parent_claim_id=<old>`, new `claim_id`. The ledger stays append-only.

## 8. DynamoDB design (single table `AadeshTable`, PAY_PER_REQUEST, Streams `NEW_AND_OLD_IMAGES`)

Keys: `PK` (S), `SK` (S). Use `ConsistentRead=True` on every ledger/verdict read inside `recompute`.

| Item | PK | SK | Key attributes |
|---|---|---|---|
| Claim (append-only ledger) | `HH#<hh>` | `CLAIM#<claim_id>` | `claim_id`, `claim_json`, `source_sha256`, `ingested_at` |
| Verdict (OCC) | `HH#<hh>` | `VERDICT#<member_id>` | `state`, `start_time`, `definite_key`, `last_definite_key`, `version` (N), `ledger_digest`, `receipt_json`, `pending_claim_ids`, `target_date`, `computed_at`, `suppress_alert` (BOOL) |
| Extraction cache | `CACHE#<source_sha256>` | `EXTRACT#v1` | `raw_extraction_json`, `trace_json`, `model_id`, `latency_ms`, `created_at` |
| Alert idempotency | `ALERT#<hh>` | `<member_id>#v<version>` | `status` (PENDING/SENT), `from_key`, `to_key`, `sns_message_id`, `created_at`, `sent_at` |
| Job status | `JOB#<hh>#<sha>` | `STATUS` | `status`, `trace_json`, `claim_id`, `error`, `updated_at` |

Exact expressions (copy verbatim):

```python
# (a) Append-only ledger: replay/duplicate claim_id is rejected. claim_id is part of SK, so the key attributes encode it.
table.put_item(
    Item={"PK": f"HH#{hh}", "SK": f"CLAIM#{claim.claim_id}", "claim_id": claim.claim_id, ...},
    ConditionExpression="attribute_not_exists(PK)")
# botocore ClientError code "ConditionalCheckFailedException"  ->  ReplayRejected  ->  HTTP 409

# (b) Verdict write with optimistic concurrency (works for first write and for updates)
table.update_item(
    Key={"PK": f"HH#{hh}", "SK": f"VERDICT#{member_id}"},
    UpdateExpression=("SET #st=:st, start_time=:stt, definite_key=:dk, last_definite_key=:ldk, "
                      "ledger_digest=:ld, receipt_json=:rj, pending_claim_ids=:pc, target_date=:td, "
                      "computed_at=:ca, suppress_alert=:sa, household_id=:hh, member_id=:mid, #v=:next"),
    ConditionExpression="attribute_not_exists(PK) OR #v = :expected",
    ExpressionAttributeNames={"#st": "state", "#v": "version"},
    ExpressionAttributeValues={":expected": expected_version, ":next": expected_version + 1, ...})
# On ConditionalCheckFailedException: occ_conflicts += 1; sleep random 20-80 ms; re-read version+ledger; recompute; retry (max 8)

# (c) Extraction cache: first writer wins; a later identical write is a silent no-op
table.put_item(Item={"PK": f"CACHE#{sha}", "SK": "EXTRACT#v1", ...}, ConditionExpression="attribute_not_exists(PK)")
# read path: table.get_item(Key={"PK": f"CACHE#{sha}", "SK": "EXTRACT#v1"})

# (d) Alert idempotency (stream retries are at-least-once)
table.put_item(Item={"PK": f"ALERT#{hh}", "SK": f"{member_id}#v{version}", "status": "PENDING", ...},
               ConditionExpression="attribute_not_exists(PK)")
#   success -> sns.publish -> update_item SET #s=:sent, sns_message_id=:m, sent_at=:t
#   ConditionalCheckFailedException -> get_item: status SENT => log ALERT_DUPLICATE_SUPPRESSED, skip;
#                                      status PENDING => resume (publish again, then mark SENT)
```

`recompute_household(hh, suppress_alerts)`: for each member: **read verdict version → read ledger (consistent) → resolve → if `ledger_digest` equals stored digest, skip write (idempotent) → else OCC write**. `last_definite_key` = this verdict's `definite_key` if state is definite else the previous item's `last_definite_key`. Return per member `{attempts, occ_conflicts, version, state, skipped}`.

## 9. Streams, alerts, digest

`handlers/stream_flip.py` (event source filter: `SK` prefix `VERDICT#`, eventName MODIFY/INSERT). For each record (use `TypeDeserializer`), emit ONE structured JSON log line (`print(json.dumps({...}))`) with an `event` field:
- no `OldImage` (INSERT) → `BASELINE_SUPPRESSED`
- `NewImage.suppress_alert == True` → `BASELINE_SUPPRESSED`
- `NewImage.state == "UNCONFIRMED"` → `UNCONFIRMED_NO_ALERT`
- `NewImage.definite_key == OldImage.last_definite_key` → **`NO_FLIP_ALERT_SUPPRESSED`** (include `member_id`, `version`)
- else flip → idempotent alert (d) → publish SNS → **`ALERT_SENT`** (include `from_key`, `to_key`, `sns_message_id`); duplicate delivery → **`ALERT_DUPLICATE_SUPPRESSED`**.
SNS subject: `Aadesh: <Name> — <from> → <to> for Mon 21 Dec`. Body: 3 lines of the receipt summary + the disclaimer. Email only.

`handlers/digest.py` (target of the one-time schedule): read both stored verdicts, build text via `digest.py`, publish to SNS with subject `Aadesh 5:30 AM digest (simulated)`, log `DIGEST_SENT`.

`POST /demo/simulate-digest`: `scheduler.create_schedule(Name=f"aadesh-digest-{epoch}", ScheduleExpression=f"at({utc_dt:%Y-%m-%dT%H:%M:%S})", ScheduleExpressionTimezone="UTC", FlexibleTimeWindow={"Mode":"OFF"}, ActionAfterCompletion="DELETE", Target={"Arn": DIGEST_FUNCTION_ARN, "RoleArn": SCHEDULER_ROLE_ARN, "Input": json.dumps({"household_id": hh})})`, `utc_dt = now_utc + 60 s`. Response `{schedule_name, fires_at_utc}`. Scheduler may fire up to ~1 minute late; the UI shows a countdown and the video must not depend on exact second.

## 10. API contract (FastAPI + Mangum, HTTP API `$default` stage; CORS handled by API Gateway, plus `CORSMiddleware` only when `LOCAL_DEV=1`)

| Method + path | Purpose | Notes |
|---|---|---|
| `GET /health` | warm-up | returns `{ok:true}`; must not import strands |
| `GET /households/{hh}` | members + target_date | |
| `GET /households/{hh}/verdicts` | stored verdict items | missing item => computed on the fly (`OPEN`) |
| `GET /households/{hh}/claims` | ledger list | |
| `GET /households/{hh}/timeline?from=&to=&step_minutes=1` | `list[TimelineSnapshot]` | `from/to` ISO with offset; pure resolver per step over the current ledger |
| `POST /households/{hh}/claims?suppress_alerts=` | append a pre-extracted claim (fixtures, race harness) | 201 `{accepted, claim_id, recompute}`; replay => **409** `{error:"REPLAY", aws_error_code:"ConditionalCheckFailedException", claim_id}` |
| `POST /households/{hh}/sources` | ingest image/text: store in S3, async-invoke ExtractFunction | body `{source_type, filename, content_b64 \| text, source_channel, suppress_alerts}`; 202 `{job_id}` (= sha256) |
| `POST /households/{hh}/fixtures/{fixture_id}/ingest?suppress_alerts=` | same path as sources but reads bundled fixture | fixture ids: `f1_dm_circular, f2_caqm_grap4, f3_school_whatsapp, f4_stale_forward, f4b_rwa_forward, f5_smudged_notice, f6_dm_extension` |
| `GET /households/{hh}/jobs/{job_id}` | job status + live trace | status `QUEUED, CACHE_HIT, EXTRACTING, VALIDATING, NEEDS_CONFIRMATION, DONE, FAILED` |
| `POST /claims/{claim_id}/confirm` | body `{household_id, field, value}` | appends confirmed copy, recompute |
| `POST /demo/simulate-digest` | one-time EventBridge schedule | section 9 |

Only `source` ingestion and the extract handler touch Bedrock. Raw uploads go to S3 key `orders/<sha256>.<ext>`.

## 11. Extraction contract (Strands + Bedrock) — LLM extracts, code decides

- Flow: `cache lookup (sha256)` → hit: return cached `raw_extraction_json`; miss: Strands `Agent(model=BedrockModel(...), tools=[validate_claim_json, reextract_field])` with the image/text as content blocks (`{"text": ...}`, `{"image": {"format":"png","source":{"bytes": b}}}`) → agent returns JSON → deterministic `postprocess.py` → `ClaimRecord` → ledger append → recompute.
- **Cache stores the RAW extraction**, so registry/post-processing improvements apply on every read.
- Raw schema the model must output (`RawExtraction`): `issuer_raw`, `issued_at` (ISO or null), `effective_from`, `effective_to`, `until_further_orders`, `directives[{classes, boards|null, effect, start_time|null, note|null}]`, `language`, `field_status{issued_at,effective_from,effective_to,directives: "ok"|"missing"|"illegible"}`, `field_confidence{...: 0..1}`.
- `postprocess.py` (deterministic): resolve issuer via registry (never trust model for kind/tier); `claim_id = source_sha256`; any field with status `illegible` or confidence < 0.8 → added to `needs_confirmation` and left null; `issued_at` missing → stays None (undated); `effective_from` missing (and legible) → `issued_at.date()`; `effective_to` missing and not `until_further_orders` → `effective_to = effective_from`.
- Agent tools are closures over the image bytes (the model cannot pass pixels through tool args). Max **6 tool calls** per source and max **2 re-extractions per field**; Bedrock client `Config(read_timeout=45, retries={"max_attempts": 2})`.
- `AADESH_MODEL_PROFILE`: `primary` (default) | `fallback` (second Bedrock model) | `cache_only` (no model calls; a miss fails with `NOT_IN_CACHE`) | `local_ollama` (only when running uvicorn locally). Model ids come from `BEDROCK_MODEL_PRIMARY` / `BEDROCK_MODEL_FALLBACK` (chosen by Phase 0 probe; verified-format examples: `us.amazon.nova-pro-v1:0`, `us.anthropic.claude-sonnet-4-5-20250929-v1:0`).
- Every step appends a `TraceStep` to the job item (`SET trace_json`), so the UI can animate it.

## 12. Environment variables

`TABLE_NAME`, `ORDERS_BUCKET`, `ALERT_TOPIC_ARN`, `EXTRACT_FUNCTION_NAME`, `DIGEST_FUNCTION_ARN`, `SCHEDULER_ROLE_ARN`, `BEDROCK_REGION` (default `AWS_REGION`), `AADESH_MODEL_PROFILE`, `BEDROCK_MODEL_PRIMARY`, `BEDROCK_MODEL_FALLBACK`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `LOCAL_DEV`, `SCENARIO_TARGET_DATE`, `EXTRACTOR_VERSION` (=`v1`). `scripts/env_from_stack.ps1` exports them from CloudFormation outputs for local runs.

## 13. Engineering invariants (violating any one is a bug; tests enforce them)

1. **The LLM never sets a verdict, tier, issuer kind or authorization.** It only emits `RawExtraction`.
2. `resolve()` is a pure function of `(claims, member, target_date, as_of)`. `test_purity.py` (AST lint) forbids in `resolver.py`, `models.py`, `issuers.py`, `households.py`, `cedar_adapter.py`: imports of `boto3`, `os`, `requests`, `random`; calls to `datetime.now/utcnow/today`, `time.time`, `uuid`.
3. Verdicts are recomputed **from the ledger**, never patched in place.
4. The ledger is **append-only**. No updates, no deletes (except the demo reset script).
5. `ingested_at` never influences a verdict. Supersession uses the document's `issued_at`.
6. Authority is **never** derived from model output or `source_channel`.
7. Cedar is **fail-closed** (errors ⇒ Deny). Only `cedar_adapter.py` imports cedarpy.
8. Alerts fire only when the **definite** verdict changes (`last_definite_key` vs `definite_key`), exactly once per `(member_id, version)`.
9. `UNCONFIRMED` is a first-class verdict; never guess illegible fields.
10. Every UI claim card shows status, reason, issuer tier and, for denials, the Cedar policy id (or `default_deny`).
11. All demo sources carry the visible banner **SYNTHETIC DEMO — NOT A REAL ORDER**. The UI shows the disclaimer from `DecisionReceipt` on every receipt.
12. API cold start stays small: `strands` is imported only inside `extraction/agent.py` functions.
13. Time travel = "replay the current ledger filtered by document issue time", and the UI must say so ("simulated clock").

## 14. Testing requirements (run `cd backend; pytest -q -m "not aws"`)

- `test_resolver.py`: the 15 named unit tests in file 02 (+3 bonus).
- `test_cedar.py`: policies validate against the schema; each of the 4 policy ids appears in at least one decision; fail-closed on malformed request.
- `test_property.py` (Hypothesis, `deadline=None`, derandomized seed in CI): (P1) `max_examples=1000` shuffle-invariance on the demo ledger; (P2) 300 random ledgers, shuffle-invariant; (P3) duplicates never change a verdict; (P4) adding a claim from an UNKNOWN issuer never changes a verdict; (P5) ratchet floor: the verdict is never less strict than the strictest effective claim from the highest tier present.
- `test_ledger_aws.py` (`-m aws`, real table): replay rejected, OCC conflict detected, cache first-writer-wins, alert idempotency.
- Gate runner: `python scripts/gate.py <0..6>` prints PASS/FAIL per check and exits non-zero on any FAIL. **Do not start phase N+1 until gate N prints ALL PASS.**

## 15. Working agreements for the coding agent

- Windows + PowerShell: use `;` not `&&`, `$env:NAME="v"` not `export`, forward slashes in Python paths, UTF-8 everywhere (`PYTHONUTF8=1`; open files with `encoding="utf-8"`; Hindi text must round-trip).
- Small commits per phase: `git add -A; git commit -m "phase N: <what>"`.
- Never mock AWS in `-m aws` tests or in gates; gates hit the real stack. Unit tests of pure code need no mocks.
- Never print secrets. Never commit `.preflight.json`, `.env*`, or AWS credentials.
- If something in this file is ambiguous or wrong, STOP and ask; do not improvise a new design.
- Frontend: Vite + React + TypeScript, no UI library; stamps: WINS green, OVERRIDDEN slate, QUARANTINED amber, NOT AUTHORIZED red, PENDING purple, N/A light grey. One page, "Order Court".
