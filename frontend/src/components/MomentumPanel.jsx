import { useCallback, useEffect, useRef, useState } from "react";
import {
  checkPositionsToday,
  fetchMomentumCandidates,
  fetchMomentumPositions,
  fetchScanStatus,
  markBought,
  markSold,
  triggerMomentumScan,
} from "../api/client";
import MomentumCandidates from "./MomentumCandidates";
import MomentumPositions from "./MomentumPositions";
import MarkBoughtModal from "./MarkBoughtModal";
import MomentumInfoPanel from "./MomentumInfoPanel";
import UniverseStatus from "./UniverseStatus";

const POLL_MS = 1000;

function formatStamp(iso) {
  if (!iso) return "never";
  return new Date(iso).toLocaleString("en-US", {
    month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function formatDuration(seconds) {
  if (!seconds || seconds < 1) return "0s";
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function ScanProgress({ scan }) {
  if (!scan) return null;
  const pct = Math.max(0, Math.min(100, scan.percent || 0));
  const fillClass =
    scan.status === "succeeded" ? "succeeded" :
    scan.status === "failed" ? "failed" : "";
  const counts =
    scan.total > 0 ? `${scan.processed}/${scan.total}` : "—";
  return (
    <div className="scan-progress">
      <div className="scan-progress-bar">
        <div className={`scan-progress-fill ${fillClass}`} style={{ width: `${pct}%` }} />
      </div>
      <div className="scan-progress-meta">
        <span className="phase">{scan.phase || (scan.status === "running" ? "Starting…" : "")}</span>
        <span className="counts">{counts} · {pct.toFixed(1)}%</span>
        <span className="elapsed">elapsed {formatDuration(scan.elapsed_seconds)}</span>
      </div>
    </div>
  );
}

const TOP_N_OPTIONS = [20, 50, 100, 200, 500];

export default function MomentumPanel() {
  const [candidates, setCandidates] = useState([]);
  const [scannedAt, setScannedAt] = useState(null);
  const [topN, setTopN] = useState(20);
  const [positions, setPositions] = useState({ open: [], closed: [] });
  const [scan, setScan] = useState(null);          // last status snapshot from server
  const [posBusy, setPosBusy] = useState(false);
  const [todayCheck, setTodayCheck] = useState(null); // { as_of, byId: { [id]: {biweekly,monthly} } }
  const [todayBusy, setTodayBusy] = useState(false);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null);
  const pollRef = useRef(null);

  const isRunning = scan?.status === "running";

  const loadCandidates = useCallback(async (n) => {
    setError("");
    try {
      const res = await fetchMomentumCandidates(n);
      setCandidates(res.candidates || []);
      setScannedAt(res.scanned_at);
    } catch (e) {
      setError(e.message || "Failed to load candidates.");
    }
  }, []);

  const loadPositions = useCallback(async () => {
    try {
      const res = await fetchMomentumPositions();
      setPositions(res);
      // A reload invalidates any prior 'check today' snapshot — clear it so the user
      // doesn't see stale verdicts pinned to refreshed rows.
      setTodayCheck(null);
    } catch (e) {
      setError((prev) => prev || (e.message || "Failed to load positions."));
    }
  }, []);

  const handleCheckToday = async () => {
    setError("");
    setTodayBusy(true);
    try {
      const res = await checkPositionsToday();
      const byId = {};
      for (const row of res.rows || []) {
        byId[row.position_id] = { biweekly: row.biweekly, monthly: row.monthly };
      }
      setTodayCheck({ asOf: res.as_of, byId });
    } catch (e) {
      setError(e.message || "Check today failed.");
    } finally {
      setTodayBusy(false);
    }
  };

  // Reload candidates whenever topN changes.
  useEffect(() => {
    loadCandidates(topN);
  }, [topN, loadCandidates]);

  // On mount: load positions AND check whether a scan is already in progress (e.g. from
  // a previous tab) so the bar resumes. Candidates are loaded by the topN effect above.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      await loadPositions();
      try {
        const status = await fetchScanStatus();
        if (!cancelled) setScan(status);
      } catch { /* harmless */ }
    })();
    return () => { cancelled = true; };
  }, [loadPositions]);

  // While running, poll every POLL_MS. Stop on terminal state.
  useEffect(() => {
    if (!isRunning) {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
      return;
    }
    pollRef.current = setInterval(async () => {
      try {
        const status = await fetchScanStatus();
        setScan(status);
        if (status.status === "succeeded") {
          await loadCandidates(topN);
          await loadPositions();
        }
      } catch (e) {
        setError(e.message || "Lost contact with backend during scan.");
      }
    }, POLL_MS);
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [isRunning, topN, loadCandidates, loadPositions]);

  const handleScan = async () => {
    setError("");
    try {
      const initial = await triggerMomentumScan();
      setScan(initial);  // starts the polling effect above
    } catch (e) {
      setError(e.message || "Scan failed to start.");
    }
  };

  const handleMarkBought = (cand) => {
    setModal({ symbol: cand.symbol, defaultPrice: cand.current_price ?? cand.last_close, candidate: cand });
  };

  const handleConfirmBuy = async (payload) => {
    await markBought(payload);
    setModal(null);
    await loadPositions();
    await loadCandidates(topN);
  };

  const handleMarkSold = async (pos) => {
    if (!window.confirm(`Mark ${pos.symbol} as sold at the latest close?`)) return;
    setPosBusy(true);
    try {
      await markSold(pos.id, "manual");
      await loadPositions();
    } catch (e) {
      setError(e.message || "Could not mark sold.");
    } finally {
      setPosBusy(false);
    }
  };

  return (
    <>
      <MomentumInfoPanel />

      <section className="panel reveal-up">
        <div className="panel-head">
          <h2>Momentum — S&P 500 Rally Candidates</h2>
          <p>Top names by composite momentum score. Mark any as bought to track sell signals.</p>
        </div>

        <div className="momentum-toolbar">
          <button type="button" className="refresh-button" onClick={handleScan} disabled={isRunning}>
            {isRunning ? "Scanning…" : "Refresh Scan"}
          </button>
          <label className="top-n-label">
            Show top
            <select
              className="top-n-select"
              value={topN}
              onChange={(e) => setTopN(Number(e.target.value))}
              disabled={isRunning}
            >
              {TOP_N_OPTIONS.map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </label>
          <span className="scan-meta">Last scan: {formatStamp(scannedAt)}</span>
          <UniverseStatus />
          {(isRunning || scan?.status === "succeeded" || scan?.status === "failed") && (
            <ScanProgress scan={scan} />
          )}
        </div>

        {scan?.status === "failed" ? (
          <div className="error-banner">Scan failed: {scan.error}</div>
        ) : null}

        {error ? <div className="error-banner">{error}</div> : null}

        <MomentumCandidates candidates={candidates} onMarkBought={handleMarkBought} />
      </section>

      <section className="panel reveal-up delay-1">
        <div className="panel-head">
          <h2>My Momentum Positions</h2>
          <p>HOLD / WATCH / SELL signals at biweekly + monthly cadences. SELL_HARD fires live on death-cross or 20% trailing stop.</p>
        </div>
        <div className="momentum-toolbar">
          <button
            type="button"
            className="refresh-button"
            onClick={handleCheckToday}
            disabled={todayBusy || !(positions.open?.length)}
            title="Hypothetical verdict using today's score as the next cadence reading."
          >
            {todayBusy ? "Checking…" : "Check Today"}
          </button>
          {todayCheck ? (
            <span className="scan-meta">
              Today snapshot: {todayCheck.asOf} · clears on next reload
            </span>
          ) : null}
        </div>
        <MomentumPositions
          open={positions.open || []}
          closed={positions.closed || []}
          onMarkSold={handleMarkSold}
          busy={posBusy}
          todayById={todayCheck?.byId || null}
        />
      </section>

      {modal ? (
        <MarkBoughtModal
          symbol={modal.symbol}
          defaultPrice={modal.defaultPrice}
          candidate={modal.candidate}
          onCancel={() => setModal(null)}
          onConfirm={handleConfirmBuy}
        />
      ) : null}
    </>
  );
}
