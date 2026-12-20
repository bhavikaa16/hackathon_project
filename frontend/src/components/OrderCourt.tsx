import { useState } from "react";
import type { ClaimDecision, ClaimRecord, CohortVerdict } from "../types";

interface OrderCourtProps {
  selectedChild: "aarav" | "diya";
  onSelectChild: (id: "aarav" | "diya") => void;
  verdicts: Record<string, CohortVerdict>;
  claimsById: Record<string, ClaimRecord>;
}

const TIER_LABELS: Record<number, string> = {
  4: "Tier 4 CAQM",
  3: "Tier 3 State",
  2: "Tier 2 DM",
  1: "Tier 1 School",
  0: "Tier 0 Unknown",
};

function formatIssuedAt(iso: string | null | undefined): string {
  if (!iso) return "Undated";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }) + " IST";
}

function formatEffect(d: ClaimDecision): string {
  if (!d.effect) return "—";
  if (d.effect === "OPEN_LATE" && d.start_time) {
    return `OPEN_LATE ${d.start_time.slice(0, 5)}`;
  }
  return d.effect;
}

export function OrderCourt({
  selectedChild,
  onSelectChild,
  verdicts,
  claimsById,
}: OrderCourtProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const verdict = verdicts[selectedChild];
  const decisions = verdict?.receipt.decisions ?? [];

  return (
    <section className="panel">
      <div className="panel-header">
        <h2 className="panel-title">Order Court — Auditable Claim Cards ({decisions.length})</h2>
        <div className="segmented" role="tablist" aria-label="Child filter">
          <button
            type="button"
            className={selectedChild === "aarav" ? "active" : ""}
            onClick={() => onSelectChild("aarav")}
          >
            Aarav (Class 4)
          </button>
          <button
            type="button"
            className={selectedChild === "diya" ? "active" : ""}
            onClick={() => onSelectChild("diya")}
          >
            Diya (Class 10)
          </button>
        </div>
      </div>

      {decisions.length === 0 ? (
        <div className="empty-state">
          No orders in the ledger yet. Click <strong>Load Baseline (f1–f4b)</strong> or trigger any fixture on the left.
        </div>
      ) : (
        <div className="claims-list">
          {decisions.map((d) => {
            const claim = claimsById[d.claim_id];
            const isOpen = !!expanded[d.claim_id];
            const policyText = d.cedar
              ? d.cedar.determining_policy_ids.length > 0
                ? d.cedar.determining_policy_ids.join(", ")
                : d.cedar.decision === "Deny"
                  ? "default_deny"
                  : "allow"
              : null;

            return (
              <article key={d.claim_id} className={`claim-card status-${d.status}`}>
                <div className="claim-top">
                  <div className="claim-issuer">
                    <div className="issuer-raw">{claim?.issuer_raw ?? d.issuer_id ?? "Unknown issuer"}</div>
                    <div className="issuer-sub">
                      <span className={`tier-badge t${d.tier}`}>
                        {TIER_LABELS[d.tier] ?? `Tier ${d.tier}`}
                      </span>
                      <span>
                        id: <code>{d.issuer_id ?? "None"}</code>
                      </span>
                      <span>• {formatIssuedAt(claim?.issued_at)}</span>
                      <span>• effect: <strong>{formatEffect(d)}</strong></span>
                    </div>
                  </div>
                  <span className={`stamp status-${d.status}`}>
                    {d.status.replace("_", " ")}
                  </span>
                </div>

                <div className="claim-reason">
                  <span className="reason-code">{d.reason_code}</span>
                  <span>{d.reason_text}</span>
                </div>

                {d.cedar && (
                  <div className={`cedar-receipt ${d.cedar.decision === "Deny" ? "deny" : "allow"}`}>
                    <strong>CEDAR {d.cedar.decision.toUpperCase()}</strong>
                    <span>Action::{d.cedar.action}</span>
                    <span>binding_tier={String(d.cedar.context?.binding_tier ?? 0)}</span>
                    <span>policy={policyText}</span>
                    {d.cedar.errors.length > 0 && (
                      <span>errors={d.cedar.errors.join("; ")}</span>
                    )}
                  </div>
                )}

                <button
                  type="button"
                  className="json-toggle-btn"
                  onClick={() =>
                    setExpanded((prev) => ({ ...prev, [d.claim_id]: !prev[d.claim_id] }))
                  }
                >
                  {isOpen ? "Hide JSON Receipt" : "View JSON Receipt"}
                </button>

                {isOpen && (
                  <pre className="json-pre">
                    {JSON.stringify({ decision: d, claim: claim ?? null }, null, 2)}
                  </pre>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
