"""Stat-arb modules — cointegration, pairs trading, half-life."""
from backend.quant.stat_arb.half_life import compute_half_life, is_fast_reverting
from backend.quant.stat_arb.cointegration import (
    compute_correlation, compute_hedge_ratio, compute_spread,
    check_spread_stationarity, find_cointegrated_pairs,
)
from backend.quant.stat_arb.pairs_trader import (
    compute_zscore, generate_pair_signal, PAIRS_TRADE_RULES,
)
