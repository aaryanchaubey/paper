"""
Tests for POC 06 — Futures & Options Automation.

Covers all 9 F&O modules:
  models, iv_calculator, greeks_engine, strike_selector,
  options_chain, strategy_selector, expiry_manager,
  futures_manager, fo_risk_manager
"""
from __future__ import annotations

import math
import pytest
from datetime import date, timedelta
from unittest.mock import MagicMock

# ── Models ──────────────────────────────────────────────────────────────────
from backend.fo.models import (
    LOT_SIZES, STRIKE_GAPS, GREEKS_LIMITS,
    OptionType, OptionAction,
    Greeks, OptionLeg, FoPosition,
    OptionsChainRow, ChainAnalysis,
)

# ── IV Calculator ───────────────────────────────────────────────────────────
from backend.fo.iv_calculator import (
    compute_iv_rank, compute_iv_percentile, iv_regime, recommend_bias,
)

# ── Greeks Engine ───────────────────────────────────────────────────────────
from backend.fo.greeks_engine import (
    compute_greeks, aggregate_portfolio_greeks, check_greeks_limits,
    _norm_cdf, _norm_pdf, _d1,
)

# ── Strike Selector ────────────────────────────────────────────────────────
from backend.fo.strike_selector import (
    get_strike_gap, round_to_strike, select_strike, _parse_offset,
    get_atm_strike, get_strike_range,
)

# ── Options Chain ───────────────────────────────────────────────────────────
from backend.fo.options_chain import (
    compute_pcr, compute_max_pain, compute_oi_support_resistance,
    detect_unusual_activity, analyze_chain,
)

# ── Strategy Selector ──────────────────────────────────────────────────────
from backend.fo.strategy_selector import (
    select_strategy, get_strategy_spec, get_strategy_legs, check_iv_condition,
    STRATEGY_SPECS,
)

# ── Expiry Manager ─────────────────────────────────────────────────────────
from backend.fo.expiry_manager import (
    compute_dte, get_dte_bracket, get_expiry_rules,
    can_add_position, should_close_short_options,
    get_next_weekly_expiry, get_next_monthly_expiry,
)

# ── Futures Manager ────────────────────────────────────────────────────────
from backend.fo.futures_manager import (
    is_eligible, compute_futures_size, should_rollover, compute_basis,
    ELIGIBLE_FUTURES,
)

# ── F&O Risk Manager ──────────────────────────────────────────────────────
from backend.fo.fo_risk_manager import (
    FoRiskManager, FoRiskVerdict, FO_RISK_DEFAULTS,
)


# ===========================================================================
#  Helpers
# ===========================================================================
def _make_chain() -> list[OptionsChainRow]:
    """Build a small options chain around 24000."""
    return [
        OptionsChainRow(strike=23800, ce_oi=50000, pe_oi=120000, ce_volume=1000, pe_volume=2000, ce_iv=0.16, pe_iv=0.18),
        OptionsChainRow(strike=23900, ce_oi=70000, pe_oi=90000,  ce_volume=1500, pe_volume=1800, ce_iv=0.15, pe_iv=0.17),
        OptionsChainRow(strike=24000, ce_oi=100000, pe_oi=100000, ce_volume=5000, pe_volume=5000, ce_iv=0.14, pe_iv=0.14),
        OptionsChainRow(strike=24100, ce_oi=130000, pe_oi=60000,  ce_volume=3000, pe_volume=1200, ce_iv=0.15, pe_iv=0.16),
        OptionsChainRow(strike=24200, ce_oi=90000, pe_oi=40000,  ce_volume=2000, pe_volume=800,  ce_iv=0.16, pe_iv=0.17),
    ]


def _future_expiry(days: int = 14) -> date:
    """Return a date `days` in the future."""
    return date.today() + timedelta(days=days)


def _make_fo_position(
    symbol: str = "NIFTY",
    strategy: str = "long_call",
    legs: list[OptionLeg] | None = None,
) -> FoPosition:
    if legs is None:
        legs = [
            OptionLeg(
                action=OptionAction.BUY, option_type=OptionType.CE,
                strike=24000, expiry=_future_expiry(14), lots=1,
                premium=200, greeks=Greeks(delta=0.5, gamma=0.002, theta=-10, vega=15),
            )
        ]
    return FoPosition(symbol=symbol, strategy_name=strategy, legs=legs)


