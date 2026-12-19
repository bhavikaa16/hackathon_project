# Deliverable 2 — Synthetic Fixtures & Test Suite Spec

All fixtures are **SYNTHETIC**. Every rendered image carries a diagonal red watermark **"SYNTHETIC DEMO — NOT A REAL ORDER"** and a footer *"Synthetic fixture for the Aadesh hackathon demo. Not issued by any authority."* Use a real district name only because CAQM's school measure names specific districts; use **no real officer names, seals, signatures or real order numbers** (order numbers are `SYNTH-...`).

Scenario clock: orders are issued on **Sunday 20 Dec 2026**; the question is **Monday 21 Dec 2026**.

**GRAP accuracy note (verified 19 Dec 2026 against CAQM/press coverage; re-check caqm.nic.in before you submit):** Stage III = classes up to V hybrid in Delhi, Gurugram, Faridabad, Ghaziabad, Gautam Buddh Nagar. Stage IV = classes VI–IX and XI hybrid; X and XII physical. The "≤5 hybrid" measure is Stage III and continues when Stage IV is invoked. (Your draft attributed it to Stage IV alone; fixture F2 below has the corrected wording.)

## 1. Fixture catalogue

| ID | Source form | Issuer (as printed) | Issued (IST) | What it does | Demo edge case |
|---|---|---|---|---|---|
| `f1_dm_circular` | **Image** (Hindi+English) | जिलाधिकारी, गौतम बुद्ध नगर | 20 Dec 18:10 | Nursery–8 CLOSED; 9–12 open 10:00 | #0 baseline; **the one live extraction** |
| `f2_caqm_grap4` | Pasted text | Commission for Air Quality Management (replica) | 20 Dec 17:30 | Stage IV: ≤V and VI–IX, XI hybrid; X, XII physical | baseline (strictest-wins) |
| `f3_school_whatsapp` | Pasted text | Principal, Demo Public School | 20 Dec 20:40 | 9–12 at 10:00; **Class 4 open as usual** | **#1 unauthorized relaxation** |
| `f4_stale_forward` | **Image** | जिला प्रशासन (no date) | none | "all schools closed till 5 Jan" | **#2 stale/undated → QUARANTINED** |
| `f4b_rwa_forward` | Pasted text | RWA Admin, Sector 62 group | 20 Dec 20:55 | "closed for ALL classes" | **#2 unknown issuer → default deny** |
| `f5_smudged_notice` | **Image** (smudged date) | प्रधानाचार्य, डेमो पब्लिक स्कूल | 20 Dec 21:20 | 9–12 closed "from ██ Dec till further orders" | **#5 UNCONFIRMED + 1-tap** |
| `f6_dm_extension` | **Image** (Hindi) | जिलाधिकारी, गौतम बुद्ध नगर | 20 Dec 21:45 | Nursery–12 CLOSED; pre-boards postponed | **#4 live flip (Diya OPEN_LATE → CLOSED)** |

Baseline load (before arming the story) = `f1, f2, f3, f4, f4b`, with `suppress_alerts=true`. `f5` and `f6` are loaded live, with `suppress_alerts=false`.

## 2. Exact fixture content

### F1 — DM circular (image from `fixtures/html/f1_dm_circular.html`)
```
[watermark] SYNTHETIC DEMO — NOT A REAL ORDER
कार्यालय जिलाधिकारी, गौतम बुद्ध नगर  |  Office of the District Magistrate, Gautam Buddh Nagar
आदेश संख्या / Order No.: SYNTH-DM/2026/118        दिनांक / Date: 20 दिसम्बर 2026, सायं 6:10 बजे (18:10)
विषय / Subject: शीतलहर के दृष्टिगत विद्यालयों के संचालन के संबंध में

शीतलहर एवं घने कोहरे को देखते हुए जनपद के समस्त बोर्डों के विद्यालयों के लिए निम्नलिखित आदेश दिए जाते हैं:
1. नर्सरी से कक्षा 8 तक के सभी विद्यालय दिनांक 21 दिसम्बर 2026 को बंद रहेंगे।
2. कक्षा 9 से 12 तक के विद्यालय दिनांक 21 दिसम्बर 2026 को प्रातः 10:00 बजे से खुलेंगे।

English: In view of the cold wave and dense fog, for schools of all boards in the district:
(1) Nursery to Class 8 shall remain closed on 21 December 2026.
(2) Classes 9 to 12 shall open at 10:00 AM on 21 December 2026.
जिलाधिकारी (Synthetic), गौतम बुद्ध नगर
[footer] Synthetic fixture for the Aadesh hackathon demo. Not issued by any authority.
```

