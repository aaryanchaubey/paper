"""
Unit tests for the Intelligence Pipeline (POC 01).

All tests are offline-safe — external APIs (NSE, Reddit, RSS, yfinance)
are mocked throughout.

Run with:
    pytest tests/test_intelligence.py -v
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ===========================================================================
# IntelligenceScore Model
# ===========================================================================
class TestIntelligenceScore:
    def test_default_score_is_neutral(self):
        from backend.intelligence.models import IntelligenceScore
        s = IntelligenceScore(symbol="RELIANCE")
        assert s.score == 50.0
        assert s.direction == "neutral"

    def test_compute_composite_bullish(self):
        from backend.intelligence.models import IntelligenceScore
        s = IntelligenceScore(
            symbol="TCS",
            news_score=80, reddit_score=75, insider_score=85,
            fii_sector_score=70, global_score=72, technical_score=78,
            sources_hit=4,
        )
        s.compute_composite()
        assert s.score > 65
        assert s.direction == "bullish"
        assert s.confidence > 0.5

    def test_compute_composite_bearish(self):
        from backend.intelligence.models import IntelligenceScore
        s = IntelligenceScore(
            symbol="YESBANK",
            news_score=15, reddit_score=20, insider_score=10,
            fii_sector_score=25, global_score=30, technical_score=18,
        )
        s.compute_composite()
        assert s.score < 35
        assert s.direction == "bearish"

    def test_is_watchlist_threshold(self):
        from backend.intelligence.models import IntelligenceScore
        above = IntelligenceScore(symbol="A", score=61)
        below = IntelligenceScore(symbol="B", score=59)
        assert above.is_watchlist is True
        assert below.is_watchlist is False

    def test_is_priority_threshold(self):
        from backend.intelligence.models import IntelligenceScore
        above = IntelligenceScore(symbol="A", score=76)
        below = IntelligenceScore(symbol="B", score=74)
        assert above.is_priority is True
        assert below.is_priority is False

    def test_is_avoid_threshold(self):
        from backend.intelligence.models import IntelligenceScore
        below = IntelligenceScore(symbol="A", score=29)
        above = IntelligenceScore(symbol="B", score=31)
        assert below.is_avoid is True
        assert above.is_avoid is False

    def test_to_dict_and_from_dict_roundtrip(self):
        from backend.intelligence.models import IntelligenceScore
        original = IntelligenceScore(
            symbol="INFY", score=72.5, direction="bullish",
            confidence=0.8, catalysts=["positive_news"],
            sources_hit=3, news_score=80,
        )
        d = original.to_dict()
        restored = IntelligenceScore.from_dict(d)
        assert restored.symbol == "INFY"
        assert restored.score == 72.5
        assert restored.catalysts == ["positive_news"]

    def test_weights_sum_to_one(self):
        from backend.intelligence.models import SCORE_WEIGHTS
        assert abs(sum(SCORE_WEIGHTS.values()) - 1.0) < 0.001


# ===========================================================================
# InsiderDeal Model
# ===========================================================================
class TestInsiderDeal:
    def test_promoter_buy_high_value(self):
        from backend.intelligence.models import InsiderDeal
        deal = InsiderDeal(
            symbol="HDFC", client_name="Promoter Trust",
            quantity=100000, trade_price=1500, deal_type="B",
            value_cr=15.0, is_promoter=True,
        )
        assert deal.signal_score == 90.0

    def test_promoter_sell_high_value(self):
        from backend.intelligence.models import InsiderDeal
        deal = InsiderDeal(
            symbol="HDFC", client_name="Promoter Trust",
            quantity=500000, trade_price=1500, deal_type="S",
            value_cr=75.0, is_promoter=True,
        )
        assert deal.signal_score == -80.0

    def test_institutional_buy(self):
        from backend.intelligence.models import InsiderDeal
        deal = InsiderDeal(
            symbol="INFY", client_name="Goldman Sachs",
            quantity=1000000, trade_price=1800, deal_type="B",
            value_cr=180.0, is_promoter=False,
        )
        assert deal.signal_score == 60.0


# ===========================================================================
# FIIDIISnapshot Model
# ===========================================================================
class TestFIIDIISnapshot:
    def test_bullish_regime(self):
        from backend.intelligence.models import FIIDIISnapshot
        snap = FIIDIISnapshot(date="2025-01-15", fii_net_cash=3000)
        assert snap.regime_signal == "institutional_buying"

    def test_bearish_regime(self):
        from backend.intelligence.models import FIIDIISnapshot
        snap = FIIDIISnapshot(date="2025-01-15", fii_net_cash=-2500)
        assert snap.regime_signal == "institutional_selling"

    def test_neutral_regime(self):
        from backend.intelligence.models import FIIDIISnapshot
        snap = FIIDIISnapshot(date="2025-01-15", fii_net_cash=500)
        assert snap.regime_signal == "neutral"


# ===========================================================================
# NewsItem Model
# ===========================================================================
class TestNewsItem:
    def test_to_dict_roundtrip(self):
        from backend.intelligence.models import NewsItem
        item = NewsItem(
            headline="TCS Q3 results beat estimates",
            body_snippet="TCS reported strong...",
            published_at=datetime(2025, 1, 15, 10, 0, tzinfo=timezone.utc),
            source="ET Markets",
            tickers=["TCS"],
            sentiment=0.7,
            catalyst_type="earnings",
        )
        d = item.to_dict()
        restored = NewsItem.from_dict(d)
        assert restored.headline == "TCS Q3 results beat estimates"
        assert restored.tickers == ["TCS"]
        assert restored.catalyst_type == "earnings"


# ===========================================================================
# News Fetcher — Ticker Extraction
# ===========================================================================
class TestTickerExtraction:
    def test_extract_basic_tickers(self):
        from backend.intelligence.news_fetcher import extract_tickers
        text = "RELIANCE and TCS posted strong results today"
        tickers = extract_tickers(text)
        assert "RELIANCE" in tickers
        assert "TCS" in tickers

    def test_filters_common_words(self):
        from backend.intelligence.news_fetcher import extract_tickers
        text = "THE STOCK PRICE WILL SHARE INDIA NEWS TODAY"
        tickers = extract_tickers(text)
        # All common words should be filtered
        assert "THE" not in tickers
        assert "STOCK" not in tickers
        assert "PRICE" not in tickers
        assert "INDIA" not in tickers

    def test_empty_text_returns_empty(self):
        from backend.intelligence.news_fetcher import extract_tickers
        assert extract_tickers("") == []
        assert extract_tickers("no tickers here") == []

    def test_deduplicates_tickers(self):
        from backend.intelligence.news_fetcher import extract_tickers
        text = "INFY beat estimates. INFY stock surges. Buy INFY."
        tickers = extract_tickers(text)
        assert tickers.count("INFY") == 1


# ===========================================================================
# News Fetcher — Catalyst Classification
# ===========================================================================
class TestCatalystClassification:
    def test_earnings_catalyst(self):
        from backend.intelligence.news_fetcher import _classify_catalyst
        assert _classify_catalyst("TCS Q3 results beat estimates") == "earnings"

    def test_merger_catalyst(self):
        from backend.intelligence.news_fetcher import _classify_catalyst
        assert _classify_catalyst("HDFC merger with HDFC Bank approved") == "merger"

    def test_regulatory_catalyst(self):
        from backend.intelligence.news_fetcher import _classify_catalyst
        assert _classify_catalyst("RBI hikes repo rate by 25bps") == "regulatory"

    def test_macro_catalyst(self):
        from backend.intelligence.news_fetcher import _classify_catalyst
        assert _classify_catalyst("India GDP growth at 7.2%") == "macro"

    def test_generic_catalyst(self):
        from backend.intelligence.news_fetcher import _classify_catalyst
        assert _classify_catalyst("Markets open flat today") == "generic"


# ===========================================================================
# News Fetcher — Sentiment
# ===========================================================================
class TestSentiment:
    def test_positive_sentiment(self):
        from backend.intelligence.news_fetcher import _compute_sentiment
        score = _compute_sentiment("Strong earnings beat, stock surges on great results")
        assert score > 0

    def test_negative_sentiment(self):
        from backend.intelligence.news_fetcher import _compute_sentiment
        score = _compute_sentiment("Stock crashes on terrible losses, fraud detected")
        assert score < 0

    def test_neutral_returns_near_zero(self):
        from backend.intelligence.news_fetcher import _compute_sentiment
        score = _compute_sentiment("The company held its AGM today")
        assert -0.5 < score < 0.5


# ===========================================================================
# News Fetcher — Dedup Hash
# ===========================================================================
class TestDedupHash:
    def test_same_headline_same_hash(self):
        from backend.intelligence.news_fetcher import _headline_hash
        h1 = _headline_hash("TCS Q3 Results Beat Estimates")
        h2 = _headline_hash("TCS Q3 Results Beat Estimates")
        assert h1 == h2

    def test_whitespace_normalized(self):
        from backend.intelligence.news_fetcher import _headline_hash
        h1 = _headline_hash("TCS  Q3   Results")
        h2 = _headline_hash("TCS Q3 Results")
        assert h1 == h2

    def test_case_insensitive(self):
        from backend.intelligence.news_fetcher import _headline_hash
        h1 = _headline_hash("TCS Results")
        h2 = _headline_hash("tcs results")
        assert h1 == h2


# ===========================================================================
# News Fetcher — get_news_score
# ===========================================================================
class TestNewsScore:
    @pytest.mark.asyncio
    async def test_no_news_returns_neutral(self):
        from backend.intelligence.news_fetcher import NewsFetcher
        fetcher = NewsFetcher()
        with patch.object(fetcher, "get_news_for_symbol", new_callable=AsyncMock, return_value=[]):
            score = await fetcher.get_news_score("UNKNOWN")
            assert score == 50.0

    @pytest.mark.asyncio
    async def test_positive_news_above_50(self):
        from backend.intelligence.news_fetcher import NewsFetcher
        from backend.intelligence.models import NewsItem

        fetcher = NewsFetcher()
        positive_item = NewsItem(
            headline="Strong earnings beat",
            body_snippet="Revenue up 30%",
            published_at=datetime.now(timezone.utc),
            source="ET",
            sentiment=0.8,
            catalyst_type="earnings",
        )
        with patch.object(fetcher, "get_news_for_symbol", new_callable=AsyncMock, return_value=[positive_item]):
            score = await fetcher.get_news_score("TCS")
            assert score > 50


# ===========================================================================
# Reddit Fetcher — Urgency Score
# ===========================================================================
class TestUrgencyScore:
    def test_urgency_keywords(self):
        from backend.intelligence.reddit_fetcher import _urgency_score
        assert _urgency_score("BUY NOW! Moon rocket!") > 0.5

    def test_no_urgency(self):
        from backend.intelligence.reddit_fetcher import _urgency_score
        assert _urgency_score("Interesting fundamental analysis of company") == 0.0


# ===========================================================================
# Reddit Fetcher — Score
# ===========================================================================
class TestRedditScore:
    @pytest.mark.asyncio
    async def test_no_mentions_returns_neutral(self):
        from backend.intelligence.reddit_fetcher import RedditFetcher
        fetcher = RedditFetcher()
        with patch.object(fetcher, "get_mentions_for_symbol", new_callable=AsyncMock, return_value=[]):
            score = await fetcher.get_reddit_score("UNKNOWN")
            assert score == 50.0


# ===========================================================================
# Insider Fetcher — Score
# ===========================================================================
class TestInsiderScore:
    @pytest.mark.asyncio
    async def test_no_deals_returns_neutral(self):
        from backend.intelligence.insider_fetcher import InsiderFetcher
        fetcher = InsiderFetcher()
        with patch.object(fetcher, "get_deals_for_symbol", new_callable=AsyncMock, return_value=[]):
            score = await fetcher.get_insider_score("UNKNOWN")
            assert score == 50.0

    @pytest.mark.asyncio
    async def test_promoter_buy_above_neutral(self):
        from backend.intelligence.insider_fetcher import InsiderFetcher
        from backend.intelligence.models import InsiderDeal

        fetcher = InsiderFetcher()
        deal = InsiderDeal(
            symbol="HDFC", client_name="Promoter Trust",
            quantity=100000, trade_price=1500, deal_type="B",
            value_cr=15.0, is_promoter=True,
        )
        with patch.object(fetcher, "get_deals_for_symbol", new_callable=AsyncMock, return_value=[deal]):
            score = await fetcher.get_insider_score("HDFC")
            assert score > 50


# ===========================================================================
# FII Fetcher — Score
# ===========================================================================
class TestFIIScore:
    @pytest.mark.asyncio
    async def test_bullish_fii_high_score(self):
        from backend.intelligence.fii_fetcher import FIIFetcher
        from backend.intelligence.models import FIIDIISnapshot

        fetcher = FIIFetcher()
        snapshot = FIIDIISnapshot(date="2025-01-15", fii_net_cash=3000)
        with patch.object(fetcher, "fetch", new_callable=AsyncMock, return_value=snapshot):
            score = await fetcher.get_fii_score()
            assert score > 70

    @pytest.mark.asyncio
    async def test_bearish_fii_low_score(self):
        from backend.intelligence.fii_fetcher import FIIFetcher
        from backend.intelligence.models import FIIDIISnapshot

        fetcher = FIIFetcher()
        snapshot = FIIDIISnapshot(date="2025-01-15", fii_net_cash=-3000)
        with patch.object(fetcher, "fetch", new_callable=AsyncMock, return_value=snapshot):
            score = await fetcher.get_fii_score()
            assert score < 30


# ===========================================================================
# Global Markets — Risk Signal
# ===========================================================================
class TestGlobalRiskSignal:
    def test_risk_off_high_vix(self):
        from backend.intelligence.global_markets import GlobalMarketsFetcher
        signal = GlobalMarketsFetcher._compute_risk_signal({"vix_us": 30, "vix_india": 25})
        assert signal == "risk_off"

    def test_risk_on_low_vix(self):
        from backend.intelligence.global_markets import GlobalMarketsFetcher
        signal = GlobalMarketsFetcher._compute_risk_signal({"vix_us": 12, "vix_india": 11})
        assert signal == "risk_on"

    def test_neutral_moderate_vix(self):
        from backend.intelligence.global_markets import GlobalMarketsFetcher
        signal = GlobalMarketsFetcher._compute_risk_signal({"vix_us": 18, "vix_india": 16})
        assert signal == "neutral"


# ===========================================================================
# Global Markets — Score
# ===========================================================================
class TestGlobalScore:
    @pytest.mark.asyncio
    async def test_risk_on_high_score(self):
        from backend.intelligence.global_markets import GlobalMarketsFetcher
        from backend.intelligence.models import GlobalSnapshot

        fetcher = GlobalMarketsFetcher()
        snap = GlobalSnapshot(global_risk_signal="risk_on")
        with patch.object(fetcher, "fetch", new_callable=AsyncMock, return_value=snap):
            score = await fetcher.get_global_score()
            assert score > 70

    @pytest.mark.asyncio
    async def test_risk_off_low_score(self):
        from backend.intelligence.global_markets import GlobalMarketsFetcher
        from backend.intelligence.models import GlobalSnapshot

        fetcher = GlobalMarketsFetcher()
        snap = GlobalSnapshot(global_risk_signal="risk_off")
        with patch.object(fetcher, "fetch", new_callable=AsyncMock, return_value=snap):
            score = await fetcher.get_global_score()
            assert score < 30


# ===========================================================================
# Corp Announcements — Classification
# ===========================================================================
class TestCorpClassification:
    def test_earnings(self):
        from backend.intelligence.corp_announcements import _classify_announcement
        ann_type, llm = _classify_announcement("Financial Results for Q3 FY2025")
        assert ann_type == "earnings"
        assert llm is True

    def test_dividend(self):
        from backend.intelligence.corp_announcements import _classify_announcement
        ann_type, llm = _classify_announcement("Interim Dividend of Rs 5 per share")
        assert ann_type == "dividend"
        assert llm is False

    def test_merger(self):
        from backend.intelligence.corp_announcements import _classify_announcement
        ann_type, llm = _classify_announcement("Scheme of Arrangement for Merger")
        assert ann_type == "merger"
        assert llm is True

    def test_other_not_actionable(self):
        from backend.intelligence.corp_announcements import _classify_announcement
        ann_type, _ = _classify_announcement("Compliance Officer Appointment")
        assert ann_type == "other"


# ===========================================================================
# LLM Analyst — Budget Tracking
# ===========================================================================
class TestLLMBudget:
    @pytest.mark.asyncio
    async def test_initial_budget_allows_calls(self):
        from backend.intelligence.llm_analyst import LLMAnalyst
        analyst = LLMAnalyst()
        # Fresh cache → no calls used → should allow
        assert await analyst.can_call() is True

    @pytest.mark.asyncio
    async def test_parse_response_valid_json(self):
        from backend.intelligence.llm_analyst import LLMAnalyst
        result = LLMAnalyst._parse_response('[{"symbol":"TCS","direction":"buy"}]')
        assert len(result) == 1
        assert result[0]["symbol"] == "TCS"

    @pytest.mark.asyncio
    async def test_parse_response_markdown_wrapped(self):
        from backend.intelligence.llm_analyst import LLMAnalyst
        result = LLMAnalyst._parse_response('```json\n[{"symbol":"INFY"}]\n```')
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_response_invalid_json(self):
        from backend.intelligence.llm_analyst import LLMAnalyst
        result = LLMAnalyst._parse_response("not json at all")
        assert result == []


# ===========================================================================
# Intel Aggregator — compute_score
# ===========================================================================
class TestAggregatorComputeScore:
    @pytest.mark.asyncio
    async def test_compute_score_all_neutral(self):
        """When all sub-scores are neutral (50), composite should be ~50."""
        from backend.intelligence.intel_aggregator import IntelAggregator

        agg = IntelAggregator()
        # Mock all sub-score methods to return 50
        with (
            patch.object(agg.news, "get_news_score", new_callable=AsyncMock, return_value=50.0),
            patch.object(agg.reddit, "get_reddit_score", new_callable=AsyncMock, return_value=50.0),
            patch.object(agg.insider, "get_insider_score", new_callable=AsyncMock, return_value=50.0),
            patch.object(agg.fii, "get_fii_score", new_callable=AsyncMock, return_value=50.0),
            patch.object(agg.global_markets, "get_global_score", new_callable=AsyncMock, return_value=50.0),
        ):
            score = await agg._compute_score("TEST")
            assert 49 <= score.score <= 51
            assert score.direction == "neutral"

    @pytest.mark.asyncio
    async def test_compute_score_all_bullish(self):
        """When all sub-scores are high, composite should be bullish."""
        from backend.intelligence.intel_aggregator import IntelAggregator

        agg = IntelAggregator()
        with (
            patch.object(agg.news, "get_news_score", new_callable=AsyncMock, return_value=85.0),
            patch.object(agg.reddit, "get_reddit_score", new_callable=AsyncMock, return_value=80.0),
            patch.object(agg.insider, "get_insider_score", new_callable=AsyncMock, return_value=90.0),
            patch.object(agg.fii, "get_fii_score", new_callable=AsyncMock, return_value=78.0),
            patch.object(agg.global_markets, "get_global_score", new_callable=AsyncMock, return_value=78.0),
        ):
            score = await agg._compute_score("BULL")
            assert score.score > 65
            assert score.direction == "bullish"
            assert "positive_news" in score.catalysts
            assert "insider_buying" in score.catalysts

    @pytest.mark.asyncio
    async def test_compute_score_catalysts_generated(self):
        """Catalysts list should reflect which sub-scores are extreme."""
        from backend.intelligence.intel_aggregator import IntelAggregator

        agg = IntelAggregator()
        with (
            patch.object(agg.news, "get_news_score", new_callable=AsyncMock, return_value=20.0),
            patch.object(agg.reddit, "get_reddit_score", new_callable=AsyncMock, return_value=50.0),
            patch.object(agg.insider, "get_insider_score", new_callable=AsyncMock, return_value=15.0),
            patch.object(agg.fii, "get_fii_score", new_callable=AsyncMock, return_value=80.0),
            patch.object(agg.global_markets, "get_global_score", new_callable=AsyncMock, return_value=50.0),
        ):
            score = await agg._compute_score("MIXED")
            assert "negative_news" in score.catalysts
            assert "insider_selling" in score.catalysts
            assert "fii_buying" in score.catalysts


# ===========================================================================
# Intel Aggregator — Public API
# ===========================================================================
class TestAggregatorPublicAPI:
    @pytest.mark.asyncio
    async def test_get_intel_returns_score(self):
        from backend.intelligence.intel_aggregator import IntelAggregator
        from backend.intelligence.models import IntelligenceScore

        agg = IntelAggregator()
        mock_score = IntelligenceScore(symbol="RELIANCE", score=72)
        with patch.object(agg, "_compute_score", new_callable=AsyncMock, return_value=mock_score):
            result = await agg.get_intel("RELIANCE")
            assert result.symbol == "RELIANCE"
            assert result.score == 72

    @pytest.mark.asyncio
    async def test_get_priority_symbols(self):
        from backend.intelligence.intel_aggregator import IntelAggregator
        from backend.intelligence.models import IntelligenceScore

        agg = IntelAggregator()
        watchlist = [
            IntelligenceScore(symbol="A", score=80),
            IntelligenceScore(symbol="B", score=65),
            IntelligenceScore(symbol="C", score=90),
        ]
        with patch.object(agg, "get_watchlist_today", new_callable=AsyncMock, return_value=watchlist):
            priority = await agg.get_priority_symbols()
            assert "A" in priority
            assert "C" in priority
            assert "B" not in priority  # 65 < 75 threshold