# ===========================================================================
#  Tests — Models
# ===========================================================================
class TestModels:
    def test_lot_sizes_has_nifty(self):
        assert LOT_SIZES["NIFTY"] == 25

    def test_strike_gaps_has_banknifty(self):
        assert STRIKE_GAPS["BANKNIFTY"] == 100.0

    def test_option_type_enum(self):
        assert OptionType.CE.value == "CE"
        assert OptionType.PE.value == "PE"

    def test_option_action_enum(self):
        assert OptionAction.BUY.value == "BUY"
        assert OptionAction.SELL.value == "SELL"


class TestGreeksDataclass:
    def test_default_values(self):
        g = Greeks()
        assert g.delta == 0.0 and g.gamma == 0.0 and g.theta == 0.0 and g.vega == 0.0

    def test_add(self):
        g1 = Greeks(delta=0.5, gamma=0.01, theta=-5, vega=10)
        g2 = Greeks(delta=-0.3, gamma=0.005, theta=-3, vega=8)
        result = g1 + g2
        assert result.delta == pytest.approx(0.2)
        assert result.gamma == pytest.approx(0.015)
        assert result.theta == pytest.approx(-8)
        assert result.vega == pytest.approx(18)

    def test_mul(self):
        g = Greeks(delta=0.5, gamma=0.01, theta=-5, vega=10)
        result = g * 2.0
        assert result.delta == pytest.approx(1.0)
        assert result.vega == pytest.approx(20)

    def test_to_dict(self):
        g = Greeks(delta=0.12345, gamma=0.001234, theta=-5.678, vega=12.345)
        d = g.to_dict()
        assert d["delta"] == 0.1235  # rounded to 4 dp
        assert d["gamma"] == 0.001234  # rounded to 6 dp
        assert d["theta"] == -5.68  # rounded to 2 dp


class TestOptionLeg:
    def test_is_long(self):
        leg = OptionLeg(action=OptionAction.BUY, option_type=OptionType.CE, strike=24000, expiry=date.today())
        assert leg.is_long is True
        assert leg.is_short is False

    def test_is_short(self):
        leg = OptionLeg(action=OptionAction.SELL, option_type=OptionType.PE, strike=23800, expiry=date.today())
        assert leg.is_short is True
        assert leg.is_long is False

    def test_to_dict(self):
        leg = OptionLeg(action=OptionAction.BUY, option_type=OptionType.CE, strike=24000, expiry=date(2025, 6, 26), lots=2, premium=150)
        d = leg.to_dict()
        assert d["action"] == "BUY"
        assert d["option_type"] == "CE"
        assert d["strike"] == 24000
        assert d["expiry"] == "2025-06-26"


class TestFoPosition:
    def test_lot_size(self):
        pos = _make_fo_position(symbol="NIFTY")
        assert pos.lot_size == 25

    def test_lot_size_unknown_symbol(self):
        pos = _make_fo_position(symbol="UNKNOWN")
        assert pos.lot_size == 1

    def test_total_lots(self):
        pos = _make_fo_position()
        assert pos.total_lots == 1

    def test_portfolio_greeks_long(self):
        pos = _make_fo_position()
        g = pos.portfolio_greeks
        # BUY leg: multiplier=+1, lots=1, lot_size=25
        assert g.delta == pytest.approx(0.5 * 25)

    def test_is_hedged_single_leg(self):
        pos = _make_fo_position()
        assert pos.is_hedged is False

    def test_is_hedged_spread(self):
        legs = [
            OptionLeg(action=OptionAction.BUY, option_type=OptionType.CE, strike=24000, expiry=_future_expiry()),
            OptionLeg(action=OptionAction.SELL, option_type=OptionType.CE, strike=24200, expiry=_future_expiry()),
        ]
        pos = _make_fo_position(strategy="bull_call_spread", legs=legs)
        assert pos.is_hedged is True

    def test_to_dict(self):
        pos = _make_fo_position()
        d = pos.to_dict()
        assert d["symbol"] == "NIFTY"
        assert "portfolio_greeks" in d
        assert "is_hedged" in d