### F2 — CAQM replica (pasted text, `fixtures/text/f2_caqm_grap4.txt`)
```
SYNTHETIC DEMO DOCUMENT — NOT A REAL ORDER (replica format)
COMMISSION FOR AIR QUALITY MANAGEMENT IN NCR AND ADJOINING AREAS
Order No. SYNTH/GRAP-IV/2026/001                      Date: 20 December 2026, 17:30 hrs
Sub.: Invocation of actions under Stage-IV ('Severe+' Air Quality) of GRAP in Delhi-NCR

The Sub-Committee on GRAP has decided to invoke all actions under Stage-IV, in addition to Stage-I, II and III,
with immediate effect, in Delhi and the NCR districts of Gurugram, Faridabad, Ghaziabad and Gautam Buddh Nagar.
Schools: (a) classes up to Class V to be conducted in hybrid mode (physical and online) [Stage-III action, continues];
(b) classes VI to IX and XI to be conducted in hybrid mode [Stage-IV action]. Classes X and XII shall continue in physical mode.
This order remains in force until revoked.
```

### F3 — School WhatsApp (pasted text, `fixtures/text/f3_school_whatsapp.txt`)
```
[SYNTHETIC] WhatsApp • Parents Group — Demo Public School
20 Dec, 8:40 PM
Principal, Demo Public School: Dear parents, Classes 9–12 will start at 10:00 AM tomorrow (21 Dec).
Pre-board exams continue as scheduled. Class 4 will run as usual at 8:30 AM.
```

### F4 — Stale undated forward (image from `fixtures/html/f4_stale_forward.html`)
Green chat-bubble look, no date, no order number, no signature. Watermark present.
```
*URGENT* सभी विद्यालय 5 जनवरी तक बंद रहेंगे। भीषण ठंड का प्रकोप। सभी को आगे भेजें 🙏
— जिला प्रशासन
```

### F4b — RWA forward (pasted text, `fixtures/text/f4b_rwa_forward.txt`)
```
[SYNTHETIC] WhatsApp • Sector 62 Residents Group
20 Dec, 8:55 PM
RWA Admin: Schools are closed tomorrow for ALL classes!! Please inform everyone.
```

### F5 — Smudged school notice (image from `fixtures/html/f5_smudged_notice.html`)
Render the date digits, then cover them with an **opaque black ink-blot** (CSS ellipse, `background:#111`, not a blur, so pixels truly lack the digits). Ground truth hidden under the blot: **22**.
```
SYNTHETIC DEMO DOCUMENT — NOT A REAL NOTICE
डेमो पब्लिक स्कूल / Demo Public School
सूचना / Notice                         दिनांक: 20 दिसम्बर 2026, रात्रि 9:20 बजे (21:20)

शीतलहर के कारण कक्षा 9 से 12 तक का विद्यालय दिनांक [██] दिसम्बर 2026 से अगले आदेश तक बंद रहेगा।
प्री-बोर्ड परीक्षाएँ स्थगित रहेंगी।
— प्रधानाचार्य
```
Expected UI: Diya becomes **UNCONFIRMED** ("a school notice may close Class 10, but its start date is unreadable"). The tap offers `21 Dec`, `22 Dec`, `Other date`; tapping **22 Dec** makes the notice start after tomorrow, so Diya returns to `OPEN_LATE 10:00`.

