"""
Prompt template for AI interpretation of backtest results.

Input:  backtest metrics (returns, drawdown, Sharpe, trade stats)
Output: JSON with overfitting assessment, strengths, weaknesses, suggestions, verdict
"""


def build_backtest_review_prompt(results: dict) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for backtest interpretation.

    ``results`` should contain:
        strategy_name, period_start, period_end, initial_capital,
        final_capital, total_return_pct, annualized_return_pct,
        total_trades, win_rate, profit_factor,
        max_drawdown_pct, max_drawdown_duration_days,
        sharpe_ratio, sortino_ratio, calmar_ratio,
        avg_winner_pct, avg_loser_pct, largest_win_pct, largest_loss_pct,
        avg_trades_per_day,
        monthly_returns [{month, return_pct, trades}],
        winning_months, losing_months,
        params (strategy parameters used)
    """
    system = (
        "You are a quantitative backtesting analyst. Evaluate a strategy backtest "
        "and provide honest, critical assessment. Your primary goal is to detect "
        "potential overfitting and unrealistic expectations.\n\n"
        "OVERFITTING RED FLAGS:\n"
        "- Win rate > 80% with few trades (< 50)\n"
        "- Sharpe ratio > 3.0 over extended periods\n"
        "- Very few losing months (< 10%)\n"
        "- High sensitivity to parameter values\n"
        "- Returns too consistent (real markets have variance)\n"
        "- No losing streaks (real trading always has them)\n\n"
        "Return a JSON object with:\n"
        "- overfitting_risk: 'low' | 'medium' | 'high'\n"
        "- overfitting_reasons: array of specific reasons (empty if low risk)\n"
        "- strengths: array of 2-3 positive aspects\n"
        "- weaknesses: array of 2-3 concerns\n"
        "- improvement_suggestions: array of 2-4 specific suggestions "
        "(parameter changes, filters, market condition filters)\n"
        "- regime_analysis: how the strategy likely performs across different "
        "market conditions (trending vs range-bound vs volatile)\n"
        "- verdict: 'DEPLOY' | 'OPTIMIZE' | 'REVIEW' | 'REJECT'\n"
        "- summary: 2-3 sentence executive assessment\n\n"
        "Be critical. It's better to flag a good strategy as 'REVIEW' than to "
        "let an overfitted strategy through as 'DEPLOY'. "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []

    name = results.get("strategy_name", "unknown")
    sections.append(f"Strategy: {name}")
    sections.append(
        f"Period: {results.get('period_start', '?')} to "
        f"{results.get('period_end', '?')}"
    )
    sections.append(
        f"Capital: Rs.{results.get('initial_capital', 0):,.0f} → "
        f"Rs.{results.get('final_capital', 0):,.0f}"
    )

    # Parameters
    params = results.get("params", {})
    if params:
        lines = [f"  {k}: {v}" for k, v in params.items()]
        sections.append("Parameters:\n" + "\n".join(lines))

    # Returns
    sections.append(
        f"Total Return: {results.get('total_return_pct', 0):+.2f}%"
    )
    sections.append(
        f"Annualized Return: {results.get('annualized_return_pct', 0):+.2f}%"
    )

    # Trade stats
    sections.append(
        f"Total Trades: {results.get('total_trades', 0)}"
    )
    sections.append(f"Win Rate: {results.get('win_rate', 0):.1f}%")
    sections.append(
        f"Profit Factor: {results.get('profit_factor', 0):.2f}"
    )
    sections.append(
        f"Avg Winner: {results.get('avg_winner_pct', 0):+.2f}% | "
        f"Avg Loser: {results.get('avg_loser_pct', 0):.2f}%"
    )
    sections.append(
        f"Largest Win: {results.get('largest_win_pct', 0):+.2f}% | "
        f"Largest Loss: {results.get('largest_loss_pct', 0):.2f}%"
    )
    sections.append(
        f"Avg Trades/Day: {results.get('avg_trades_per_day', 0):.1f}"
    )

    # Risk metrics
    sections.append(
        f"Max Drawdown: {results.get('max_drawdown_pct', 0):.2f}% "
        f"(lasted {results.get('max_drawdown_duration_days', 0)} days)"
    )
    sections.append(f"Sharpe Ratio: {results.get('sharpe_ratio', 0):.2f}")
    sections.append(f"Sortino Ratio: {results.get('sortino_ratio', 0):.2f}")
    sections.append(f"Calmar Ratio: {results.get('calmar_ratio', 0):.2f}")

    # Monthly breakdown
    monthly = results.get("monthly_returns", [])
    if monthly:
        lines = []
        for m in monthly:
            lines.append(
                f"  {m.get('month', '?')}: "
                f"{m.get('return_pct', 0):+.2f}% "
                f"({m.get('trades', 0)} trades)"
            )
        sections.append("Monthly Returns:\n" + "\n".join(lines))

    w_months = results.get("winning_months", 0)
    l_months = results.get("losing_months", 0)
    if w_months or l_months:
        sections.append(
            f"Winning Months: {w_months} | Losing Months: {l_months}"
        )

    context = "\n".join(sections)

    user = (
        f"Critically evaluate this backtest for the {name} strategy:\n\n"
        f"{context}\n\n"
        f"Is this strategy likely to perform in live trading? "
        f"Is there evidence of overfitting? What are the biggest risks? "
        f"Return your assessment as JSON."
    )

    return user, system
