"""
Quant Module — quantitative research, factor models, stat-arb, ML signals.

Public API:
    from backend.quant import (
        compute_momentum_score,
        compute_value_score,
        compute_quality_score,
        build_factor_portfolio,
        find_cointegrated_pairs,
        generate_pair_signal,
        compute_features,
        score_features,
        get_active_factors,
    )
"""
# Factors
from backend.quant.factors.momentum import compute_momentum_score, rank_by_momentum
from backend.quant.factors.value import compute_value_score, rank_by_value
from backend.quant.factors.quality import compute_quality_score, rank_by_quality
from backend.quant.factors.low_vol import compute_volatility, compute_low_vol_score, rank_by_low_vol
from backend.quant.factors.factor_portfolio import (
    z_score_normalize, build_composite_scores, select_top_n, build_factor_portfolio,
)

# Stat-arb
from backend.quant.stat_arb.half_life import compute_half_life, is_fast_reverting
from backend.quant.stat_arb.cointegration import (
    compute_correlation, compute_hedge_ratio, compute_spread,
    check_spread_stationarity, find_cointegrated_pairs,
)
from backend.quant.stat_arb.pairs_trader import (
    compute_zscore, generate_pair_signal, PAIRS_TRADE_RULES,
)

# ML
from backend.quant.ml.feature_engineer import compute_features, compute_rsi, compute_return
from backend.quant.ml.signal_scorer import score_features, is_actionable

# Mean reversion
from backend.quant.mean_reversion import (
    check_rsi_extreme_buy, check_rsi_extreme_sell,
    check_bollinger_reversion, check_gap_fill,
)

# Regime rotation
from backend.quant.regime_rotation import (
    get_active_factors, get_factor_weights, get_regime_key,
    should_rebalance, REGIME_FACTOR_ROTATION,
)

__all__ = [
    # Factors
    "compute_momentum_score", "rank_by_momentum",
    "compute_value_score", "rank_by_value",
    "compute_quality_score", "rank_by_quality",
    "compute_volatility", "compute_low_vol_score", "rank_by_low_vol",
    "z_score_normalize", "build_composite_scores", "select_top_n", "build_factor_portfolio",
    # Stat-arb
    "compute_half_life", "is_fast_reverting",
    "compute_correlation", "compute_hedge_ratio", "compute_spread",
    "check_spread_stationarity", "find_cointegrated_pairs",
    "compute_zscore", "generate_pair_signal", "PAIRS_TRADE_RULES",
    # ML
    "compute_features", "compute_rsi", "compute_return",
    "score_features", "is_actionable",
    # Mean reversion
    "check_rsi_extreme_buy", "check_rsi_extreme_sell",
    "check_bollinger_reversion", "check_gap_fill",
    # Regime rotation
    "get_active_factors", "get_factor_weights", "get_regime_key",
    "should_rebalance", "REGIME_FACTOR_ROTATION",
]
