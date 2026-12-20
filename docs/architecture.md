# Aadesh (आदेश) — System Architecture (`ap-south-1`)

Aadesh separates **probabilistic extraction** (LLM reads messy Hindi/English circulars) from **deterministic authority resolution** (pure Python + AWS Cedar policy engine). All verdicts are recomputed from an append-only DynamoDB ledger, and alerts fire **only** when a definite verdict actually flips.

## Mermaid Architecture Diagram

```mermaid
flowchart LR
    UI["Order Court UI (React + Vite + TS)"]
    APIGW["API Gateway HTTP API ($default)"]
    API["ApiFunction (Lambda py3.12 · FastAPI + Mangum)"]
    S3["OrdersBucket (S3 Raw Circulars)"]
    EXT["ExtractFunction (Lambda py3.12 · Strands Agents SDK)"]
    MODEL["Vision Model (Bedrock Nova / Claude · Gemini fallback)"]
    TOOLS["Closure Tools: validate_claim_json & reextract_field"]
    DDB["AadeshTable (DynamoDB PAY_PER_REQUEST · Streams)"]
    CORE["Pure Resolver + AWS Cedar Ratchet (aadesh.cedar)"]
    STREAM["StreamFlipFunction (Lambda py3.12 · Filtered VERDICT#)"]
    SCHED["EventBridge Scheduler (one-time at now+60s)"]
    DIGEST["DigestFunction (Lambda py3.12)"]
    SNS["AlertTopic (Amazon SNS · Email)"]

    UI -->|"HTTPS + Single-Source CORS"| APIGW
    APIGW --> API
    API -->|"PutObject orders/sha256.ext"| S3
    API -->|"Async Invoke (Event)"| EXT
    API -->|"ConsistentRead Ledger / Timeline"| DDB
    API -->|"CreateSchedule (aadesh-digest-*)"| SCHED
    API -.->|"Pure time-travel replay"| CORE

    EXT -->|"GetObject"| S3
    EXT -->|"Cache Lookup / First-Writer-Wins (CACHE#sha)"| DDB
    EXT -->|"On cache miss"| MODEL
    MODEL <--> TOOLS
    EXT -->|"postprocess.raw_to_claim + Append-Only PutItem"| DDB
    EXT --> CORE
    CORE -->|"OCC UpdateItem (version = :expected)"| DDB

    DDB -->|"DynamoDB Streams (NEW_AND_OLD_IMAGES)"| STREAM
    STREAM -->|"Idempotent Alert (ALERT#hh) + Flip Check"| SNS
    SCHED -->|"Invoke"| DIGEST
    DIGEST -->|"Read stored verdicts"| DDB
    DIGEST -->|"Simulated 5:30 AM digest"| SNS
```

## ASCII Architecture Diagram

```text
  +----------------------------+
  |   Order Court Web UI       |  React 19 + Vite + TypeScript
  |   (localhost:5173)         |  - Verdict Chips + 1-tap Confirm
  +-------------+--------------+  - Live Strands Trace Drawer
                |                 - Time-Travel Scrubber (21:30-21:46 IST)
                | HTTPS (single-source FastAPI CORS)
                v
  +----------------------------+
  |  API Gateway HTTP API      |  $default stage (ap-south-1)
  +-------------+--------------+
                |
                v
  +----------------------------+      PutObject       +------------------------+
  |  ApiFunction (py3.12)      +--------------------->|  S3: OrdersBucket      |
  |  FastAPI + Mangum          |                      |  orders/<sha256>.<ext> |
  |  49.65 MB (NO strands)     |      Async Event     +-----------+------------+
  +------+--------------+------+------------------+               |
         |              |                         |               | GetObject
         | CreateSched  | ConsistentRead /        v               v
         | (at now+60s) | OCC Write      +------------------------------------+
         |              |                |  ExtractFunction (py3.12, 81.59MB) |
         v              |                |  Strands Agents SDK                |
  +------------------+  |                |   - BedrockModel / Gemini REST     |
  | EventBridge      |  |                |   - validate_claim_json() tool     |
  | Scheduler        |  |                |   - reextract_field() tool         |
  +--------+---------+  |                |   - deterministic postprocess.py   |
           |            |                +-----------------+------------------+
           v            |                                  |
  +------------------+  |  +-------------------------------+
  | DigestFunction   |  |  |  Write CACHE# / CLAIM# / VERDICT# / JOB#
  | (py3.12)         |  |  v
  +--------+---------+  |  +------------------------------------------------+
           |            +->|  DynamoDB: AadeshTable (Single Table)          |
           |               |   - HH#<hh>    | CLAIM#<id>  (append-only)     |
           |               |   - HH#<hh>    | VERDICT#<m> (OCC version)     |
           |               |   - CACHE#<sha>| EXTRACT#v1  (1st-writer-wins) |
           |               |   - ALERT#<hh> | <m>#v<ver>  (idempotency)     |
           |               |   - JOB#<h>#<s>| STATUS      (live trace)      |
           |               +-----------------------+------------------------+
           |                                       |
           |                                       | Streams (SK prefix VERDICT#)
           |                                       v
           |               +------------------------------------------------+
           |               |  StreamFlipFunction (py3.12)                   |
           |               |   - INSERT/suppress -> BASELINE_SUPPRESSED     |
           |               |   - UNCONFIRMED     -> UNCONFIRMED_NO_ALERT    |
           |               |   - same def_key    -> NO_FLIP_ALERT_SUPPRESSED|
           |               |   - definite flip   -> idempotent SNS publish  |
           |               +-----------------------+------------------------+
           |                                       |
           +-------------------+-------------------+
                               v
                   +-----------------------+
                   |  Amazon SNS Topic     |
                   |  Email Alert Delivery |
                   +-----------------------+

  Pure Decision Core (imported by ApiFunction & ExtractFunction, AST-verified pure):
    models.py -> issuers.py -> households.py -> cedar_adapter.py (cedarpy 4.12.2) -> resolver.py
```

## Key Data & Safety Boundaries

- **LLM never decides:** `ExtractFunction` only emits `RawExtraction` JSON; `issuers.py` resolves `issuer_id` and `tier` from a static registry, and `resolver.py` + `aadesh.cedar` compute verdicts deterministically.
- **Fail-closed authorization:** Any Cedar error or missing policy match evaluates to `Deny`. Only `backend/aadesh/cedar_adapter.py` imports `cedarpy`.
- **Append-only ledger + OCC:** Duplicate `claim_id` writes fail with `ConditionalCheckFailedException` (HTTP `409`). Concurrent verdict updates retry with randomized 20–80 ms backoff on `version = :expected`.
- **Isolated Lambda cold starts:** `ApiFunction`, `StreamFlipFunction`, and `DigestFunction` share `.build/lambda_pkg` (**49.65 MB**, no `strands`). Only `ExtractFunction` uses `.build/extract_pkg` (**81.59 MB**, built via `uv` with Linux markers so `mcp` does not pull `pywin32`).
