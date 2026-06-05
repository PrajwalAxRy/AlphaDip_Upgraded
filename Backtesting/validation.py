"""Out-of-sample validation: walk-forward optimization + DSR + PBO.

Research conclusion (verified): walk-forward + Deflated Sharpe Ratio + Probability of
Backtest Overfitting is the validated choice (the "CPCV is strictly best" claim was
refuted). All math here is pure numpy/stdlib — no scipy/statsmodels — so it installs in
both venvs (incl. Python 3.14).

Key idea: hand-tuned weights/thresholds are EXPECTED to fail live. We (1) optimize the
ScoreConfig on a rolling in-sample window and test on the next out-of-sample window,
(2) track the number of trials so the winning Sharpe can be deflated, and (3) compute
PBO via combinatorially-symmetric cross-validation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import combinations

import numpy as np
import pandas as pd

from alphadip_quant import Panel, ScoreConfig

from engine import ExecConfig, run_backtest
from metrics import compute_metrics


# ════════════════════════════════════════════════════════════════════════
# Normal distribution helpers (no scipy)
# ════════════════════════════════════════════════════════════════════════


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Inverse normal CDF (Acklam's rational approximation)."""
    if p <= 0.0:
        return -math.inf
    if p >= 1.0:
        return math.inf
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


# ════════════════════════════════════════════════════════════════════════
# Deflated Sharpe Ratio (Bailey & Lopez de Prado 2014)
# ════════════════════════════════════════════════════════════════════════


def sharpe_ratio(returns: np.ndarray, periods_per_year: int = 252) -> float:
    r = np.asarray(returns, dtype="float64")
    r = r[np.isfinite(r)]
    if len(r) < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * math.sqrt(periods_per_year))


def deflated_sharpe_ratio(
    returns: np.ndarray,
    n_trials: int,
    periods_per_year: int = 252,
) -> dict:
    """Probability that the observed Sharpe exceeds what `n_trials` would yield by luck.

    Returns dict with the (non-annualized) observed SR, the deflation benchmark SR0, and
    the DSR (a probability in [0,1]; >0.95 is the usual "real edge" bar).
    """
    r = np.asarray(returns, dtype="float64")
    r = r[np.isfinite(r)]
    T = len(r)
    if T < 4:
        return {"sr": 0.0, "sr0": 0.0, "dsr": 0.0, "n_trials": n_trials, "T": T}

    mean, std = r.mean(), r.std(ddof=1)
    if std == 0:
        return {"sr": 0.0, "sr0": 0.0, "dsr": 0.0, "n_trials": n_trials, "T": T}

    sr = mean / std  # per-period (non-annualized) SR, as the DSR formula expects
    # Skew & excess kurtosis of returns.
    g1 = float(((r - mean) ** 3).mean() / std ** 3)
    g2 = float(((r - mean) ** 4).mean() / std ** 4)  # raw kurtosis (3 = normal)

    # Expected maximum of N independent trial SRs (variance of trial SRs ~1/T assumed).
    N = max(1, int(n_trials))
    e = math.e
    gamma = 0.5772156649015329  # Euler-Mascheroni
    z1 = _norm_ppf(1 - 1.0 / N)
    z2 = _norm_ppf(1 - 1.0 / (N * e))
    expected_max_z = (1 - gamma) * z1 + gamma * z2
    sr_std = math.sqrt((1.0 - g1 * sr + (g2 - 1.0) / 4.0 * sr ** 2) / (T - 1)) if (T - 1) > 0 else 0.0
    sr0 = sr_std * expected_max_z  # deflation benchmark

    denom = math.sqrt(max(1e-12, 1.0 - g1 * sr + (g2 - 1.0) / 4.0 * sr ** 2))
    dsr = _norm_cdf(((sr - sr0) * math.sqrt(T - 1)) / denom)
    return {
        "sr": round(sr * math.sqrt(periods_per_year), 4),  # annualized for display
        "sr_per_period": round(sr, 6),
        "sr0": round(sr0, 6),
        "dsr": round(dsr, 4),
        "n_trials": N,
        "T": T,
        "skew": round(g1, 4),
        "kurtosis": round(g2, 4),
    }