class TestChainAnalysis:
    def test_to_dict(self):
        ca = ChainAnalysis(pcr=1.05, max_pain=24000, support=[23800], resistance=[24200])
        d = ca.to_dict()
        assert d["pcr"] == 1.05
        assert d["max_pain"] == 24000


# ===========================================================================
#  Tests — IV Calculator
# ===========================================================================
class TestIVRank:
    def test_midpoint(self):
        assert compute_iv_rank(20, 30, 10) == 50.0

    def test_at_low(self):
        assert compute_iv_rank(10, 30, 10) == 0.0

    def test_at_high(self):
        assert compute_iv_rank(30, 30, 10) == 100.0

    def test_zero_range(self):
        assert compute_iv_rank(15, 15, 15) == 50.0

    def test_clamped_above(self):
        assert compute_iv_rank(35, 30, 10) == 100.0


class TestIVPercentile:
    def test_all_below(self):
        assert compute_iv_percentile(20, [10, 12, 15, 18]) == 100.0

    def test_none_below(self):
        assert compute_iv_percentile(5, [10, 12, 15, 18]) == 0.0

    def test_half_below(self):
        assert compute_iv_percentile(13, [10, 12, 15, 18]) == 50.0

    def test_empty_list(self):
        assert compute_iv_percentile(15, []) == 50.0


class TestIVRegime:
    def test_low(self):
        assert iv_regime(10) == "low"

    def test_normal(self):
        assert iv_regime(45) == "normal"

    def test_high(self):
        assert iv_regime(70) == "high"


class TestRecommendBias:
    def test_buy(self):
        assert recommend_bias(15) == "buy_options"

    def test_either(self):
        assert recommend_bias(40) == "either"

    def test_sell(self):
        assert recommend_bias(75) == "sell_options"


# ===========================================================================
#  Tests — Greeks Engine
# ===========================================================================
class TestBlackScholesHelpers:
    def test_norm_cdf_zero(self):
        assert _norm_cdf(0) == pytest.approx(0.5, abs=1e-6)

    def test_norm_cdf_large_positive(self):
        assert _norm_cdf(5) == pytest.approx(1.0, abs=1e-4)

    def test_norm_pdf_zero(self):
        expected = 1.0 / math.sqrt(2 * math.pi)
        assert _norm_pdf(0) == pytest.approx(expected, abs=1e-6)

    def test_d1_invalid_inputs(self):
        assert _d1(0, 100, 1, 0.05, 0.2) == 0.0
        assert _d1(100, 100, 0, 0.05, 0.2) == 0.0


class TestComputeGreeks:
    def test_atm_call_delta(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, option_type="CE")
        assert 0.4 <= g.delta <= 0.65  # ATM call delta ~ 0.5

    def test_atm_put_delta(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, option_type="PE")
        assert -0.65 <= g.delta <= -0.4  # ATM put delta ~ -0.5

    def test_deep_otm_call_low_delta(self):
        g = compute_greeks(spot=24000, strike=25000, dte=7, iv=0.15, option_type="CE")
        assert g.delta < 0.1

    def test_theta_negative_for_long(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, option_type="CE")
        assert g.theta < 0  # time decay costs money on longs

    def test_gamma_positive(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, option_type="CE")
        assert g.gamma > 0

    def test_vega_positive(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, option_type="CE")
        assert g.vega > 0

    def test_invalid_spot_returns_zero(self):
        g = compute_greeks(spot=0, strike=24000, dte=30, iv=0.15)
        assert g.delta == 0.0

    def test_invalid_iv_returns_zero(self):
        g = compute_greeks(spot=24000, strike=24000, dte=30, iv=0)
        assert g.delta == 0.0

    def test_lot_size_scales_theta_vega(self):
        g1 = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, lot_size=1)
        g25 = compute_greeks(spot=24000, strike=24000, dte=30, iv=0.15, lot_size=25)
        assert abs(g25.theta) == pytest.approx(abs(g1.theta) * 25, rel=0.01)


