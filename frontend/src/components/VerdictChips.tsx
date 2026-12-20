import { useState } from "react";
import type { CohortVerdict } from "../types";

interface VerdictChipsProps {
  verdicts: Record<string, CohortVerdict>;
  simulatedMode: boolean;
  confirming: boolean;
  onConfirmDate: (claimId: string, dateIso: string) => void;
}

const CHILDREN = [
  { id: "aarav", name: "Aarav", meta: "Class 4 • State Board • DPS Demo • Gautam Buddh Nagar" },
  { id: "diya", name: "Diya", meta: "Class 10 • CBSE • DPS Demo • Gautam Buddh Nagar" },
] as const;

function formatStateLabel(v: CohortVerdict | undefined): string {
  if (!v) return "OPEN";
  if (v.state === "OPEN_LATE" && v.start_time) {
    return `OPEN_LATE (${v.start_time.slice(0, 5)} AM)`;
  }
  return v.state;
}

export function VerdictChips({
  verdicts,
  simulatedMode,
  confirming,
  onConfirmDate,
}: VerdictChipsProps) {
  const [customDate, setCustomDate] = useState("2026-12-22");
  const disclaimer =
    verdicts.aarav?.receipt.disclaimer ||
    verdicts.diya?.receipt.disclaimer ||
    "Verdict follows from the inputs provided; authenticity of inputs is not verified. Demo orders are SYNTHETIC.";

  return (
    <section className="verdict-section">
      <div className="verdict-grid">
        {CHILDREN.map((child) => {
          const v = verdicts[child.id];
          const state = v?.state ?? "OPEN";
          const pendingId = v?.pending_claim_ids?.[0] ?? null;
          return (
            <div key={child.id} className={`verdict-card state-${state}`}>
              <div className="verdict-top">
                <div>
                  <div className="child-name">{child.name}</div>
                  <div className="child-meta">{child.meta}</div>
                </div>
                <div className={`verdict-badge state-${state}`}>{formatStateLabel(v)}</div>
              </div>

              <p className="verdict-summary">
                {v?.receipt.summary ?? "No binding order applies yet."}
              </p>

              <div className="verdict-meta-row">
                <span>Target: Mon, 21 Dec 2026</span>
                <span>OCC v{v?.version ?? 0}</span>
                <span>
                  {simulatedMode ? "Simulated view" : "Live ledger"}
                </span>
              </div>

              {state === "UNCONFIRMED" && pendingId && !simulatedMode && (
                <div className="confirm-banner">
                  <div className="confirm-title">
                    Action Required — unreadable start date on notice {pendingId.slice(0, 10)}…
                  </div>
                  <div className="confirm-actions">
                    <button
                      type="button"
                      className="btn btn-accent"
                      disabled={confirming}
                      onClick={() => onConfirmDate(pendingId, "2026-12-21")}
                    >
                      21 Dec
                    </button>
                    <button
                      type="button"
                      className="btn btn-accent"
                      disabled={confirming}
                      onClick={() => onConfirmDate(pendingId, "2026-12-22")}
                    >
                      22 Dec
                    </button>
                    <input
                      type="date"
                      value={customDate}
                      onChange={(e) => setCustomDate(e.target.value)}
                      aria-label="Other effective date"
                    />
                    <button
                      type="button"
                      className="btn"
                      disabled={confirming || !customDate}
                      onClick={() => onConfirmDate(pendingId, customDate)}
                    >
                      Confirm Other date
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="disclaimer-bar">{disclaimer}</div>
    </section>
  );
}
