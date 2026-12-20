import type {
  ClaimRecord,
  CohortVerdict,
  DigestScheduleResponse,
  JobStatusResponse,
  TimelineSnapshot,
} from "./types";

export const HOUSEHOLD_ID = "demo";
export const API_BASE = (
  import.meta.env.VITE_API_URL || "https://vqywxxtdwg.execute-api.ap-south-1.amazonaws.com"
).replace(/\/+$/, "");

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status}: ${text || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function fetchHealth(): Promise<{ ok: boolean }> {
  return requestJson("/health");
}

export function fetchVerdicts(hh = HOUSEHOLD_ID): Promise<Record<string, CohortVerdict>> {
  return requestJson(`/households/${encodeURIComponent(hh)}/verdicts`);
}

export function fetchClaims(hh = HOUSEHOLD_ID): Promise<ClaimRecord[]> {
  return requestJson(`/households/${encodeURIComponent(hh)}/claims`);
}

export function fetchTimeline(hh = HOUSEHOLD_ID): Promise<TimelineSnapshot[]> {
  const from = encodeURIComponent("2026-12-20T21:30:00+05:30");
  const to = encodeURIComponent("2026-12-20T21:46:00+05:30");
  return requestJson(
    `/households/${encodeURIComponent(hh)}/timeline?from=${from}&to=${to}&step_minutes=1`
  );
}

export function ingestFixture(
  fixtureId: string,
  suppressAlerts: boolean,
  hh = HOUSEHOLD_ID
): Promise<{ job_id: string; fixture_id: string }> {
  return requestJson(
    `/households/${encodeURIComponent(hh)}/fixtures/${encodeURIComponent(fixtureId)}/ingest?suppress_alerts=${suppressAlerts}`,
    { method: "POST" }
  );
}

export function ingestSource(
  payload: {
    source_type: "image" | "text";
    filename: string;
    content_b64?: string;
    text?: string;
    source_channel: "official_site" | "school_group" | "forward" | "unknown";
    suppress_alerts: boolean;
  },
  hh = HOUSEHOLD_ID
): Promise<{ job_id: string }> {
  return requestJson(`/households/${encodeURIComponent(hh)}/sources`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchJob(jobId: string, hh = HOUSEHOLD_ID): Promise<JobStatusResponse> {
  return requestJson(
    `/households/${encodeURIComponent(hh)}/jobs/${encodeURIComponent(jobId)}`
  );
}

export function confirmClaimField(
  claimId: string,
  field: "effective_from" | "issued_at" | "effective_to",
  value: string,
  hh = HOUSEHOLD_ID
): Promise<{ accepted: boolean; claim_id: string }> {
  return requestJson(`/claims/${encodeURIComponent(claimId)}/confirm`, {
    method: "POST",
    body: JSON.stringify({ household_id: hh, field, value }),
  });
}

export function simulateDigest(hh = HOUSEHOLD_ID): Promise<DigestScheduleResponse> {
  return requestJson("/demo/simulate-digest", {
    method: "POST",
    body: JSON.stringify({ household_id: hh }),
  });
}