class TestAggregateGreeks:
    def test_empty_positions(self):
        g = aggregate_portfolio_greeks([])
        assert g.delta == 0.0

    def test_single_position(self):
        pos = _make_fo_position()
        g = aggregate_portfolio_greeks([pos])
        assert g.delta == pytest.approx(pos.portfolio_greeks.delta)

    def test_two_positions_add(self):
        p1 = _make_fo_position(symbol="NIFTY")
        p2 = _make_fo_position(symbol="BANKNIFTY")
        g = aggregate_portfolio_greeks([p1, p2])
        expected_delta = p1.portfolio_greeks.delta + p2.portfolio_greeks.delta
        assert g.delta == pytest.approx(expected_delta)


class TestCheckGreeksLimits:
    def test_all_ok(self):
        g = Greeks(delta=10, gamma=0.01, theta=-100, vega=500)
        alerts = check_greeks_limits(g)
        assert alerts == []

    def test_delta_too_high(self):
        g = Greeks(delta=60)
        alerts = check_greeks_limits(g)
        assert any("Delta too high" in a for a in alerts)

    def test_delta_too_low(self):
        g = Greeks(delta=-60)
        alerts = check_greeks_limits(g)
        assert any("Delta too low" in a for a in alerts)

    def test_theta_too_negative(self):
        g = Greeks(theta=-600)
        alerts = check_greeks_limits(g)
        assert any("Theta" in a for a in alerts)

    def test_vega_too_high(self):
        g = Greeks(vega=3000)
        alerts = check_greeks_limits(g)
        assert any("Vega" in a for a in alerts)

    def test_custom_limits(self):
        g = Greeks(delta=20)
        alerts = check_greeks_limits(g, {"net_delta_max": 10, "net_delta_min": -10})
        assert any("Delta too high" in a for a in alerts)


# ===========================================================================
#  Tests — Strike Selector
# ===========================================================================
class TestStrikeGap:
    def test_nifty(self):
        assert get_strike_gap("NIFTY") == 50.0

    def test_banknifty(self):
        assert get_strike_gap("BANKNIFTY") == 100.0

    def test_stock_default(self):
        assert get_strike_gap("RELIANCE") == 2.5


class TestRoundToStrike:
    def test_exact(self):
        assert round_to_strike(24000, 50) == 24000

    def test_round_up(self):
        assert round_to_strike(24030, 50) == 24050

    def test_round_down(self):
        assert round_to_strike(24015, 50) == 24000

    def test_midpoint_rounds(self):
        # Python banker's rounding: 24025/50 = 480.5 → rounds to 480 (even)
        assert round_to_strike(24025, 50) == 24000

    def test_zero_gap(self):
        assert round_to_strike(24033.45, 0) == 24033.45


class TestParseOffset:
    def test_atm(self):
        assert _parse_offset("ATM") == 0

    def test_atm_plus(self):
        assert _parse_offset("ATM+2") == 2

    def test_atm_minus(self):
        assert _parse_offset("ATM-1") == -1

    def test_otm_plus(self):
        assert _parse_offset("OTM+3") == 3

    def test_otm_minus(self):
        assert _parse_offset("OTM-2") == 2  # OTM always positive

    def test_itm_minus(self):
        assert _parse_offset("ITM-1") == -1

    def test_unknown(self):
        assert _parse_offset("FOOBAR") == 0


class TestSelectStrike:
    def test_atm_nifty(self):
        strike = select_strike(24015, _future_expiry(3), "CE", "ATM", "NIFTY")
        assert strike == 24000.0  # rounded to nearest 50

    def test_otm_call(self):
        strike = select_strike(24000, _future_expiry(3), "CE", "OTM+2", "NIFTY")
        assert strike == 24100.0  # ATM + 2*50

    def test_otm_put(self):
        strike = select_strike(24000, _future_expiry(3), "PE", "OTM+2", "NIFTY")
        assert strike == 23900.0  # ATM - 2*50


class TestGetATMStrike:
    def test_nifty(self):
        assert get_atm_strike(24030, "NIFTY") == 24050

    def test_banknifty(self):
        # 52050/100 = 520.5 → banker's rounding to 520 → 52000
        assert get_atm_strike(52050, "BANKNIFTY") == 52000