# ════════════════════════════════════════════════════════════════════════
# Probability of Backtest Overfitting (CSCV; Bailey et al. 2017)
# ════════════════════════════════════════════════════════════════════════


def probability_of_backtest_overfitting(perf_matrix: np.ndarray, n_splits: int = 10) -> dict:
    """PBO via combinatorially-symmetric cross-validation.

    perf_matrix: shape (T_observations, N_strategies) of per-period returns; each column
    is one configuration's return stream. We split the timeline into ``n_splits`` blocks,
    form all balanced train/test partitions, pick the in-sample best strategy, and measure
    how often it lands in the bottom half out-of-sample. PBO = that frequency.
    """
    M = np.asarray(perf_matrix, dtype="float64")
    if M.ndim != 2 or M.shape[1] < 2:
        return {"pbo": None, "note": "need >=2 strategies"}

    T, N = M.shape
    S = n_splits if n_splits % 2 == 0 else n_splits - 1
    S = max(2, min(S, T))
    block_idx = np.array_split(np.arange(T), S)

    logits = []
    for train_blocks in combinations(range(S), S // 2):
        train_set = set(train_blocks)
        tr = np.concatenate([block_idx[b] for b in range(S) if b in train_set])
        te = np.concatenate([block_idx[b] for b in range(S) if b not in train_set])
        if len(tr) < 2 or len(te) < 2:
            continue

        def sr_cols(rows):
            sub = M[rows]
            mu = sub.mean(axis=0)
            sd = sub.std(axis=0, ddof=1)
            sd[sd == 0] = np.nan
            return mu / sd

        is_sr = sr_cols(tr)
        oos_sr = sr_cols(te)
        if not np.isfinite(is_sr).any():
            continue
        best = int(np.nanargmax(is_sr))
        # OOS rank of the IS-best (0..1, 1 = best OOS).
        order = pd.Series(oos_sr).rank(method="average").to_numpy()
        rank = order[best] / (np.isfinite(oos_sr).sum() + 1)
        rank = min(max(rank, 1e-6), 1 - 1e-6)
        logits.append(math.log(rank / (1 - rank)))

    if not logits:
        return {"pbo": None, "note": "no valid splits"}
    logits = np.array(logits)
    pbo = float((logits <= 0).mean())  # IS-best fell to bottom half OOS
    return {"pbo": round(pbo, 4), "n_partitions": len(logits),
            "median_logit": round(float(np.median(logits)), 4)}


# ════════════════════════════════════════════════════════════════════════
# Walk-forward optimization
# ════════════════════════════════════════════════════════════════════════


@dataclass
class WFWindow:
    is_start: pd.Timestamp
    is_end: pd.Timestamp
    oos_start: pd.Timestamp
    oos_end: pd.Timestamp
    best_params: dict
    is_metric: float
    oos_metrics: dict


def _slice_panels(panels: dict[str, Panel], start, end) -> dict[str, Panel]:
    out = {}
    for tk, p in panels.items():
        df = p.df.loc[(p.df.index >= start) & (p.df.index <= end)]
        if len(df) < 60:
            continue
        spy = p.spy_close.loc[(p.spy_close.index >= start) & (p.spy_close.index <= end)] if p.spy_close is not None else None
        out[tk] = Panel(symbol=tk, df=df, spy_close=spy,
                        earnings_dates=p.earnings_dates, shares_out=p.shares_out)
    return out


def _objective(trades, equity_df, contributions=None) -> float:
    """In-sample objective to maximize: net Sharpe, penalized for too few trades."""
    m = compute_metrics(trades, equity_df, contributions)
    if m["n_trades"] < 10:
        return -math.inf
    return m["sharpe_net"]


def walk_forward(
    panels: dict[str, Panel],
    search_space: list[ScoreConfig],
    base_exec: ExecConfig | None = None,
    is_years: int = 3,
    oos_years: int = 1,
    step_years: int = 1,
) -> dict:
    """Rolling optimize→test. Returns windows, stitched OOS returns, DSR, PBO, n_trials."""
    base_exec = base_exec or ExecConfig()
    all_dates = pd.DatetimeIndex(sorted(set().union(*[set(p.df.index) for p in panels.values()])))
    if len(all_dates) == 0:
        return {"note": "no data"}

    start, end = all_dates[0], all_dates[-1]
    windows: list[WFWindow] = []
    stitched_oos: list[float] = []
    # Per-config OOS return streams (aligned by window) for the PBO matrix.
    oos_streams: dict[int, list[float]] = {i: [] for i in range(len(search_space))}
    n_trials = 0

    is_start = start
    while True:
        is_end = is_start + pd.DateOffset(years=is_years)
        oos_start = is_end
        oos_end = oos_start + pd.DateOffset(years=oos_years)
        if oos_start >= end:
            break

        is_panels = _slice_panels(panels, is_start, is_end)
        oos_panels = _slice_panels(panels, oos_start, min(oos_end, end))
        if not is_panels or not oos_panels:
            is_start = is_start + pd.DateOffset(years=step_years)
            continue

        # Optimize on in-sample.
        best_i, best_obj, best_cfg = -1, -math.inf, None
        for i, cfg in enumerate(search_space):
            n_trials += 1
            tr, eq, dg = run_backtest(is_panels, cfg, base_exec)
            obj = _objective(tr, eq, dg.get("contributions"))
            if obj > best_obj:
                best_obj, best_i, best_cfg = obj, i, cfg
            # Record this config's OOS daily returns for PBO (TWR, ex-contributions).
            tr_o, eq_o, dg_o = run_backtest(oos_panels, cfg, base_exec)
            m_o = compute_metrics(tr_o, eq_o, dg_o.get("contributions"))
            oos_streams[i].extend(m_o["daily_returns"])

        if best_cfg is None:
            is_start = is_start + pd.DateOffset(years=step_years)
            continue

        # Test the IS-best on out-of-sample.
        tr_oos, eq_oos, dg_oos = run_backtest(oos_panels, best_cfg, base_exec)
        m_oos = compute_metrics(tr_oos, eq_oos, dg_oos.get("contributions"))
        stitched_oos.extend(m_oos["daily_returns"])
        windows.append(WFWindow(
            is_start=is_start, is_end=is_end, oos_start=oos_start, oos_end=oos_end,
            best_params={"profile": best_cfg.profile,
                         "buy_threshold": best_cfg.buy_threshold,
                         "w_ibs": best_cfg.w_ibs, "w_rsi2": best_cfg.w_rsi2,
                         "w_atr_dist": best_cfg.w_atr_dist, "w_range": best_cfg.w_range},
            is_metric=round(best_obj, 3), oos_metrics={
                "n_trades": m_oos["n_trades"], "sharpe_net": m_oos["sharpe_net"],
                "expectancy": m_oos["expectancy_per_trade"], "cagr": m_oos["cagr"],
            },
        ))
        is_start = is_start + pd.DateOffset(years=step_years)

    stitched = np.array(stitched_oos, dtype="float64")
    dsr = deflated_sharpe_ratio(stitched, n_trials) if len(stitched) else {}

    # Build PBO matrix from per-config OOS streams (truncate to common length).
    valid = {i: s for i, s in oos_streams.items() if len(s) > 0}
    pbo = {"pbo": None, "note": "insufficient configs"}
    if len(valid) >= 2:
        min_len = min(len(s) for s in valid.values())
        if min_len >= 20:
            mat = np.column_stack([np.array(s[:min_len]) for s in valid.values()])
            pbo = probability_of_backtest_overfitting(mat)

    return {
        "n_windows": len(windows),
        "n_trials": n_trials,
        "windows": [w.__dict__ for w in windows],
        "oos_sharpe": round(sharpe_ratio(stitched), 3) if len(stitched) else None,
        "deflated_sharpe": dsr,
        "pbo": pbo,
        "stitched_oos_len": len(stitched),
    }
