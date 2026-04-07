"""
LiteLLM-backed LLM client.

Provides a unified interface to Claude, GPT, DeepSeek, Gemini, and Mistral
via the litellm library.  Provider and API key are loaded from the DB
settings table so users can switch from the UI without restarting.

Features:
- Automatic fallback chain when the primary provider fails
- Every call logged to the llm_logs table (tokens, cost, latency)
- Response caching via the pluggable cache factory
"""
import json
import logging
import time
from typing import Optional

from backend.llm.base import (
    BaseLLMClient,
    DailyBriefing,
    LLMResponse,
    SentimentResult,
    TradeReview,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Model map — litellm model strings for each supported provider
# ---------------------------------------------------------------------------
MODEL_MAP: dict[str, str] = {
    "claude":   "anthropic/claude-sonnet-4-20250514",
    "gpt":      "openai/gpt-4o",
    "deepseek": "deepseek/deepseek-chat",
    "gemini":   "gemini/gemini-2.0-flash",
    "mistral":  "mistral/mistral-large-latest",
    "litellm":  "anthropic/claude-sonnet-4-20250514",   # default when using a LiteLLM proxy key
}

FALLBACK_CHAIN: list[str] = ["claude", "gpt", "deepseek", "gemini"]


# ---------------------------------------------------------------------------
# Helpers — DB and cache access
# ---------------------------------------------------------------------------
async def _get_setting(key: str) -> Optional[str]:
    """Read a single setting from the DB. Returns None if missing."""
    from backend.db.factory import get_session_factory
    from backend.db.models import Setting
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Setting.value).where(Setting.key == key)
        )
        row = result.scalar_one_or_none()
        return row


async def _log_llm_call(
    provider: str,
    model: str,
    call_type: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    cost_usd: float,
    response_time_ms: int,
    success: bool,
    error_message: Optional[str] = None,
) -> None:
    """Insert a row into llm_logs for cost tracking."""
    from backend.db.factory import get_session_factory
    from backend.db.models import LLMLog

    factory = get_session_factory()
    async with factory() as session:
        log = LLMLog(
            provider=provider,
            model=model,
            call_type=call_type,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
            response_time_ms=response_time_ms,
            success=success,
            error_message=error_message,
        )
        session.add(log)
        await session.commit()