class TestGetStrikeRange:
    def test_count(self):
        strikes = get_strike_range(24000, "NIFTY", num_strikes=3)
        assert len(strikes) == 7  # 3 above + ATM + 3 below

    def test_centered(self):
        strikes = get_strike_range(24000, "NIFTY", num_strikes=2)
        assert strikes[2] == 24000  # middle element is ATM
        assert strikes[0] == 23900
        assert strikes[4] == 24100


# ===========================================================================
#  Tests — Options Chain
# ===========================================================================
class TestComputePCR:
    def test_balanced(self):
        chain = [OptionsChainRow(strike=24000, ce_oi=100000, pe_oi=100000)]
        assert compute_pcr(chain) == 1.0

    def test_bearish(self):
        chain = [OptionsChainRow(strike=24000, ce_oi=100000, pe_oi=150000)]
        assert compute_pcr(chain) == 1.5

    def test_zero_ce_oi(self):
        chain = [OptionsChainRow(strike=24000, ce_oi=0, pe_oi=100000)]
        assert compute_pcr(chain) == 0.0


class TestComputeMaxPain:
    def test_empty_chain(self):
        assert compute_max_pain([]) == 0.0

    def test_simple_chain(self):
        chain = _make_chain()
        mp = compute_max_pain(chain)
        assert mp in [row.strike for row in chain]

    def test_max_pain_near_balanced_oi(self):
        chain = [
            OptionsChainRow(strike=100, ce_oi=1000, pe_oi=0),
            OptionsChainRow(strike=110, ce_oi=500, pe_oi=500),
            OptionsChainRow(strike=120, ce_oi=0, pe_oi=1000),
        ]
        mp = compute_max_pain(chain)
        assert mp == 110  # most balanced


class TestOISupportResistance:
    def test_empty_chain(self):
        s, r = compute_oi_support_resistance([])
        assert s == [] and r == []

    def test_top_n(self):
        chain = _make_chain()
        support, resistance = compute_oi_support_resistance(chain, top_n=2)
        assert len(support) == 2
        assert len(resistance) == 2

    def test_support_is_high_pe_oi(self):
        chain = _make_chain()
        support, _ = compute_oi_support_resistance(chain, top_n=1)
        # 23800 has highest PE OI (120000)
        assert support[0] == 23800

    def test_resistance_is_high_ce_oi(self):
        chain = _make_chain()
        _, resistance = compute_oi_support_resistance(chain, top_n=1)
        # 24100 has highest CE OI (130000)
        assert resistance[0] == 24100


class TestDetectUnusualActivity:
    def test_no_unusual(self):
        chain = _make_chain()
        unusual = detect_unusual_activity(chain)
        assert unusual == []

    def test_high_volume_detected(self):
        chain = [
            OptionsChainRow(strike=24000, ce_oi=1000, pe_oi=1000, ce_volume=5000, pe_volume=500),
        ]
        unusual = detect_unusual_activity(chain, volume_oi_ratio=3.0)
        assert len(unusual) == 1
        assert unusual[0]["type"] == "CE"
        assert unusual[0]["ratio"] == 5.0


class TestAnalyzeChain:
    def test_empty(self):
        result = analyze_chain([])
        assert result.pcr == 0.0
        assert result.max_pain == 0.0

    def test_full_analysis(self):
        chain = _make_chain()
        result = analyze_chain(chain)
        assert result.pcr > 0
        assert result.max_pain > 0
        assert len(result.support) == 3
        assert len(result.resistance) == 3
        assert result.total_ce_oi > 0
        assert result.total_pe_oi > 0


# ===========================================================================
#  Tests — Strategy Selector
# ===========================================================================
class TestSelectStrategy:
    def test_trending_up_bullish_low_vix(self):
        assert select_strategy("trending_up", 12, "bullish") == "long_call"

    def test_trending_down_bearish_low_vix(self):
        assert select_strategy("trending_down", 10, "bearish") == "long_put"

    def test_ranging_neutral(self):
        assert select_strategy("ranging", 14, "neutral") == "short_strangle"

    def test_volatile_neutral_mid_vix(self):
        assert select_strategy("volatile", 22, "neutral") == "iron_condor"

    def test_volatile_neutral_high_vix(self):
        assert select_strategy("volatile", 35, "neutral") == "long_straddle"

    def test_hedge(self):
        assert select_strategy("any", 50, "hedge") == "protective_put"

    def test_no_match(self):
        assert select_strategy("ranging", 50, "bullish") is None


