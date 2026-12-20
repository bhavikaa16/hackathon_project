import type { TimelineSnapshot } from "../types";

interface TimeTravelBarProps {
  snapshots: TimelineSnapshot[];
  selectedIndex: number | null;
  onSelectIndex: (idx: number | null) => void;
}

function minuteLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16);
  return d.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function TimeTravelBar({
  snapshots,
  selectedIndex,
  onSelectIndex,
}: TimeTravelBarProps) {
  const isSimulated = selectedIndex !== null && snapshots[selectedIndex] !== undefined;
  const maxIdx = Math.max(0, snapshots.length - 1);
  const displayIdx = isSimulated ? selectedIndex! : maxIdx;
  const currentSnap = snapshots[displayIdx];

  return (
    <footer className="scrubber-bar">
      <div className="scrubber-top">
        <div>
          <div className="scrubber-label">
            Time-Travel Scrubber (21:30 → 21:46 IST)
          </div>
          <div className="scrubber-note">
            Simulated clock — replays current ledger filtered by document issue time
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span className={`scrubber-clock ${isSimulated ? "simulated" : ""}`}>
            {isSimulated && currentSnap
              ? `SIMULATED ${minuteLabel(currentSnap.as_of)} IST (${currentSnap.claims_visible} visible)`
              : "LIVE CLOCK"}
          </span>
          <button
            type="button"
            className="btn"
            disabled={!isSimulated}
            onClick={() => onSelectIndex(null)}
          >
            Return to Live
          </button>
        </div>
      </div>

      {snapshots.length > 0 ? (
        <div className="scrubber-track-wrap">
          <input
            type="range"
            className="scrubber-range"
            min={0}
            max={maxIdx}
            step={1}
            value={displayIdx}
            onChange={(e) => onSelectIndex(Number(e.target.value))}
            aria-label="Simulated clock minute slider"
          />
          <div className="scrubber-ticks">
            {snapshots.map((snap, idx) => {
              const hasFlip = snap.flips_from_previous.length > 0;
              const active = isSimulated && idx === selectedIndex;
              return (
                <div
                  key={snap.as_of}
                  className={`tick-cell ${active ? "active" : ""}`}
                  onClick={() => onSelectIndex(idx)}
                  title={
                    hasFlip
                      ? `Flip at ${minuteLabel(snap.as_of)} IST: ${snap.flips_from_previous.join(", ")}`
                      : `${minuteLabel(snap.as_of)} IST`
                  }
                >
                  <span className={`tick-dot ${hasFlip ? "flip" : ""}`} />
                  <span>{idx % 2 === 0 || hasFlip ? minuteLabel(snap.as_of) : ""}</span>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="scrubber-note">Timeline loading…</div>
      )}
    </footer>
  );
}
