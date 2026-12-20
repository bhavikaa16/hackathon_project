# Aadesh (आदेश) — Deterministic School Order Court

> **"Which school order actually counts for tomorrow?"**
>
> Aadesh turns messy Hindi and English cold-wave / GRAP school circulars (images and WhatsApp forwards) into typed claims, then runs a **pure, unit-tested resolver and AWS Cedar tighten-only policy ratchet** to produce one auditable verdict per child — with receipts. An email alert fires **only when a definite verdict actually flips**.

**Honest framing:** *The verdict that follows from these inputs, with receipts.* Aadesh never claims a screenshot or forward is authentic. Every demo document and image in this repository is **SYNTHETIC** and visibly watermarked **`SYNTHETIC DEMO — NOT A REAL ORDER`**.

---

## Why This Problem Matters (The "Hard Part")

During Delhi-NCR winter cold waves and severe air-quality alerts, parents juggle contradictory screenshots across official sites, district circulars, school WhatsApp groups, and undated forwards. An LLM asked *"is school closed tomorrow?"* can hallucinate, cave to a lower authority's informal forward, or guess a smudged date.

Aadesh solves the hard parts by design:

1. **Strict Neuro-Symbolic Separation (LLM Extracts, Code Decides):**
   - The **AWS Strands Agents SDK** loop (`ExtractFunction`) only emits a `RawExtraction` JSON object using two closure tools (`validate_claim_json` and `reextract_field`, capped at 6 tool calls / 2 retries per field).
   - **Issuer tier and kind are NEVER taken from the LLM.** `backend/aadesh/issuers.py` resolves `issuer_id` and tier solely from a static registry (`CAQM` Tier 4, `DM` Tier 2, `SCHOOL` Tier 1, anything else `UNKNOWN` Tier 0).
   - An AST purity lint (`backend/tests/test_purity.py`) guarantees `resolver.py`, `models.py`, `issuers.py`, `households.py`, and `cedar_adapter.py` contain zero I/O, network, clock, or randomness.

2. **AWS Cedar Tighten-Only Ratchet (`aadesh.cedar`):**
   - Jurisdiction policies (`caqm_binds_ncr`, `dm_binds_own_district`, `school_binds_own_cohort`) enforce who may bind a cohort; unknown forwards hit **default deny** (`[]`).
   - Ratchet policy (`no_relax_below_binding`) forbids any lower authority from relaxing a stricter order issued by a higher tier (e.g., a school WhatsApp claiming Class 4 is open while DM/CAQM orders closure/hybrid). Equal strictness is permitted and ties.
   - Fail-closed: any Cedar evaluation error becomes `Deny`. Only `cedar_adapter.py` imports `cedarpy`.

3. **Accurate GRAP Stage III vs Stage IV & Strictness Modelling:**
   - **Stage III:** classes up to V in hybrid mode (Delhi, Gurugram, Faridabad, Ghaziabad, Gautam Buddh Nagar).
   - **Stage IV (in addition to Stage III):** classes VI–IX and XI in hybrid mode; **classes X and XII stay physical**.
   - **Strictness ranking (explicit modelling choice):** degree of loss of normal in-person routine: `OPEN (0) < OPEN_LATE (1) < HYBRID (2) < CLOSED (3)`. For `OPEN_LATE`, a later start time is stricter.

4. **Append-Only Ledger, Optimistic Concurrency & Idempotent Alerts:**
   - **Replay rejection:** `CLAIM#<claim_id>` uses `ConditionExpression="attribute_not_exists(PK)"` -> real `ConditionalCheckFailedException` -> HTTP `409`.
   - **OCC recomputation:** `VERDICT#<member_id>` writes require `attribute_not_exists(PK) OR #v = :expected` with max 8 retries and 20–80 ms random backoff.
   - **Alert idempotency & flip suppression:** DynamoDB Streams (`SK` prefix `VERDICT#`) compares `definite_key` against `OldImage.last_definite_key`. Unchanged verdicts log `NO_FLIP_ALERT_SUPPRESSED`; `UNCONFIRMED` verdicts log `UNCONFIRMED_NO_ALERT`; flips claim `ALERT#<hh>` / `<member>#v<ver>` once before publishing to SNS.

5. **Mathematical Confidence — 1,000-Shuffle Invariance & Live 20-Way Race Harness:**
   - **Hypothesis property tests** (`backend/tests/test_property.py`) prove permutation invariance across **1,000 shuffles** of the 7-order demo ledger in **~2s**, plus 300 random ledgers, duplicate idempotence, unknown-issuer inertness, and the ratchet floor.
   - **20-concurrent race harness** (`scripts/race_replay.py`) fires 7 unique + 13 duplicate claims across a `threading.Barrier(20)` at live API Gateway/DynamoDB and asserts **7 accepted, 13 replays rejected (`ConditionalCheckFailedException`), real OCC retries, and verdicts `IDENTICAL` to the pure local resolver.**

---

## Architecture (`ap-south-1`)