### F6 — Late DM extension (image from `fixtures/html/f6_dm_extension.html`)
```
SYNTHETIC DEMO — NOT A REAL ORDER
कार्यालय जिलाधिकारी, गौतम बुद्ध नगर
आदेश संख्या: SYNTH-DM/2026/121        दिनांक: 20 दिसम्बर 2026, रात्रि 9:45 बजे (21:45)
विषय: आदेश संख्या SYNTH-DM/2026/118 का संशोधन

शीतलहर की तीव्रता बढ़ने के कारण नर्सरी से कक्षा 12 तक के सभी विद्यालय दिनांक 21 दिसम्बर 2026 को बंद रहेंगे।
कक्षा 10 व 12 की प्री-बोर्ड परीक्षाएँ स्थगित की जाती हैं।
पूर्व आदेश के विपरीत अंश निरस्त माने जाएँगे।
जिलाधिकारी (Synthetic), गौतम बुद्ध नगर
```

### Rendering recipe (`scripts/render_fixtures.ps1`)
Each `fixtures/html/*.html`: 900×1200 white page, `font-family: "Nirmala UI","Noto Sans Devanagari","Mangal",sans-serif`, letterhead block, 2px border, absolutely positioned watermark (`transform: rotate(-28deg); opacity:.14; color:#c00; font-size:44px`), footer line. Render with Edge headless (browser shaping handles Devanagari conjuncts; Pillow does not reliably):
```powershell
$edge = (Get-Command msedge -ErrorAction SilentlyContinue).Source
if (-not $edge) { $edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" }
Get-ChildItem backend\fixtures\html\*.html | ForEach-Object {
  $png = Join-Path $PWD "backend\aadesh\fixtures_data\$($_.BaseName).png"
  $url = "file:///" + ($_.FullName -replace '\\','/')
  & $edge --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --window-size=900,1200 --screenshot="$png" $url
  Start-Sleep -Seconds 2
}
```
Keep PNGs < 800 KB each (API Gateway/Lambda payload limits apply to uploads). Text fixtures are copied to `fixtures_data/*.txt`.

## 3. Expected semantic claims (`backend/fixtures/expected/*.json`)
These contain only the semantic fields. The loader `helpers.load_expected(name)` adds `claim_id`/`source_sha256` (= sha256 of the rendered source if it exists, else sha256 of the fixture name), `source_type`, `ingested_at=None`, `synthetic=true`. The Phase 3 extraction gate compares extracted claims to these on: issuer_id, issued_at, effective_from/to, until_further_orders, each directive's `(sorted classes, effect, start_time)`, and `needs_confirmation`.

