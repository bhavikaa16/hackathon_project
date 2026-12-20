import { useRef, useState } from "react";
import type { JobStatusResponse } from "../types";

export const FIXTURE_BUTTONS = [
  { id: "f1_dm_circular", label: "f1 DM Circular", tag: "Live Hindi Image", defaultSuppress: true },
  { id: "f2_caqm_grap4", label: "f2 CAQM GRAP IV", tag: "Text", defaultSuppress: true },
  { id: "f3_school_whatsapp", label: "f3 School WhatsApp", tag: "Text", defaultSuppress: true },
  { id: "f4_stale_forward", label: "f4 Stale Undated", tag: "Image", defaultSuppress: true },
  { id: "f4b_rwa_forward", label: "f4b RWA Forward", tag: "Text", defaultSuppress: true },
  { id: "f5_smudged_notice", label: "f5 Smudged Notice", tag: "Live UNCONFIRMED", defaultSuppress: false, live: true },
  { id: "f6_dm_extension", label: "f6 Late 9:45 PM DM Extension", tag: "Live Flip", defaultSuppress: false, live: true },
] as const;

interface InputTracePanelProps {
  busy: boolean;
  suppressAlerts: boolean;
  activeJob: JobStatusResponse | null;
  onToggleSuppress: (next: boolean) => void;
  onTriggerFixture: (fixtureId: string, suppress: boolean) => void;
  onUploadImage: (file: File, suppress: boolean) => void;
  onSubmitText: (text: string, suppress: boolean) => void;
}

export function InputTracePanel({
  busy,
  suppressAlerts,
  activeJob,
  onToggleSuppress,
  onTriggerFixture,
  onUploadImage,
  onSubmitText,
}: InputTracePanelProps) {
  const [pastedText, setPastedText] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) onUploadImage(file, suppressAlerts);
  };

  return (
    <aside className="panel">
      <div className="panel-header">
        <h2 className="panel-title">Ingest &amp; Agent Trace</h2>
        <label className="toggle-label">
          <input
            type="checkbox"
            checked={suppressAlerts}
            onChange={(e) => onToggleSuppress(e.target.checked)}
          />
          suppress_alerts
        </label>
      </div>

      <div className="fixture-list">
        {FIXTURE_BUTTONS.map((fx) => (
          <button
            key={fx.id}
            type="button"
            className="fixture-btn"
            disabled={busy}
            onClick={() => onTriggerFixture(fx.id, fx.defaultSuppress ? suppressAlerts : false)}
          >
            <span className="fixture-title">{fx.label}</span>
            <span className={`fixture-tag ${"live" in fx && fx.live ? "live" : ""}`}>
              {fx.tag}
            </span>
          </button>
        ))}
      </div>

      <div
        className={`upload-box ${dragActive ? "drag-active" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
      >
        <div className="upload-row">
          <strong style={{ fontSize: 12 }}>Custom Circular (Image or Text)</strong>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => fileRef.current?.click()}
          >
            Choose PNG/JPG
          </button>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg"
            style={{ display: "none" }}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadImage(file, suppressAlerts);
              e.target.value = "";
            }}
          />
        </div>
        <textarea
          placeholder="Or paste Hindi/English order text here…"
          value={pastedText}
          onChange={(e) => setPastedText(e.target.value)}
        />
        <div className="upload-row">
          <span style={{ fontSize: 11, color: "#64748b" }}>Drag &amp; drop an image above</span>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || !pastedText.trim()}
            onClick={() => {
              onSubmitText(pastedText, suppressAlerts);
              setPastedText("");
            }}
          >
            Ingest Text
          </button>
        </div>
      </div>

      <div className="trace-box">
        <div className="trace-head">
          <span>Live Strands Trace</span>
          <div className="trace-badges">
            {activeJob?.trace?.model_profile && (
              <span className="profile-chip">{activeJob.trace.model_profile}</span>
            )}
            {activeJob && <span className="profile-chip">{activeJob.status}</span>}
          </div>
        </div>

        {!activeJob ? (
          <div style={{ fontSize: 12, color: "#64748b" }}>
            Click a fixture or upload a circular to inspect cache lookups, Strands agent steps, and schema validation in real time.
          </div>
        ) : (
          <>
            <div style={{ fontSize: 11, color: "#475569", fontFamily: "ui-monospace, monospace" }}>
              job={activeJob.job_id.slice(0, 12)}…
              {activeJob.trace?.model_id ? ` • ${activeJob.trace.model_id}` : ""}
              {activeJob.trace ? ` • ${activeJob.trace.total_ms} ms` : ""}
            </div>
            {activeJob.error && (
              <div style={{ fontSize: 11.5, color: "#b91c1c" }}>{activeJob.error}</div>
            )}
            <ul className="trace-steps">
              {(activeJob.trace?.steps ?? []).map((st) => (
                <li key={st.step} className="trace-step">
                  <div className="trace-step-top">
                    <span>
                      <span className={`trace-kind ${st.kind}`}>{st.kind}</span>{" "}
                      {st.name}
                    </span>
                    <span style={{ fontFamily: "ui-monospace, monospace", color: "#64748b" }}>
                      {st.duration_ms} ms
                    </span>
                  </div>
                  <div className="trace-step-summary">{st.summary}</div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </aside>
  );
}
