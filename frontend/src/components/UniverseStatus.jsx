import { useCallback, useEffect, useState } from "react";
import { fetchUniverseStatus, refreshUniverse } from "../api/client";

function formatDate(iso) {
  if (!iso) return "Never";
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export default function UniverseStatus() {
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setStatus(await fetchUniverseStatus());
    } catch (e) {
      setError(e.message || "Failed to load universe status.");
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleRefresh = async () => {
    setBusy(true);
    setError("");
    try {
      setStatus(await refreshUniverse());
    } catch (e) {
      setError(e.message || "Refresh failed.");
    } finally {
      setBusy(false);
    }
  };

  if (!status && !error) return null;

  return (
    <span className={`universe-status${status?.overdue ? " overdue" : ""}`}>
      <strong>S&P 500 Universe:</strong>
      <span>{status ? `${status.count} names` : "—"}</span>
      <span className="uni-meta">
        Last refreshed {formatDate(status?.last_refreshed_at)} · Next due {formatDate(status?.next_due_at)}
      </span>
      <button type="button" className="action-button" onClick={handleRefresh} disabled={busy}>
        {busy ? "Refreshing..." : "Refresh"}
      </button>
      {error ? <span style={{ color: "#9a1c2a", fontSize: "0.8rem" }}>{error}</span> : null}
    </span>
  );
}