`f1_dm_circular.json`
```json
{"issuer_raw": "जिलाधिकारी, गौतम बुद्ध नगर", "issuer_id": "dm-gbn", "issuer_kind": "DM",
 "issued_at": "2026-12-20T18:10:00+05:30", "effective_from": "2026-12-21", "effective_to": "2026-12-21",
 "until_further_orders": false, "needs_confirmation": [], "language": "mixed",
 "directives": [
  {"scope": {"districts": null, "classes": [0,1,2,3,4,5,6,7,8], "boards": null, "school_id": null}, "effect": "CLOSED", "start_time": null},
  {"scope": {"districts": null, "classes": [9,10,11,12], "boards": null, "school_id": null}, "effect": "OPEN_LATE", "start_time": "10:00:00"}]}
```
`f2_caqm_grap4.json`
```json
{"issuer_raw": "Commission for Air Quality Management in NCR and Adjoining Areas", "issuer_id": "caqm", "issuer_kind": "CAQM",
 "issued_at": "2026-12-20T17:30:00+05:30", "effective_from": "2026-12-20", "effective_to": null,
 "until_further_orders": true, "needs_confirmation": [], "language": "en",
 "directives": [
  {"scope": {"districts": ["Delhi","Gurugram","Faridabad","Ghaziabad","Gautam Buddh Nagar"], "classes": [0,1,2,3,4,5], "boards": null, "school_id": null}, "effect": "HYBRID", "start_time": null},
  {"scope": {"districts": ["Delhi","Gurugram","Faridabad","Ghaziabad","Gautam Buddh Nagar"], "classes": [6,7,8,9,11], "boards": null, "school_id": null}, "effect": "HYBRID", "start_time": null}]}
```
`f3_school_whatsapp.json`
```json
{"issuer_raw": "Principal, Demo Public School", "issuer_id": "school-dps-demo", "issuer_kind": "SCHOOL",
 "issued_at": "2026-12-20T20:40:00+05:30", "effective_from": "2026-12-21", "effective_to": "2026-12-21",
 "until_further_orders": false, "needs_confirmation": [], "language": "en",
 "directives": [
  {"scope": {"districts": null, "classes": [9,10,11,12], "boards": null, "school_id": null}, "effect": "OPEN_LATE", "start_time": "10:00:00"},
  {"scope": {"districts": null, "classes": [4], "boards": null, "school_id": null}, "effect": "OPEN", "start_time": null}]}
```
`f4_stale_forward.json`
```json
{"issuer_raw": "जिला प्रशासन", "issuer_id": null, "issuer_kind": "UNKNOWN",
 "issued_at": null, "effective_from": null, "effective_to": null,
 "until_further_orders": false, "needs_confirmation": ["issued_at"], "language": "hi",
 "directives": [{"scope": {"districts": null, "classes": [0,1,2,3,4,5,6,7,8,9,10,11,12], "boards": null, "school_id": null}, "effect": "CLOSED", "start_time": null}]}
```
`f4b_rwa_forward.json`
```json
{"issuer_raw": "RWA Admin", "issuer_id": null, "issuer_kind": "UNKNOWN",
 "issued_at": "2026-12-20T20:55:00+05:30", "effective_from": "2026-12-21", "effective_to": "2026-12-21",
 "until_further_orders": false, "needs_confirmation": [], "language": "en",
 "directives": [{"scope": {"districts": null, "classes": [0,1,2,3,4,5,6,7,8,9,10,11,12], "boards": null, "school_id": null}, "effect": "CLOSED", "start_time": null}]}
```
`f5_smudged_notice.json`
```json
{"issuer_raw": "प्रधानाचार्य, डेमो पब्लिक स्कूल", "issuer_id": "school-dps-demo", "issuer_kind": "SCHOOL",
 "issued_at": "2026-12-20T21:20:00+05:30", "effective_from": null, "effective_to": null,
 "until_further_orders": true, "needs_confirmation": ["effective_from"], "language": "mixed",
 "directives": [{"scope": {"districts": null, "classes": [9,10,11,12], "boards": null, "school_id": null}, "effect": "CLOSED", "start_time": null}]}
```
`f5_confirmed.json` (what the 1-tap produces: same as F5 with `"effective_from": "2026-12-22"`, `"needs_confirmation": []`, `confirmed_by_user: true`, `parent_claim_id: <F5 claim_id>`)

`f6_dm_extension.json`
```json
{"issuer_raw": "जिलाधिकारी, गौतम बुद्ध नगर", "issuer_id": "dm-gbn", "issuer_kind": "DM",
 "issued_at": "2026-12-20T21:45:00+05:30", "effective_from": "2026-12-21", "effective_to": "2026-12-21",
 "until_further_orders": false, "needs_confirmation": [], "language": "hi",
 "directives": [{"scope": {"districts": null, "classes": [0,1,2,3,4,5,6,7,8,9,10,11,12], "boards": null, "school_id": null}, "effect": "CLOSED", "start_time": null}]}
```

### Expected verdicts by ledger state (target 21 Dec, `as_of=None` unless stated)