class TestGetStrategySpec:
    def test_known(self):
        spec = get_strategy_spec("iron_condor")
        assert spec is not None
        assert "legs" in spec

    def test_unknown(self):
        assert get_strategy_spec("nonexistent") is None


class TestGetStrategyLegs:
    def test_iron_condor_4_legs(self):
        legs = get_strategy_legs("iron_condor")
        assert len(legs) == 4

    def test_long_call_1_leg(self):
        legs = get_strategy_legs("long_call")
        assert len(legs) == 1

    def test_unknown_empty(self):
        assert get_strategy_legs("bad") == []


class TestCheckIVCondition:
    def test_no_condition_strategy(self):
        ok, reason = check_iv_condition("bull_call_spread", 80)
        assert ok is True

    def test_long_call_low_iv_passes(self):
        ok, reason = check_iv_condition("long_call", 20)
        assert ok is True

    def test_long_call_high_iv_fails(self):
        ok, reason = check_iv_condition("long_call", 40)
        assert ok is False
        assert "IV Rank" in reason

    def test_iron_condor_in_range(self):
        ok, reason = check_iv_condition("iron_condor", 45)
        assert ok is True

    def test_iron_condor_out_of_range(self):
        ok, reason = check_iv_condition("iron_condor", 70)
        assert ok is False

    def test_unknown_strategy(self):
        ok, reason = check_iv_condition("fake_strategy", 30)
        assert ok is False


class TestAllStrategiesExist:
    def test_strategy_specs_not_empty(self):
        assert len(STRATEGY_SPECS) >= 8


# ===========================================================================
#  Tests — Expiry Manager
# ===========================================================================
class TestComputeDTE:
    def test_future_date(self):
        dte = compute_dte(date.today() + timedelta(days=10))
        assert dte == 10

    def test_today(self):
        assert compute_dte(date.today()) == 0

    def test_past_date(self):
        assert compute_dte(date.today() - timedelta(days=5)) == 0

    def test_explicit_as_of(self):
        dte = compute_dte(date(2025, 7, 10), as_of=date(2025, 7, 1))
        assert dte == 9


class TestGetDTEBracket:
    def test_zero(self):
        assert get_dte_bracket(0) == "dte_0"

    def test_one(self):
        assert get_dte_bracket(1) == "dte_1_to_2"

    def test_five(self):
        assert get_dte_bracket(5) == "dte_3_to_7"

    def test_fifteen(self):
        assert get_dte_bracket(15) == "dte_gt_7"


class TestCanAddPosition:
    def test_high_dte(self):
        assert can_add_position(10) is True

    def test_mid_dte(self):
        assert can_add_position(5) is False

    def test_low_dte(self):
        assert can_add_position(1) is False

    def test_expiry_day(self):
        assert can_add_position(0) is False


class TestShouldCloseShort:
    def test_high_dte_no_close(self):
        assert should_close_short_options(10) is False

    def test_low_dte_close(self):
        assert should_close_short_options(1) is True

    def test_mid_dte_no_close(self):
        assert should_close_short_options(5) is False


class TestGetNextWeeklyExpiry:
    def test_nifty_thursday(self):
        # Use a known Monday
        monday = date(2025, 6, 16)  # Monday
        expiry = get_next_weekly_expiry("NIFTY", as_of=monday)
        assert expiry.weekday() == 3  # Thursday

    def test_banknifty_wednesday(self):
        monday = date(2025, 6, 16)
        expiry = get_next_weekly_expiry("BANKNIFTY", as_of=monday)
        assert expiry.weekday() == 2  # Wednesday

    def test_finnifty_tuesday(self):
        monday = date(2025, 6, 16)
        expiry = get_next_weekly_expiry("FINNIFTY", as_of=monday)
        assert expiry.weekday() == 1  # Tuesday

    def test_expiry_is_future(self):
        expiry = get_next_weekly_expiry("NIFTY", as_of=date(2025, 6, 19))  # Thursday
        assert expiry > date(2025, 6, 19)


