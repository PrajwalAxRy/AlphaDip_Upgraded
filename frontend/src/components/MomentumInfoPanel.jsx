/**
 * Collapsible "How this works" panel for the Momentum tab.
 *
 * Describes the IMPROVED, cross-sectional momentum methodology: risk-adjusted core rank
 * mapped to a 0-100 percentile, a separate overextension entry/size gate, statement-based
 * sector-relative quality/valuation, analyst revisions, confidence, vol-based sizing, and
 * the upgraded sell rules. Defaults to OPEN on first visit, collapsed thereafter.
 */
import { useEffect, useState } from "react";

const STORAGE_KEY = "alphadip.momentum.info.seen.v2";

export default function MomentumInfoPanel() {
  const [defaultOpen] = useState(() => {
    try {
      return !localStorage.getItem(STORAGE_KEY);
    } catch {
      return true;
    }
  });

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, "1"); } catch { /* ignore */ }
  }, []);

  return (
    <details className="info-panel" open={defaultOpen}>
      <summary>How this works — cross-sectional scoring, gates, signals (click to {defaultOpen ? "hide" : "show"})</summary>

      <div className="info-grid">

        {/* ── Momentum score composition ────────────────────────────── */}
        <div className="info-card">
          <h4>Momentum Score (0–100 percentile)</h4>
          <p>Names are ranked <strong>against each other</strong> on a risk-adjusted core
            composite, then mapped to a 0–100 cross-sectional percentile (100 = top of the
            universe today).</p>
          <ul>
            <li><span className="key">50%</span><span className="desc">12-1 return ÷ volatility (risk-adjusted momentum)</span></li>
            <li><span className="key">20%</span><span className="desc">6-1 return ÷ volatility</span></li>
            <li><span className="key">15%</span><span className="desc">Relative strength vs sector ETF / SPY</span></li>
            <li><span className="key">15%</span><span className="desc">Proximity to the 52-week high</span></li>
          </ul>
          <div className="info-callout">
            <strong>Trend gate:</strong> only names with close &gt; 200dma AND 50dma &gt; 200dma
            are ranked; others are <em>No Trend</em>. The old "near the high = penalty" rule is
            gone — leadership is no longer treated as lateness.
            <br/>Fundamentals (revisions, quality, valuation) refine the ranking of the leaders.
          </div>
        </div>

        {/* ── Overextension gate ────────────────────────────────────── */}
        <div className="info-card">
          <h4>Overextension Gate (entry timing / size)</h4>
          <p>A separate 0–100 score (distance above MAs in ATR units, RSI, 21-day return) that
            controls <em>when/how much</em> to buy — it never lowers the core rank.</p>
          <ul>
            <li><span className="band-badge band-normal">OK</span><span className="desc">0–60 — buy-now eligible</span></li>
            <li><span className="band-badge band-reduced">Reduce</span><span className="desc">60–80 — half size / needs strong revisions</span></li>
            <li><span className="band-badge band-wait">Wait</span><span className="desc">80+ — too stretched, wait for a pullback</span></li>
          </ul>
        </div>

        {/* ── Stage labels ──────────────────────────────────────────── */}
        <div className="info-card">
          <h4>Stage Labels</h4>
          <ul>
            <li><span className="stage-badge strong-rally">Strong Rally</span><span className="desc">Top ~20% of the universe</span></li>
            <li><span className="stage-badge trending">Trending</span><span className="desc">Top ~35%, healthy uptrend</span></li>
            <li><span className="stage-badge pullback-uptrend">Pullback in Uptrend</span><span className="desc">Trending but 3–7% below highs (buyable dip)</span></li>
            <li><span className="stage-badge neutral">Neutral</span><span className="desc">Mid-pack</span></li>
            <li><span className="stage-badge stretched-late">Extended (wait / size-down)</span><span className="desc">Strong rank but overextended — chase risk</span></li>
            <li><span className="stage-badge no-trend">No Trend / Lagging</span><span className="desc">Failed the trend gate, or bottom of the pack</span></li>
          </ul>
        </div>

        {/* ── Quality + valuation ───────────────────────────────────── */}
        <div className="info-card">
          <h4>Quality &amp; Valuation (sector-relative)</h4>
          <p>Computed from quarterly/TTM <strong>statements</strong> for the top-ranked names,
            standardized <em>within each sector</em> (financials routed to P/B + ROE, not P/E).</p>
          <ul>
            <li><span className="key">Quality</span><span className="desc">growth, margins, ROE, FCF, balance-sheet safety</span></li>
            <li><span className="key">Val Room</span><span className="desc">cheap fwd P/E, FCF yield, P/S (z vs sector peers; higher = cheaper)</span></li>
            <li><span className="key">Revisions</span><span className="desc">analyst EPS-trend, net up/down revisions, estimate growth, surprises</span></li>
          </ul>
          <div className="info-callout">
            The STRONG/GOOD/FAIR/POOR badge is derived from the continuous quality + valuation
            z-scores. Hover any badge for the detail.
          </div>
        </div>

        {/* ── Confidence + sizing ───────────────────────────────────── */}
        <div className="info-card">
          <h4>Confidence &amp; Suggested Size</h4>
          <ul>
            <li><span className="key">Conf</span><span className="desc">blend of price / fundamental / analyst data quality (0–100%)</span></li>
            <li><span className="key">Suggested</span><span className="desc">inverse-volatility weight, scaled by the overextension band, capped per name &amp; sector</span></li>
          </ul>
          <p style={{ marginTop: "0.5rem" }}>The Mark-Bought modal prefills the suggested size.</p>
        </div>

        {/* ── Sell signals ──────────────────────────────────────────── */}
        <div className="info-card">
          <h4>Sell Signals (for owned positions)</h4>
          <ul>
            <li><span className="signal-badge hold">HOLD</span><span className="desc">Score healthy — keep holding</span></li>
            <li><span className="signal-badge watch">WATCH</span><span className="desc">First weak reading at a cadence</span></li>
            <li><span className="signal-badge sell-soft">SELL_SOFT</span><span className="desc">2 weak cadence readings, OR rank decayed below the universe median</span></li>
            <li><span className="signal-badge sell-hard">SELL_HARD</span><span className="desc">20% trailing stop, ATR-trail (3×ATR, floored at 200dma), or death cross</span></li>
          </ul>
          <div className="info-callout">
            The <strong>ATR Stop</strong> and <strong>Risk</strong> columns surface the live trail
            price, rank-decay counter, and overextension band per position.
          </div>
        </div>

        {/* ── Universe + cadence ───────────────────────────────────── */}
        <div className="info-card">
          <h4>Universe &amp; Cadence</h4>
          <ul>
            <li><span className="key">Universe:</span><span className="desc">S&amp;P 500, ranked cross-sectionally</span></li>
            <li><span className="key">Scan:</span><span className="desc">On-demand — prices cached daily, statements weekly, revisions daily</span></li>
            <li><span className="key">Trailing stop:</span><span className="desc">20% off highest-price-since-entry</span></li>
            <li><span className="key">ATR trail:</span><span className="desc">3×ATR below the high, floored at the 200dma</span></li>
            <li><span className="key">Rank decay:</span><span className="desc">below the universe median for 2 consecutive checks</span></li>
          </ul>
        </div>
      </div>
    </details>
  );
}
