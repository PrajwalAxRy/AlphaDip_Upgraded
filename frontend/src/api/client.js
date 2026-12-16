const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function makeUrl(path) {
  if (!API_BASE_URL) {
    return path;
  }
  return `${API_BASE_URL}${path}`;
}

async function requestJson(path, options) {
  // Allow callers to pass a custom timeout via options.timeoutMs (default 60s,
  // momentum scans need much longer — see triggerMomentumScan).
  const { timeoutMs = 60000, ...fetchOptions } = options || {};
  const controller = new AbortController();
  const timedOut = { hit: false };
  const timeoutId = setTimeout(() => {
    timedOut.hit = true;
    controller.abort();
  }, timeoutMs);
  let response;
  try {
    response = await fetch(makeUrl(path), { ...fetchOptions, signal: controller.signal });
  } catch (err) {
    // Surface a useful message instead of "signal is aborted without reason".
    if (timedOut.hit || err?.name === "AbortError") {
      throw new Error(
        `Request to ${path} timed out after ${Math.round(timeoutMs / 1000)}s. ` +
        `The backend may be busy (a scan in progress?). Try again or wait for it to finish.`
      );
    }
    throw new Error(`Network error contacting ${path}: ${err?.message || err}`);
  } finally {
    clearTimeout(timeoutId);
  }
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const payload = await response.json();
      detail = payload.detail || detail;
    } catch {
      // Keep fallback message when server response is not JSON.
    }
    throw new Error(detail);
  }

  return response.json();
}

export function fetchDashboard() {
  return requestJson("/api/dashboard");
}

export function fetchStockTrend(symbol, range = "1y") {
  const encoded = encodeURIComponent(symbol.toUpperCase());
  return requestJson(`/api/stocks/${encoded}/trend?range=${encodeURIComponent(range)}`);
}

export function clearCache() {
  return requestJson("/api/cache/clear", { method: "POST" });
}

export function runBacktest(params) {
  return requestJson("/api/backtest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

// ── Momentum tab ─────────────────────────────────────────────────────────

export function fetchMomentumCandidates(topN = 20) {
  return requestJson(`/api/momentum/candidates?top_n=${topN}`);
}

export function triggerMomentumScan() {
  // Returns immediately — the scan runs in the background. Poll /scan/status.
  return requestJson("/api/momentum/scan", { method: "POST", timeoutMs: 15000 });
}

export function fetchScanStatus() {
  return requestJson("/api/momentum/scan/status", { timeoutMs: 10000 });
}

export function fetchUniverseStatus() {
  return requestJson("/api/momentum/universe");
}

export function refreshUniverse() {
  return requestJson("/api/momentum/universe/refresh", { method: "POST", timeoutMs: 60000 });
}

export function fetchMomentumPositions() {
  return requestJson("/api/momentum/positions");
}

export function checkPositionsToday() {
  // Returns { as_of, rows: [{ position_id, symbol, current_score, biweekly, monthly }] }
  return requestJson("/api/momentum/positions/check-today", { method: "POST" });
}

export function markBought({ symbol, entry_price, entry_date, notes }) {
  return requestJson("/api/momentum/positions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol, entry_price, entry_date, notes: notes || "" }),
  });
}

export function markSold(positionId, exitReason) {
  return requestJson(`/api/momentum/positions/${encodeURIComponent(positionId)}`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ exit_reason: exitReason || "manual" }),
  });
}