class TestGetNextMonthlyExpiry:
    def test_returns_thursday(self):
        expiry = get_next_monthly_expiry(as_of=date(2025, 6, 1))
        assert expiry.weekday() == 3  # Thursday

    def test_is_last_thursday(self):
        expiry = get_next_monthly_expiry(as_of=date(2025, 6, 1))
        # It should be the last Thursday of June 2025: June 26
        assert expiry == date(2025, 6, 26)

    def test_past_this_month_goes_next(self):
        expiry = get_next_monthly_expiry(as_of=date(2025, 6, 27))
        assert expiry.month == 7  # next month
        assert expiry.weekday() == 3


# ===========================================================================
#  Tests — Futures Manager
# ===========================================================================
class TestIsEligible:
    def test_nifty(self):
        assert is_eligible("NIFTY") is True

    def test_reliance(self):
        assert is_eligible("RELIANCE") is True

    def test_unknown(self):
        assert is_eligible("RANDOMSTOCK") is False

    def test_case_insensitive(self):
        assert is_eligible("nifty") is True


class TestComputeFuturesSize:
    def test_basic_size(self):
        result = compute_futures_size(fo_capital=1_000_000, spot_price=24000, symbol="NIFTY")
        assert result["lots"] >= 0
        assert result["lot_size"] == 25
        assert "margin_required" in result
        assert "contract_value" in result

    def test_quantity_equals_lots_times_lot_size(self):
        result = compute_futures_size(fo_capital=1_000_000, spot_price=24000, symbol="NIFTY")
        assert result["quantity"] == result["lots"] * result["lot_size"]

    def test_zero_capital(self):
        result = compute_futures_size(fo_capital=0, spot_price=24000, symbol="NIFTY")
        assert result["lots"] == 0

    def test_max_lots_override(self):
        result = compute_futures_size(fo_capital=10_000_000, spot_price=24000, symbol="NIFTY", max_lots=1)
        assert result["lots"] <= 1


class TestShouldRollover:
    def test_far_expiry_no(self):
        assert should_rollover(date.today() + timedelta(days=15)) is False

    def test_close_expiry_yes(self):
        assert should_rollover(date.today() + timedelta(days=2)) is True

    def test_at_boundary(self):
        assert should_rollover(date.today() + timedelta(days=3)) is True

    def test_explicit_as_of(self):
        assert should_rollover(date(2025, 7, 10), as_of=date(2025, 7, 8)) is True


class TestComputeBasis:
    def test_contango(self):
        result = compute_basis(spot=24000, futures=24100)
        assert result["basis_absolute"] == 100
        assert result["is_contango"] is True
        assert result["basis_pct"] > 0

    def test_backwardation(self):
        result = compute_basis(spot=24000, futures=23900)
        assert result["basis_absolute"] == -100
        assert result["is_contango"] is False

    def test_zero_spot(self):
        result = compute_basis(spot=0, futures=100)
        assert result["basis_pct"] == 0

    def test_equal(self):
        result = compute_basis(spot=24000, futures=24000)
        assert result["basis_absolute"] == 0
        assert result["is_contango"] is True


# ===========================================================================
#  Tests — F&O Risk Manager
# ===========================================================================
class TestFoRiskVerdict:
    def test_approved(self):
        v = FoRiskVerdict(approved=True, reason="ok")
        assert v.approved is True
        assert v.alerts is None

    def test_rejected_with_alerts(self):
        v = FoRiskVerdict(approved=False, reason="fail", alerts=["a1"])
        assert v.approved is False
        assert len(v.alerts) == 1


