import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  confirmClaimField,
  fetchClaims,
  fetchHealth,
  fetchJob,
  fetchTimeline,
  fetchVerdicts,
  ingestFixture,
  ingestSource,
  simulateDigest,
} from "./api";
import { HeaderBar } from "./components/HeaderBar";
import { InputTracePanel } from "./components/InputTracePanel";
import { OrderCourt } from "./components/OrderCourt";
import { TimeTravelBar } from "./components/TimeTravelBar";
import { VerdictChips } from "./components/VerdictChips";
import type {
  ClaimRecord,
  CohortVerdict,
  DigestScheduleResponse,
  JobStatusResponse,
  TimelineSnapshot,
} from "./types";

const BASELINE_FIXTURES = [
  "f1_dm_circular",
  "f2_caqm_grap4",
  "f3_school_whatsapp",
  "f4_stale_forward",
  "f4b_rwa_forward",
] as const;

const TERMINAL_JOB_STATUSES = new Set(["DONE", "NEEDS_CONFIRMATION", "FAILED"]);

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(reader.error ?? new Error("File read error"));
    reader.readAsDataURL(file);
  });
}

export default function App() {
  const [apiOk, setApiOk] = useState<boolean | null>(null);
  const [verdicts, setVerdicts] = useState<Record<string, CohortVerdict>>({});
  const [claims, setClaims] = useState<ClaimRecord[]>([]);
  const [timeline, setTimeline] = useState<TimelineSnapshot[]>([]);
  const [selectedChild, setSelectedChild] = useState<"aarav" | "diya">("diya");
  const [scrubIndex, setScrubIndex] = useState<number | null>(null);
  const [suppressAlerts, setSuppressAlerts] = useState(true);
  const [activeJob, setActiveJob] = useState<JobStatusResponse | null>(null);
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [digest, setDigest] = useState<DigestScheduleResponse | null>(null);
  const [countdownSec, setCountdownSec] = useState<number | null>(null);
  const timerRef = useRef<number | null>(null);

  const refreshAll = useCallback(async () => {
    const [v, c, t] = await Promise.all([fetchVerdicts(), fetchClaims(), fetchTimeline()]);
    setVerdicts(v);
    setClaims(c);
    setTimeline(t);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const h = await fetchHealth();
        if (!cancelled) setApiOk(Boolean(h.ok));
        await refreshAll();
      } catch (err) {
        if (!cancelled) {
          setApiOk(false);
          setErrorMsg(err instanceof Error ? err.message : String(err));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshAll]);

  useEffect(() => {
    if (!digest) return;
    const targetMs = new Date(digest.fires_at_utc).getTime();
    const tick = () => {
      const rem = Math.max(0, Math.ceil((targetMs - Date.now()) / 1000));
      setCountdownSec(rem);
    };
    tick();
    timerRef.current = window.setInterval(tick, 1000);
    return () => {
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
    };
  }, [digest]);

  const pollJobUntilDone = useCallback(
    async (jobId: string): Promise<JobStatusResponse> => {
      for (let i = 0; i < 120; i++) {
        await new Promise((r) => setTimeout(r, 800));
        try {
          const job = await fetchJob(jobId);
          setActiveJob(job);
          if (TERMINAL_JOB_STATUSES.has(job.status)) {
            return job;
          }
        } catch {
          // Job row may still be initializing right after 202.
        }
      }
      throw new Error(`Timed out waiting for extraction job ${jobId.slice(0, 12)}`);
    },
    []
  );

  const handleTriggerFixture = useCallback(
    async (fixtureId: string, suppress: boolean) => {
      setErrorMsg(null);
      setBusyLabel(`Ingesting ${fixtureId}…`);
      setScrubIndex(null);
      try {
        const { job_id } = await ingestFixture(fixtureId, suppress);
        await pollJobUntilDone(job_id);
        await refreshAll();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setBusyLabel(null);
      }
    },
    [pollJobUntilDone, refreshAll]
  );

  const handleLoadBaseline = useCallback(async () => {
    setErrorMsg(null);
    setScrubIndex(null);
    try {
      for (let i = 0; i < BASELINE_FIXTURES.length; i++) {
        const fid = BASELINE_FIXTURES[i];
        setBusyLabel(`Baseline ${i + 1}/${BASELINE_FIXTURES.length}: ${fid}`);
        const { job_id } = await ingestFixture(fid, true);
        await pollJobUntilDone(job_id);
      }
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyLabel(null);
    }
  }, [pollJobUntilDone, refreshAll]);

  const handleUploadImage = useCallback(
    async (file: File, suppress: boolean) => {
      setErrorMsg(null);
      setBusyLabel(`Uploading ${file.name}…`);
      setScrubIndex(null);
      try {
        const content_b64 = await fileToBase64(file);
        const { job_id } = await ingestSource({
          source_type: "image",
          filename: file.name,
          content_b64,
          source_channel: "forward",
          suppress_alerts: suppress,
        });
        await pollJobUntilDone(job_id);
        await refreshAll();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setBusyLabel(null);
      }
    },
    [pollJobUntilDone, refreshAll]
  );

  const handleSubmitText = useCallback(
    async (text: string, suppress: boolean) => {
      setErrorMsg(null);
      setBusyLabel("Ingesting pasted text…");
      setScrubIndex(null);
      try {
        const { job_id } = await ingestSource({
          source_type: "text",
          filename: "pasted.txt",
          text,
          source_channel: "forward",
          suppress_alerts: suppress,
        });
        await pollJobUntilDone(job_id);
        await refreshAll();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setBusyLabel(null);
      }
    },
    [pollJobUntilDone, refreshAll]
  );

  const handleConfirmDate = useCallback(
    async (claimId: string, dateIso: string) => {
      setErrorMsg(null);
      setConfirming(true);
      try {
        await confirmClaimField(claimId, "effective_from", dateIso);
        await refreshAll();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setConfirming(false);
      }
    },
    [refreshAll]
  );

  const handleSimulateDigest = useCallback(async () => {
    setErrorMsg(null);
    try {
      const resp = await simulateDigest();
      setDigest(resp);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  }, []);

  const claimsById = useMemo(() => {
    const map: Record<string, ClaimRecord> = {};
    for (const c of claims) map[c.claim_id] = c;
    return map;
  }, [claims]);

  const displayedVerdicts =
    scrubIndex !== null && timeline[scrubIndex] ? timeline[scrubIndex].verdicts : verdicts;

  return (
    <div className="app-shell">
      <HeaderBar
        apiOk={apiOk}
        busyLabel={busyLabel}
        digest={digest}
        countdownSec={countdownSec}
        onLoadBaseline={handleLoadBaseline}
        onSimulateDigest={handleSimulateDigest}
      />

      {errorMsg && (
        <div className="error-banner">
          <span>{errorMsg}</span>
          <button type="button" className="btn" onClick={() => setErrorMsg(null)}>
            Dismiss
          </button>
        </div>
      )}

      <VerdictChips
        verdicts={displayedVerdicts}
        simulatedMode={scrubIndex !== null}
        confirming={confirming}
        onConfirmDate={handleConfirmDate}
      />

      <main className="main-grid">
        <InputTracePanel
          busy={busyLabel !== null}
          suppressAlerts={suppressAlerts}
          activeJob={activeJob}
          onToggleSuppress={setSuppressAlerts}
          onTriggerFixture={handleTriggerFixture}
          onUploadImage={handleUploadImage}
          onSubmitText={handleSubmitText}
        />

        <OrderCourt
          selectedChild={selectedChild}
          onSelectChild={setSelectedChild}
          verdicts={displayedVerdicts}
          claimsById={claimsById}
        />
      </main>

      <TimeTravelBar
        snapshots={timeline}
        selectedIndex={scrubIndex}
        onSelectIndex={setScrubIndex}
      />
    </div>
  );
}
