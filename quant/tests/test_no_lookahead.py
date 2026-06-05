"""No-look-ahead invariant: factor[t] must not change when future rows are appended.

If a factor or the composite score at date t differs depending on whether data after t
exists, it is peeking into the future and would inflate the backtest. We compute the
full-history frame, then recompute on a truncated frame and require the overlapping
values to match.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from alphadip_quant import ScoreConfig, build_panel, compute_factor_frame


def _assert_prefix_stable(profile_cfg, synthetic_ohlcv, cols, cut=480):
    full_panel = build_panel("TEST", synthetic_ohlcv)
    full = compute_factor_frame(full_panel, profile_cfg)

    trunc_panel = build_panel("TEST", synthetic_ohlcv.iloc[:cut])
    trunc = compute_factor_frame(trunc_panel, profile_cfg)

    for col in cols:
        a = full[col].iloc[:cut]
        b = trunc[col]
        both = a.notna() & b.notna()
        np.testing.assert_allclose(
            a[both].to_numpy(), b[both].to_numpy(), rtol=1e-9, atol=1e-9,
            err_msg=f"look-ahead detected in column '{col}'",
        )


def test_legacy_no_lookahead(synthetic_ohlcv):
    _assert_prefix_stable(ScoreConfig.legacy(), synthetic_ohlcv, ["range", "rsi", "trend", "volume", "score"])


def test_improved_no_lookahead(synthetic_ohlcv):
    _assert_prefix_stable(ScoreConfig.improved(), synthetic_ohlcv, ["composite_z", "multiplier", "score"])
