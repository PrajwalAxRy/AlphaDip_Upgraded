"""
Alpha Score Backtesting Framework — Configuration
All tunable parameters in one place.
"""

from pathlib import Path

# ─── Universe ──────────────────────────────────────────────
# Single source of truth: the backend's watchlist.txt (comments/blanks ignored), so the
# backtest and the live dashboard always score the same universe. Falls back to the
# hardcoded list only if that file is unreadable.
_BACKEND_WATCHLIST = (
    Path(__file__).resolve().parent.parent / "backend" / "app" / "watchlist.txt"
)
_FALLBACK_UNIVERSE = [
    "TSM", "ASML", "AAPL", "MSFT", "GOOGL", "AMZN",
    "NVDA", "META", "TSLA", "AVGO", "ANET", "VRT",
]


def _load_universe() -> list[str]:
    try:
        symbols: list[str] = []
        for line in _BACKEND_WATCHLIST.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            # Drop any inline trailing comment, then normalize.
            sym = s.split("#", 1)[0].strip().upper()
            if sym and sym not in symbols:
                symbols.append(sym)
        return symbols or _FALLBACK_UNIVERSE
    except OSError:
        return _FALLBACK_UNIVERSE


UNIVERSE = _load_universe()
BENCHMARK = "SPY"

# ─── Backtest Period ───────────────────────────────────────
BACKTEST_START = "2021-01-01"
BACKTEST_END = None                 # None = today

# ─── Capital ───────────────────────────────────────────────
MONTHLY_CONTRIBUTION = 500.0        # dollars added each month
BUY_WHOLE_SHARES = True             # buy whole shares, roll remainder

# ─── Market Regime Gate (Step 0) ───────────────────────────
BEAR_MODE = "ignore"                # "skip" | "discount" | "ignore"
BEAR_DISCOUNT = 0.35                # multiplier when bear_mode="discount"
SPY_MA_PERIOD = 200                 # SMA period for regime filter

# ─── Stock-Level Gate (Step 1) ─────────────────────────────
STOCK_GATE_MA_PERIOD = 30           # MA period used for slope gate
MA200_SLOPE_WINDOW = 20             # days for linear regression slope

# ─── Dimension 1: Opportunity (S_opp) ─────────────────────
W_OPP = 0.35                       # weight of S_opp in final score
W_DD_PCT = 0.6                     # weight of drawdown percentile within S_opp
W_MA_DIST = 0.4                    # weight of MA200 distance within S_opp

# ─── Dimension 2: Setup Quality (S_setup) ─────────────────
W_SETUP = 0.40                     # weight of S_setup in final score
W_RSI_PCT = 0.6                    # weight of RSI percentile within S_setup
W_DIVERGENCE = 0.4                 # weight of divergence within S_setup

RSI_PERIOD = 14                    # RSI lookback
RS_RETURN_WINDOW = 50              # days for relative strength return (value-trap check)

# ─── Dimension 3: Confirmation (S_conf) ───────────────────
W_CONF = 0.25                      # weight of S_conf in final score
W_ACCUMULATION = 0.6               # weight of accumulation within S_conf
W_MACD_TURN = 0.4                  # weight of MACD turn within S_conf

ACCUM_WINDOW = 10                  # days to look for accumulation
ACCUM_CAP = 5                      # max accumulation days for score=1.0
VOL_AVG_PERIOD = 50                # days for average volume

MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
MACD_SLOPE_WINDOW = 5              # days for histogram slope
MACD_STD_WINDOW = 50               # days for histogram std
MACD_STD_DIVISOR = 5.0             # divisor for threshold

# ─── Trend Multiplier (Step 3) ─────────────────────────────
TREND_MULT_FLOOR = 0.70            # minimum multiplier
TREND_MULT_RANGE = 0.30            # max boost above floor
TREND_NORM_DENOM = 0.10            # MA25/MA100 ratio normalizer
TREND_FAST_MA_PERIOD = 25
TREND_SLOW_MA_PERIOD = 100

# Core moving-average periods used outside trend multiplier
MA200_PERIOD = 200

# ─── Decision Logic (Step 5) ──────────────────────────────
ALPHA_THRESHOLD = 0.45             # minimum score to be a candidate
TOP_N = 1                          # number of stocks to pick per month

# ─── Percentile Lookbacks ─────────────────────────────────
PERCENTILE_LOOKBACK = 504          # 2 years of trading days
DRAWDOWN_ROLLING = 252             # 52-week high window
MIN_DATA_DAYS = 252                # minimum days to score a stock

# ─── Optional Adjustments (Section 11) ────────────────────
ENABLE_VALUE_TRAP_PENALTY = True
VALUE_TRAP_PENALTY = 0.75          # multiplier: 25% penalty

ENABLE_VOLATILITY_ADJ = True
VOL_ADJ_WINDOW = 20               # realized vol window (days)
VOL_ADJ_THRESHOLD = 0.05          # daily std above which penalty kicks in
VOL_ADJ_MAX_PENALTY = 0.30        # max penalty (30%)

# ─── Divergence Parameters ────────────────────────────────
DIV_RECENT_WINDOW = 5              # last N days for recent low
DIV_PRIOR_WINDOW = 10              # days 6–15 for prior low (length)
DIV_NORM_WINDOW = 20               # days for std normalization
DIV_SCALE = 2.0                    # raw divergence divisor
