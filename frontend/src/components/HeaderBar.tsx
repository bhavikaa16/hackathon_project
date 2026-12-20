import type { DigestScheduleResponse } from "../types";

interface HeaderBarProps {
  apiOk: boolean | null;
  busyLabel: string | null;
  digest: DigestScheduleResponse | null;
  countdownSec: number | null;
  onLoadBaseline: () => void;
  onSimulateDigest: () => void;
}

export function HeaderBar({
  apiOk,
  busyLabel,
  digest,
  countdownSec,
  onLoadBaseline,
  onSimulateDigest,
}: HeaderBarProps) {
  const dotClass = apiOk === true ? "ok" : apiOk === false ? "err" : "";
  const statusText =
    apiOk === true ? "ap-south-1 API live" : apiOk === false ? "API unreachable" : "Checking API…";

  return (
    <header className="header-bar">
      <div className="brand-block">
        <h1>
          Aadesh (आदेश)
          <span className="synth-badge">SYNTHETIC DEMO — NOT A REAL ORDER</span>
        </h1>
        <p className="subtitle">Which school order actually counts for tomorrow?</p>
      </div>

      <div className="header-right">
        <span className="health-pill">
          <span className={`health-dot ${dotClass}`} />
          {statusText}
        </span>

        <button
          type="button"
          className="btn"
          disabled={busyLabel !== null}
          onClick={onLoadBaseline}
        >
          {busyLabel ?? "Load Baseline (f1–f4b)"}
        </button>

        <button
          type="button"
          className="btn btn-primary"
          disabled={busyLabel !== null}
          onClick={onSimulateDigest}
        >
          Simulate 5:30 AM Digest
        </button>

        {digest && (
          <div className="digest-banner">
            <span>
              Scheduled <code>{digest.schedule_name}</code>
            </span>
            <span className="digest-countdown">
              {countdownSec !== null && countdownSec > 0
                ? `${countdownSec}s`
                : "Fired / check email"}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
