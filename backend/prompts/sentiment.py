"""
Prompt template for market sentiment analysis.

Input:  stock symbol + list of news headlines/snippets
Output: JSON with sentiment, score, confidence, key_factors, summary
"""


def build_sentiment_prompt(symbol: str, news: list[str]) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for sentiment analysis.

    The system prompt sets the role and output format.
    The user prompt contains the actual data to analyze.
    """
    system = (
        "You are a quantitative market analyst specializing in Indian equities (NSE). "
        "Analyze the provided news and return a JSON object with exactly these fields:\n"
        "- sentiment: one of 'bullish', 'bearish', or 'neutral'\n"
        "- score: float from -1.0 (very bearish) to +1.0 (very bullish)\n"
        "- confidence: float from 0.0 to 1.0 indicating how confident you are\n"
        "- key_factors: array of 2-4 short strings explaining the main drivers\n"
        "- summary: one sentence summarizing the outlook\n\n"
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    news_block = "\n".join(f"- {item}" for item in news) if news else "- No recent news available"

    user = (
        f"Analyze the market sentiment for {symbol} (NSE) based on these recent headlines:\n\n"
        f"{news_block}\n\n"
        f"Consider: sector trends, institutional activity, earnings expectations, "
        f"macro factors affecting this stock. Return your analysis as JSON."
    )

    return user, system
