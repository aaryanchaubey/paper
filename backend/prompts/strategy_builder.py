"""
Prompt template for natural language strategy builder.

Input:  user's natural language strategy description
Output: JSON with strategy parameters that map to the platform's strategy config
"""


def build_strategy_builder_prompt(
    description: str,
    available_strategies: list[dict],
    available_indicators: list[str],
) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for NL strategy building.

    ``available_strategies``: [{name, params_schema}]
    ``available_indicators``: ["SMA", "EMA", "RSI", "ATR", "VWAP", ...]
    """
    # Build strategy templates section
    strat_lines = []
    for s in available_strategies:
        params = s.get("params_schema", {})
        param_desc = ", ".join(f"{k}: {v}" for k, v in params.items())
        strat_lines.append(f"  {s['name']}: {param_desc}")
    strat_block = "\n".join(strat_lines) if strat_lines else "  No strategies available"

    indicator_block = ", ".join(available_indicators) if available_indicators else "None"

    system = (
        "You are a strategy configuration assistant for an intraday algo trading "
        "platform on Indian equities (NSE). The user describes a strategy in "
        "natural language, and you translate it into the platform's configuration.\n\n"
        "AVAILABLE STRATEGY TEMPLATES:\n"
        f"{strat_block}\n\n"
        f"AVAILABLE INDICATORS: {indicator_block}\n\n"
        "The platform supports these strategy types:\n"
        "- ORB (Opening Range Breakout): Trades breakouts of the first N-minute range\n"
        "- VWAP: Trades based on VWAP crossovers and mean reversion\n"
        "- Momentum: Trades based on RSI, volume surges, and price momentum\n\n"
        "Return a JSON object with:\n"
        "- strategy_type: which base strategy to use ('ORB' | 'VWAP' | 'Momentum')\n"
        "- params: object with parameter overrides (only include changed params)\n"
        "- entry_conditions: human-readable description of entry logic\n"
        "- exit_conditions: human-readable description of exit logic\n"
        "- risk_params: {stop_loss_pct, target_pct, max_positions}\n"
        "- feasibility: 'high' | 'medium' | 'low'\n"
        "- feasibility_notes: string explaining any concerns or limitations\n"
        "- name_suggestion: short name for this strategy variant\n\n"
        "If the user's description doesn't map to any available strategy, "
        "set feasibility to 'low' and explain why in feasibility_notes.\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    user = (
        f"Create a trading strategy from this description:\n\n"
        f"\"{description}\"\n\n"
        f"Map this to the platform's available strategy templates and parameters. "
        f"Return the configuration as JSON."
    )

    return user, system