# ---------------------------------------------------------------------------
# LiteLLMClient
# ---------------------------------------------------------------------------
class LiteLLMClient(BaseLLMClient):
    """
    Universal LLM client.  Provider changes via DB settings.
    Supports: claude, gpt, deepseek, gemini, mistral, litellm (proxy).
    """

    async def _get_config(self) -> tuple[str, str, str]:
        """Load active provider, model string, and API key from DB."""
        provider = (await _get_setting("active_llm")) or "litellm"
        api_key = (await _get_setting("llm_api_key")) or ""

        # If the key is Fernet-encrypted, decrypt it
        if api_key and api_key.startswith("gAAAAAB"):
            try:
                from backend.security.encryption import get_encryption_service
                api_key = get_encryption_service().decrypt(api_key)
            except Exception:
                logger.warning("Failed to decrypt llm_api_key — using raw value")

        model = MODEL_MAP.get(provider, MODEL_MAP["litellm"])
        return provider, model, api_key

    # ------------------------------------------------------------------
    # Core completion
    # ------------------------------------------------------------------
    async def complete(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int = 2000,
        temperature: float = 0.3,
    ) -> LLMResponse:
        provider, model, api_key = await self._get_config()

        try:
            return await self._call_litellm(
                provider=provider,
                model=model,
                api_key=api_key,
                prompt=prompt,
                system=system,
                max_tokens=max_tokens,
                temperature=temperature,
                call_type="complete",
            )
        except Exception as exc:
            logger.warning(
                "Primary provider %s failed: %s — trying fallback chain",
                provider, exc,
            )
            return await self._fallback(
                prompt=prompt,
                system=system,
                max_tokens=max_tokens,
                temperature=temperature,
                failed_provider=provider,
                original_error=str(exc),
            )

    async def _call_litellm(
        self,
        *,
        provider: str,
        model: str,
        api_key: str,
        prompt: str,
        system: str,
        max_tokens: int,
        temperature: float,
        call_type: str,
    ) -> LLMResponse:
        import litellm
        from litellm import acompletion

        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        start = time.perf_counter()

        response = await acompletion(
            model=model,
            messages=messages,
            api_key=api_key if api_key else None,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        content = response.choices[0].message.content or ""
        usage = response.usage
        prompt_tokens = usage.prompt_tokens if usage else 0
        completion_tokens = usage.completion_tokens if usage else 0
        total_tokens = usage.total_tokens if usage else 0

        try:
            cost = litellm.completion_cost(response)
        except Exception:
            cost = 0.0

        # Log to DB (fire-and-forget style — don't block the response)
        try:
            await _log_llm_call(
                provider=provider,
                model=model,
                call_type=call_type,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_usd=cost,
                response_time_ms=elapsed_ms,
                success=True,
            )
        except Exception:
            logger.warning("Failed to log LLM call to DB", exc_info=True)

        return LLMResponse(
            content=content,
            provider=provider,
            model=model,
            tokens_used=total_tokens,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            response_time_ms=elapsed_ms,
        )

    # ------------------------------------------------------------------
    # Fallback
    # ------------------------------------------------------------------
    async def _fallback(
        self,
        prompt: str,
        system: str,
        max_tokens: int,
        temperature: float,
        failed_provider: str,
        original_error: str,
    ) -> LLMResponse:
        """Try each provider in the fallback chain until one succeeds."""
        for provider in FALLBACK_CHAIN:
            if provider == failed_provider:
                continue

            # Try to get a provider-specific key
            api_key = (await _get_setting(f"{provider}_api_key")) or ""
            if api_key and api_key.startswith("gAAAAAB"):
                try:
                    from backend.security.encryption import get_encryption_service
                    api_key = get_encryption_service().decrypt(api_key)
                except Exception:
                    pass

            if not api_key:
                continue

            model = MODEL_MAP.get(provider, MODEL_MAP["litellm"])
            try:
                resp = await self._call_litellm(
                    provider=f"{provider}(fallback)",
                    model=model,
                    api_key=api_key,
                    prompt=prompt,
                    system=system,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    call_type="complete(fallback)",
                )
                logger.info("Fallback succeeded with provider: %s", provider)
                return resp
            except Exception as exc:
                logger.warning("Fallback provider %s also failed: %s", provider, exc)
                continue

        # All providers exhausted — log the failure and raise
        await _log_llm_call(
            provider=failed_provider,
            model="",
            call_type="complete(all_failed)",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            cost_usd=0.0,
            response_time_ms=0,
            success=False,
            error_message=f"All providers failed. Original: {original_error}",
        )
        raise RuntimeError(
            f"All LLM providers failed. Primary ({failed_provider}): {original_error}"
        )

    # ------------------------------------------------------------------
    # Sentiment analysis
    # ------------------------------------------------------------------
    async def analyze_sentiment(
        self,
        symbol: str,
        news: list[str],
    ) -> SentimentResult:
        from backend.prompts.sentiment import build_sentiment_prompt

        prompt, system = build_sentiment_prompt(symbol, news)

        # Check cache first
        from backend.cache.factory import get_cache
        cache = get_cache()
        cache_key = f"llm:sentiment:{symbol}"
        cached = await cache.get(cache_key)
        if cached:
            return SentimentResult(**cached)

        response = await self.complete(prompt, system=system, max_tokens=300)

        try:
            data = json.loads(response.content)
            result = SentimentResult(symbol=symbol, **data)
        except (json.JSONDecodeError, Exception):
            result = SentimentResult(
                symbol=symbol,
                sentiment="neutral",
                score=0.0,
                confidence=0.3,
                summary=response.content[:500],
            )

        await cache.set(cache_key, result.model_dump(), ttl=7200)  # 2h cache
        return result

    # ------------------------------------------------------------------
    # Trade review
    # ------------------------------------------------------------------
    async def analyze_trade(self, trade: dict) -> TradeReview:
        from backend.prompts.trade_analysis import build_trade_review_prompt

        prompt, system = build_trade_review_prompt(trade)

        trade_id = trade.get("trade_id", "unknown")

        # Check cache
        from backend.cache.factory import get_cache
        cache = get_cache()
        cache_key = f"llm:trade_review:{trade_id}"
        cached = await cache.get(cache_key)
        if cached:
            return TradeReview(**cached)

        response = await self.complete(prompt, system=system, max_tokens=400)

        try:
            data = json.loads(response.content)
            result = TradeReview(trade_id=trade_id, **data)
        except (json.JSONDecodeError, Exception):
            result = TradeReview(
                trade_id=trade_id,
                verdict="AVERAGE",
                what_worked=response.content[:200],
            )

        await cache.set(cache_key, result.model_dump(), ttl=604800)  # 7d cache
        return result

    # ------------------------------------------------------------------
    # Daily briefing
    # ------------------------------------------------------------------
    async def generate_briefing(self, market_data: dict) -> DailyBriefing:
        from backend.prompts.market_summary import build_briefing_prompt

        prompt, system = build_briefing_prompt(market_data)

        # Check cache (1 per day)
        from datetime import date
        from backend.cache.factory import get_cache
        cache = get_cache()
        cache_key = f"llm:briefing:{date.today().isoformat()}"
        cached = await cache.get(cache_key)
        if cached:
            return DailyBriefing(**cached)

        response = await self.complete(prompt, system=system, max_tokens=500)

        try:
            data = json.loads(response.content)
            result = DailyBriefing(date=date.today().isoformat(), **data)
        except (json.JSONDecodeError, Exception):
            result = DailyBriefing(
                date=date.today().isoformat(),
                mood="neutral",
                summary=response.content[:500],
            )

        await cache.set(cache_key, result.model_dump(), ttl=86400)  # 24h cache
        return result
