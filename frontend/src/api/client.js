const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function makeUrl(path) {
  if (!API_BASE_URL) {
    return path;
  }
  return `${API_BASE_URL}${path}`;
}

async function requestJson(path, options) {
  const response = await fetch(makeUrl(path), options);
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