Full diagram + ASCII view in [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart LR
    UI["Order Court UI (React + Vite + TS)"]
    APIGW["API Gateway HTTP API"]
    API["ApiFunction (FastAPI + Mangum)"]
    S3["OrdersBucket (S3)"]
    EXT["ExtractFunction (Strands Agents SDK)"]
    MODEL["Vision Model (Bedrock / Gemini fallback)"]
    DDB["AadeshTable (DynamoDB + Streams)"]
    CORE["Pure Resolver + Cedar Ratchet"]
    STREAM["StreamFlipFunction"]
    SCHED["EventBridge Scheduler (now+60s)"]
    DIGEST["DigestFunction"]
    SNS["AlertTopic (SNS Email)"]

    UI --> APIGW --> API
    API --> S3
    API -->|"async Event"| EXT
    API --> DDB
    API --> SCHED --> DIGEST --> SNS
    EXT --> S3
    EXT --> DDB
    EXT --> MODEL
    EXT --> CORE --> DDB
    DDB -->|"VERDICT# stream"| STREAM --> SNS
```

### AWS Services & AWS Open-Source Tools Used

| Service / Tool | Role in Aadesh |
|---|---|
| **AWS Lambda (Python 3.12, x86_64)** | 4 functions: `ApiFunction`, `ExtractFunction`, `StreamFlipFunction`, `DigestFunction` |
| **Amazon API Gateway (HTTP API)** | `$default` stage forwarding routes to `ApiFunction` (single-source FastAPI CORS) |
| **Amazon DynamoDB + Streams** | Single-table ledger (`PAY_PER_REQUEST`), SHA-256 raw cache, OCC verdicts, alert idempotency, filtered `NEW_AND_OLD_IMAGES` stream |
| **Amazon S3** | Private `OrdersBucket` storing raw uploaded images and normalized text (`orders/<sha256>.<ext>`) |
| **Amazon SNS** | Email alerts on definite verdict flips and simulated 5:30 AM morning digests |
| **Amazon EventBridge Scheduler** | One-time `at(now+60s)` UTC schedule with `ActionAfterCompletion="DELETE"` |
| **Amazon Bedrock** | Primary/fallback vision Converse backend (`apac.amazon.nova-pro-v1:0` / `apac.amazon.nova-lite-v1:0`) |
| **AWS SAM** | Single-template IaC (`template.yaml`, `samconfig.toml`) deployed to `ap-south-1` |
| **AWS Strands Agents SDK (`1.70.0`)** | Agentic extraction loop with `validate_claim_json` and `reextract_field` closure tools |
| **Cedar Policy Engine (`cedarpy 4.12.2`)** | Jurisdiction and tighten-only ratchet enforcement (`backend/aadesh/cedar/aadesh.cedar`) |

---

## Setup, Testing, Deployment & Local UI

All commands use **Windows PowerShell** syntax (`;` not `&&`, UTF-8 everywhere).

### 1. Python environment (Phase 0)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8="1"; $env:AWS_REGION="ap-south-1"; $env:AWS_DEFAULT_REGION="ap-south-1"
pip install -r backend\requirements.lock
```

### 2. Offline tests (Pure Resolver, Cedar, AST Purity, Postprocess, Hypothesis 1,000-shuffle)
```powershell
cd backend
pytest -q -m "not aws"
cd ..
```

### 3. Live AWS tests & 20-concurrent race/replay harness
```powershell
. .\scripts\env_from_stack.ps1
cd backend
pytest -q -m aws tests\test_ledger_aws.py
cd ..
python scripts\race_replay.py --api $env:API_URL --n 20 --seed 7
```

### 4. Build (no Docker required) & deploy to `ap-south-1`
API/Stream/Digest functions use `.build/lambda_pkg` (**49.65 MB**, no `strands`). `ExtractFunction` uses `.build/extract_pkg` (**81.59 MB**, built via `uv` with Linux environment markers to avoid `mcp -> pywin32` on Windows).
```powershell
.\scripts\build_lambda.ps1
sam deploy --region ap-south-1 --resolve-s3 --capabilities CAPABILITY_IAM --no-confirm-changeset --no-fail-on-empty-changeset --stack-name aadesh
```

### 5. Reset demo state between takes & switch model profile
```powershell
# Reset demo household & refresh cache while keeping f1_dm_circular uncached for live extraction
python scripts\reset_demo.py --seed-cache --exclude-cache f1_dm_circular

# Switch ExtractFunction model profile without redeploying
.\scripts\set_model_profile.ps1 -Profile primary
# or:
.\scripts\set_model_profile.ps1 -Profile gemini -GeminiApiKey "<YOUR_KEY>"
```

### 6. Run the Order Court UI locally
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Set `frontend/.env.local` with `VITE_API_URL=<ApiUrl>`.

### 7. Gate runner (verifies every phase against live stack)
```powershell
python scripts\gate.py 1   # Pure core, fixtures, 30 offline tests, P1 1,000-shuffle < 20s
python scripts\gate.py 2   # Live /health, DDB AWS tests, 20-way race harness, Stream flip logs
python scripts\gate.py 3   # Dual Lambda packages, async extraction pipeline, 1-tap confirm flow
python scripts\gate.py 4   # EventBridge Scheduler 60s digest -> CloudWatch DIGEST_SENT
python scripts\gate.py 5   # Vite build + live 17-snapshot timeline endpoint
python scripts\gate.py 6   # Final end-to-end submission gate
```

---

## AI Coding Tools Disclosure

In compliance with hackathon disclosure rules, the following AI tools were used while building Aadesh:

- **Claude** — Architecture design, deterministic resolver specification, Cedar policy design, and fixture/test specification (`CLAUDE.md`, `02_FIXTURES_AND_TESTS.md`).
- **Antigravity** — Implementation coding agent used to scaffold, implement, debug, test, deploy, and verify the backend, infrastructure, scripts, and React Order Court UI.
- **Gemini** — Brainstorming/guidance during development and optional fallback vision extraction model adapter inside the AWS Strands Agents SDK (`AADESH_MODEL_PROFILE=gemini`).

---

## Disclaimer

Every circular, WhatsApp message, and notice image in `backend/fixtures/` and `backend/aadesh/fixtures_data/` is **SYNTHETIC** and carries the visible watermark **`SYNTHETIC DEMO — NOT A REAL ORDER`**. No real government officer names, seals, signatures, or official order numbers are used. All verdicts follow strictly from the inputs provided; input authenticity is not verified.
