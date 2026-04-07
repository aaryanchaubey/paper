"""
Prompt template for social media sentiment synthesis.

Input:  aggregated social mentions from multiple sources
Output: JSON with combined sentiment, source breakdown, trending topics
"""


def build_social_sentiment_prompt(
    symbol: str,
    social_data: dict,
) -> tuple[str, str]:
    """
    Return (user_prompt, system_prompt) for social sentiment analysis.

    ``social_data`` should contain:
        mentions_count, sources,
        twitter: [{text, likes, retweets, timestamp}],
        reddit: [{title, score, comments, subreddit, timestamp}],
        stocktwits: [{message, sentiment_label, timestamp}],
        news: [{headline, source, timestamp}],
        trending_topics: [str]
    """
    system = (
        "You are a social media sentiment analyst for Indian equities (NSE). "
        "Synthesize social chatter from multiple sources into an actionable "
        "sentiment assessment.\n\n"
        "Return a JSON object with:\n"
        "- sentiment: 'bullish' | 'bearish' | 'neutral' | 'mixed'\n"
        "- score: float -1.0 (very bearish) to +1.0 (very bullish)\n"
        "- confidence: float 0.0-1.0 (based on volume and consistency)\n"
        "- source_breakdown: object with per-source sentiment "
        "{'twitter': 'bullish', 'reddit': 'neutral', ...}\n"
        "- trending_topics: array of 2-4 key themes being discussed\n"
        "- contrarian_signal: boolean — true if crowd sentiment is extreme "
        "(potential contrarian opportunity)\n"
        "- key_narratives: array of 1-3 dominant narratives driving sentiment\n"
        "- summary: 1-2 sentence synthesis\n\n"
        "Weight sources by relevance: financial Twitter > Reddit finance subs > "
        "StockTwits > general social. "
        "Return ONLY valid JSON. No markdown fences, no extra text."
    )

    sections: list[str] = []
    sections.append(f"Symbol: {symbol}")
    sections.append(
        f"Total Mentions: {social_data.get('mentions_count', 0)}"
    )
    sections.append(
        f"Sources: {', '.join(social_data.get('sources', []))}"
    )

    # Twitter
    tweets = social_data.get("twitter", [])
    if tweets:
        lines = []
        for t in tweets[:8]:
            lines.append(
                f"  \"{t.get('text', '')[:120]}\" "
                f"(♥{t.get('likes', 0)} 🔁{t.get('retweets', 0)})"
            )
        sections.append(f"TWITTER ({len(tweets)} mentions):\n" + "\n".join(lines))

    # Reddit
    reddit = social_data.get("reddit", [])
    if reddit:
        lines = []
        for r in reddit[:5]:
            lines.append(
                f"  r/{r.get('subreddit', '?')}: \"{r.get('title', '')[:100]}\" "
                f"(↑{r.get('score', 0)}, {r.get('comments', 0)} comments)"
            )
        sections.append(f"REDDIT ({len(reddit)} posts):\n" + "\n".join(lines))

    # StockTwits
    st = social_data.get("stocktwits", [])
    if st:
        lines = []
        for s in st[:5]:
            label = s.get("sentiment_label", "?")
            lines.append(
                f"  [{label}] \"{s.get('message', '')[:100]}\""
            )
        sections.append(f"STOCKTWITS ({len(st)} messages):\n" + "\n".join(lines))

    # News headlines
    news = social_data.get("news", [])
    if news:
        lines = []
        for n in news[:5]:
            lines.append(
                f"  [{n.get('source', '?')}] {n.get('headline', '')[:120]}"
            )
        sections.append(f"NEWS ({len(news)} articles):\n" + "\n".join(lines))

    # Trending
    trending = social_data.get("trending_topics", [])
    if trending:
        sections.append(f"Trending Topics: {', '.join(trending)}")

    context = "\n".join(sections)

    user = (
        f"Synthesize social media sentiment for {symbol}:\n\n"
        f"{context}\n\n"
        f"What is the crowd saying? Is there a clear consensus or mixed signals? "
        f"Any contrarian opportunities? Return your analysis as JSON."
    )

    return user, system
