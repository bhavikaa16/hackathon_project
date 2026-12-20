export type Effect = "OPEN" | "OPEN_LATE" | "HYBRID" | "CLOSED";
export type VerdictState = Effect | "UNCONFIRMED";
export type IssuerKind = "CAQM" | "STATE" | "DM" | "SCHOOL" | "UNKNOWN";
export type ClaimStatus =
  | "WINS"
  | "OVERRIDDEN"
  | "QUARANTINED"
  | "NOT_AUTHORIZED"
  | "PENDING"
  | "NOT_APPLICABLE";

export interface Scope {
  districts: string[] | null;
  classes: number[];
  boards: ("CBSE" | "STATE" | "ICSE")[] | null;
  school_id: string | null;
}

export interface Directive {
  scope: Scope;
  effect: Effect;
  start_time: string | null;
  note: string | null;
}

export interface ClaimRecord {
  claim_id: string;
  source_sha256: string;
  source_type: "image" | "text";
  source_channel: "official_site" | "school_group" | "forward" | "unknown";
  s3_key: string | null;
  issuer_raw: string;
  issuer_id: string | null;
  issuer_kind: IssuerKind;
  issued_at: string | null;
  effective_from: string | null;
  effective_to: string | null;
  until_further_orders: boolean;
  directives: Directive[];
  needs_confirmation: string[];
  confirmed_by_user: boolean;
  parent_claim_id: string | null;
  language: "en" | "hi" | "mixed";
  extraction_confidence: number;
  synthetic: boolean;
  ingested_at: string | null;
}

export interface CedarDecision {
  action: string;
  decision: "Allow" | "Deny";
  determining_policy_ids: string[];
  context: { binding_tier?: number; [k: string]: unknown };
  errors: string[];
}

export interface ClaimDecision {
  claim_id: string;
  status: ClaimStatus;
  reason_code: string;
  reason_text: string;
  issuer_id: string | null;
  issuer_kind: IssuerKind;
  tier: number;
  effect: Effect | null;
  start_time: string | null;
  cedar: CedarDecision | null;
}

export interface DecisionReceipt {
  member_id: string;
  target_date: string;
  as_of: string | null;
  ruleset_version: string;
  decisions: ClaimDecision[];
  summary: string;
  ledger_digest: string;
  disclaimer: string;
}

export interface CohortVerdict {
  household_id: string;
  member_id: string;
  target_date: string;
  as_of: string | null;
  state: VerdictState;
  start_time: string | null;
  determining_claim_ids: string[];
  pending_claim_ids: string[];
  version: number;
  last_definite_key: string | null;
  receipt: DecisionReceipt;
}

export interface TimelineSnapshot {
  as_of: string;
  claims_visible: number;
  verdicts: Record<string, CohortVerdict>;
  flips_from_previous: string[];
}

export interface TraceStep {
  step: number;
  kind:
    | "cache_hit"
    | "cache_miss"
    | "model_call"
    | "tool_call"
    | "validation"
    | "retry"
    | "confirm"
    | "error";
  name: string;
  started_at: string;
  duration_ms: number;
  summary: string;
  payload: Record<string, unknown>;
}

export interface ExtractionTrace {
  source_sha256: string;
  model_profile: string;
  model_id: string | null;
  cache_hit: boolean;
  steps: TraceStep[];
  total_ms: number;
  validation_errors: string[];
  outcome: "ok" | "needs_confirmation" | "failed";
  claim_id: string | null;
}

export interface JobStatusResponse {
  job_id: string;
  status:
    | "QUEUED"
    | "CACHE_HIT"
    | "EXTRACTING"
    | "VALIDATING"
    | "NEEDS_CONFIRMATION"
    | "DONE"
    | "FAILED"
    | string;
  trace: ExtractionTrace | null;
  claim_id: string | null;
  error: string | null;
  updated_at: string | null;
}

export interface DigestScheduleResponse {
  schedule_name: string;
  fires_at_utc: string;
  household_id: string;
}