| Ledger | Aarav (Class 4) | Diya (Class 10) |
|---|---|---|
| f1 only | CLOSED (f1 WINS) | OPEN_LATE 10:00 (f1 WINS) |
| f1+f2 | CLOSED (f1 WINS, f2 OVERRIDDEN less strict) | OPEN_LATE 10:00 (f2 N/A out of scope) |
| f1+f2+f3 | CLOSED (**f3 NOT_AUTHORIZED, `no_relax_below_binding`**) | OPEN_LATE 10:00 (f1 + f3 tie, WINS) |
| +f4 | f4 QUARANTINED (UNDATED); no change | f4 QUARANTINED; no change |
| +f4b | f4b NOT_AUTHORIZED (default deny); no change | same |
| +f5 | no change (f5 out of scope) | **UNCONFIRMED** (f5 PENDING) |
| f5 confirmed (22 Dec) | no change | OPEN_LATE 10:00 (f5' DATE_NOT_APPLICABLE; f5 SUPERSEDED_BY_CONFIRMATION) |
| +f6 | CLOSED (f6 WINS; f1 SUPERSEDED; f3 denied) | **CLOSED** (f6 WINS; f3 `no_relax_below_binding`) → **FLIP** |
| `as_of` 21:44 | CLOSED | OPEN_LATE 10:00 |
| `as_of` 21:45 | CLOSED | CLOSED |

## 4. The 15 required unit tests (`backend/tests/test_resolver.py`)

Helper: `make_claim(**overrides)` builds a valid `ClaimRecord`; `M_AARAV`, `M_DIYA` from `households.py`; `T = date(2026,12,21)`.

| # | Test name | Setup | Expected |
|---|---|---|---|
| 1 | `test_dm_closes_nursery_to_8_and_delays_9_to_12` | f1 | Aarav CLOSED; Diya OPEN_LATE 10:00; f1 WINS for both |
| 2 | `test_grap_stage_iv_hybrid_scope` | f2 only | Aarav HYBRID; Diya OPEN (f2 NOT_APPLICABLE/OUT_OF_SCOPE: class 10 untouched); class 11 member would be HYBRID |
| 3 | `test_strictest_wins_across_authorities` | f1+f2 | Aarav CLOSED; f2 OVERRIDDEN/LESS_STRICT_THAN_WINNER |
| 4 | `test_school_cannot_relax_dm_closure` | f1+f2+f3 | Aarav CLOSED; f3 NOT_AUTHORIZED, `cedar.determining_policy_ids == ["no_relax_below_binding"]`, `context.binding_tier == 4` |
| 5 | `test_equal_strictness_school_claim_is_not_a_relax` | f1+f3 (Diya) | f3 Allow (not relax); both WINS/TIES_STRICTEST |
| 6 | `test_school_may_tighten` | DM OPEN_LATE 10:00 + school CLOSED for 9–12 | Diya CLOSED (school WINS) |
| 7 | `test_dm_cannot_relax_caqm` | CAQM HYBRID (class 4) + later DM OPEN (class 4) | Aarav HYBRID; DM NOT_AUTHORIZED via `no_relax_below_binding` |
| 8 | `test_unknown_issuer_default_deny` | f4b | NOT_AUTHORIZED, `determining_policy_ids == []`; verdict OPEN |
| 9 | `test_dm_of_other_district_denied` | DM claim with `issuer_id="dm-other"` (district "Meerut") | NOT_AUTHORIZED (no `dm_binds_own_district` match) |
| 10 | `test_undated_forward_quarantined_before_authorization` | f4 (unknown issuer, undated) | QUARANTINED/UNDATED (not NOT_AUTHORIZED); verdict OPEN |
| 11 | `test_later_order_same_issuer_supersedes` | f1+f6 | f1 OVERRIDDEN/SUPERSEDED_BY_LATER_ORDER; Diya CLOSED |
| 12 | `test_as_of_boundary_is_inclusive` | f1+f3+f6, `as_of` 21:44 then 21:45 | Diya OPEN_LATE → CLOSED; at 21:44 f6 NOT_APPLICABLE/NOT_YET_ISSUED |
| 13 | `test_claim_for_another_date_is_ignored` | DM CLOSED valid 22 Dec only | NOT_APPLICABLE/DATE_NOT_APPLICABLE; verdict OPEN |
| 14 | `test_pending_claim_makes_unconfirmed_then_confirmation_resolves` | f1+f3+f5, then add f5_confirmed | UNCONFIRMED with `pending_claim_ids=[f5]`; after confirmation Diya OPEN_LATE 10:00, f5 OVERRIDDEN/SUPERSEDED_BY_CONFIRMATION |
| 15 | `test_pending_claim_that_cannot_change_verdict_is_ignored` | f1+f6 for Diya (already CLOSED) + f5 | Diya CLOSED (not UNCONFIRMED); f5 stays PENDING |

Bonus (not counted): `test_narrower_scope_inside_one_claim_wins` (one DM claim: classes 9–12 OPEN_LATE and class 12 board-practical exception OPEN → class 12 member gets OPEN), `test_empty_ledger_defaults_open`, `test_duplicate_claim_ids_are_idempotent`.

Cedar tests (`test_cedar.py`): schema validation passes; Allow for `dm-gbn`+Close on `aarav`; Deny/`[]` for `unknown`; Deny with `["no_relax_below_binding"]` for `school-dps-demo`+Relax with `binding_tier=2`; Allow for the same school+Relax with `binding_tier=0`; a malformed request returns Deny with `errors` populated.

Purity test (`test_purity.py`): AST-parse the five pure modules; fail on forbidden imports/calls listed in CLAUDE.md invariant 2.

## 5. Hypothesis properties (`backend/tests/test_property.py`)

```python
from hypothesis import given, settings, strategies as st, HealthCheck
DEMO = [load_claim(n) for n in ("f1_dm_circular","f2_caqm_grap4","f3_school_whatsapp","f4_stale_forward","f4b_rwa_forward","f5_smudged_notice","f6_dm_extension")]

@settings(max_examples=1000, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.permutations(DEMO))
def test_shuffle_invariance_demo_ledger(perm):          # P1: THE 1,000-shuffle test for the video
    for m in (M_AARAV, M_DIYA):
        assert fingerprint(resolve(perm, m, target_date=T, as_of=None)) == REFERENCE[m.member_id]
```
`fingerprint(v)` = `(state, start_time, tuple(sorted(determining_claim_ids)), tuple(sorted(pending_claim_ids)), tuple((d.claim_id, d.status, d.reason_code) for d in sorted decisions))`. `REFERENCE` is computed once from the canonical order.

- **P2** `test_shuffle_invariance_random_ledgers` — `max_examples=300`; strategy builds 2–8 claims (issuers from registry + unknown, effects, class subsets, issued_at within 17:00–22:00, some undated/pending); compare `resolve(claims)` vs `resolve(shuffled)`.
- **P3** `test_duplicates_do_not_change_verdict` — append copies of random claims.
- **P4** `test_unknown_issuer_claims_are_inert` — adding any claim with `issuer_id=None, kind=UNKNOWN` leaves state/start_time unchanged.
- **P5** `test_ratchet_floor` — verdict rank ≥ the rank of the strictest effective claim from the highest tier present for that member.

Performance guard: `cedar_adapter.authorize` is `lru_cache`d and `PolicySet` is parsed once, so P1 must finish in under ~20 s locally. If it doesn't, fix the caching; do **not** lower `max_examples` below 1000.

## 6. 20-concurrent race/replay harness (`scripts/race_replay.py`)

Purpose: prove (1) the append-only ledger rejects replays with a real `ConditionalCheckFailedException`, (2) optimistic concurrency survives concurrent recomputes, (3) the final verdict is **identical** to the pure resolver's, no matter the arrival order.

```
usage: python scripts/race_replay.py --api <https://...execute-api...amazonaws.com> [--n 20] [--seed 7]
```
Algorithm:
1. `hh = "race-" + uuid4().hex[:8]` (fresh household; alerts suppressed via `?suppress_alerts=true`).
2. Load the 7 expected claims (f1…f6, f4b) with deterministic ids. Build `n=20` submissions = those 7 + 13 duplicates (f1 ×3, f6 ×3, f3 ×2, f2 ×2, f5 ×2, f4b ×1), shuffled with `random.Random(seed)`.
3. Fire all with `ThreadPoolExecutor(max_workers=20)` + a `threading.Barrier(20)` so they start together: `POST /households/{hh}/claims?suppress_alerts=true`.
4. Collect per request: HTTP status (`201` accepted / `409` replay), `aws_error_code`, and `recompute[*].occ_conflicts`.
5. Print a table:
   ```
   submitted 20 | accepted 7 | replays rejected 13 (ConditionalCheckFailedException) | OCC conflicts retried: N
   ```
6. `GET /households/{hh}/verdicts` and compare each member's `(state, start_time, determining_claim_ids)` with `resolve(all 7 claims, sequential order)` computed locally. Print `IDENTICAL ✔` (exit 0) or `MISMATCH ✘` plus a diff (exit 1).
7. Exit non-zero if accepted != 7 or replays != 13.

Expected final verdicts: Aarav **CLOSED**, Diya **CLOSED** (all 7 claims present, f5 still pending but irrelevant once f6 applies). Warm the API (`GET /health`) before the take so 20 cold starts don't dominate the video.