class TestFoRiskManager:
    def test_approve_clean(self):
        rm = FoRiskManager()
        verdict = rm.validate_new_position(
            strategy_name="bull_call_spread",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            iv_rank=30,
            open_positions=[],
        )
        assert verdict.approved is True

    def test_reject_position_limit(self):
        rm = FoRiskManager(settings={"max_fo_positions": 2})
        positions = [_make_fo_position(), _make_fo_position()]
        verdict = rm.validate_new_position(
            strategy_name="long_call",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            open_positions=positions,
        )
        assert verdict.approved is False
        assert "position limit" in verdict.reason

    def test_reject_dte_too_close(self):
        rm = FoRiskManager()
        verdict = rm.validate_new_position(
            strategy_name="long_call",
            symbol="NIFTY",
            expiry=_future_expiry(1),  # 1 DTE
        )
        assert verdict.approved is False
        assert "DTE" in verdict.reason

    def test_reject_iv_condition(self):
        rm = FoRiskManager()
        verdict = rm.validate_new_position(
            strategy_name="long_call",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            iv_rank=50,  # long_call needs iv_rank < 30
        )
        assert verdict.approved is False
        assert "IV" in verdict.reason

    def test_reject_margin(self):
        mock_margin = MagicMock()
        mock_margin.check_margin.return_value = (False, "Insufficient margin")
        rm = FoRiskManager(margin_monitor=mock_margin)
        verdict = rm.validate_new_position(
            strategy_name="bull_call_spread",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            required_margin=100000,
        )
        assert verdict.approved is False
        assert "Margin" in verdict.reason

    def test_reject_overnight_limit(self):
        rm = FoRiskManager(settings={"max_overnight_positions": 1, "max_fo_positions": 10})
        positions = [_make_fo_position()]
        verdict = rm.validate_new_position(
            strategy_name="bull_call_spread",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            is_overnight=True,
            open_positions=positions,
        )
        assert verdict.approved is False
        assert "Overnight" in verdict.reason

    def test_reject_greeks_limits(self):
        # Create position with extreme greeks
        leg = OptionLeg(
            action=OptionAction.BUY, option_type=OptionType.CE,
            strike=24000, expiry=_future_expiry(14), lots=100,
            greeks=Greeks(delta=5.0, gamma=0.01, theta=-100, vega=500),
        )
        pos = _make_fo_position(legs=[leg])
        rm = FoRiskManager()
        verdict = rm.validate_new_position(
            strategy_name="bull_call_spread",
            symbol="NIFTY",
            expiry=_future_expiry(14),
            open_positions=[pos],
        )
        # Portfolio delta = 5.0 * 1(long) * 100 lots * 25 lot_size = 12500 — way over limit
        assert verdict.approved is False
        assert "Greeks" in verdict.reason or "Delta" in verdict.reason


class TestFoRiskManagerExpiryActions:
    def test_no_actions_far_expiry(self):
        rm = FoRiskManager()
        legs = [
            OptionLeg(
                action=OptionAction.SELL, option_type=OptionType.CE,
                strike=24200, expiry=_future_expiry(14),
            ),
        ]
        pos = _make_fo_position(legs=legs)
        actions = rm.check_expiry_actions([pos])
        assert actions == []

    def test_close_short_near_expiry(self):
        rm = FoRiskManager()
        legs = [
            OptionLeg(
                action=OptionAction.SELL, option_type=OptionType.CE,
                strike=24200, expiry=_future_expiry(1),  # 1 DTE
            ),
        ]
        pos = _make_fo_position(legs=legs)
        actions = rm.check_expiry_actions([pos])
        assert any(a["action"] == "close_short" for a in actions)

    def test_expiry_day_close_all(self):
        rm = FoRiskManager()
        legs = [
            OptionLeg(
                action=OptionAction.BUY, option_type=OptionType.PE,
                strike=23800, expiry=date.today(),  # expiry day
            ),
        ]
        pos = _make_fo_position(legs=legs)
        actions = rm.check_expiry_actions([pos])
        assert any(a["action"] == "close_expiry_day" for a in actions)


class TestFoRiskManagerStatus:
    def test_get_status(self):
        rm = FoRiskManager()
        pos = _make_fo_position()
        status = rm.get_status([pos])
        assert "open_positions" in status
        assert status["open_positions"] == 1
        assert "portfolio_greeks" in status
        assert "expiry_actions" in status


# ===========================================================================
#  Tests — Package __init__ exports
# ===========================================================================
class TestFoPackageExports:
    def test_select_strategy_importable(self):
        from backend.fo import select_strategy as ss
        assert callable(ss)

    def test_fo_risk_manager_importable(self):
        from backend.fo import FoRiskManager as FRM
        assert FRM is not None

    def test_compute_greeks_importable(self):
        from backend.fo import compute_greeks as cg
        assert callable(cg)

    def test_analyze_chain_importable(self):
        from backend.fo import analyze_chain as ac
        assert callable(ac)
