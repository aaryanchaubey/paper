# AGENT 1 — LLM & AI SPECIALIST
## Implementation Guide

**Assigned To**: Claude Instance 1
**Stack**: Python 3.12, LiteLLM, FastAPI routes
**Owns**: backend/llm/, backend/prompts/, backend/analysis/

---

## Mission
Build the entire LLM layer — a pluggable, provider-agnostic AI engine that powers:
- Market sentiment analysis
- Trade post-analysis and insights
- Strategy parameter optimization suggestions
- Daily market briefing generation
- Natural language Q&A about portfolio

---

## LiteLLM — The Core Gateway

LiteLLM gives ONE unified interface to ALL LLM providers.
Same code works for Claude, GPT-5, DeepSeek, Gemini, Mistral.
You only change the model string and API key.

```python
import litellm

# Claude (Anthropic)
response = litellm.completion(
    model="anthropic/claude-opus-4-6",
    messages=[{"role": "user", "content": "Analyze this trade..."}],
    api_key=settings.llm_api_key
)

# GPT-5 (OpenAI) — always use latest
response = litellm.completion(
    model="openai/gpt-4o",  # update to gpt-5 when released
    messages=[{"role": "user", "content": "Analyze this trade..."}],
    api_key=settings.llm_api_key
)

# DeepSeek
response = litellm.completion(
    model="deepseek/deepseek-chat",
    messages=[{"role": "user", "content": "Analyze this trade..."}],
    api_key=settings.llm_api_key
)

# Gemini (Google)
response = litellm.completion(
    model="gemini/gemini-1.5-pro",
    messages=[{"role": "user", "content": "Analyze this trade..."}],
    api_key=settings.llm_api_key
)

# Mistral
response = litellm.completion(
    model="mistral/mistral-large-latest",
    messages=[{"role": "user", "content": "Analyze this trade..."}],
    api_key=settings.llm_api_key
)
```

---

## File Implementation Guide

### backend/llm/base.py
```python
from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

class LLMResponse(BaseModel):
    content: str
    provider: str
    model: str
    tokens_used: int
    cost_usd: float

class BaseLLMClient(ABC):
    @abstractmethod
    async def complete(self, prompt: str, system: str = "") -> LLMResponse:
        pass

    @abstractmethod
    async def analyze_sentiment(self, news: list[str]) -> dict:
        pass

    @abstractmethod
    async def analyze_trade(self, trade: dict) -> dict:
        pass
```

### backend/llm/litellm_client.py
```python
import litellm
from litellm import acompletion
from backend.llm.base import BaseLLMClient, LLMResponse
from backend.db.crud.settings import get_setting

class LiteLLMClient(BaseLLMClient):
    """
    Universal LLM client. Provider changes via DB settings.
    Supports: claude, gpt, deepseek, gemini, mistral
    """

    MODEL_MAP = {
        "claude":   "anthropic/claude-opus-4-6",
        "gpt":      "openai/gpt-4o",          # update to gpt-5 when available
        "deepseek": "deepseek/deepseek-chat",
        "gemini":   "gemini/gemini-1.5-pro",
        "mistral":  "mistral/mistral-large-latest",
        "litellm":  "anthropic/claude-opus-4-6",  # litellm key defaults to claude
    }

    FALLBACK_CHAIN = ["claude", "gpt", "deepseek", "gemini"]

    async def _get_config(self):
        provider = await get_setting("active_llm")      # from DB
        api_key  = await get_setting("llm_api_key")     # encrypted in DB
        model    = self.MODEL_MAP.get(provider, self.MODEL_MAP["claude"])
        return provider, model, api_key

    async def complete(self, prompt: str, system: str = "") -> LLMResponse:
        provider, model, api_key = await self._get_config()
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            response = await acompletion(
                model=model,
                messages=messages,
                api_key=api_key,
                max_tokens=2000,
                temperature=0.3,
            )
            return LLMResponse(
                content=response.choices[0].message.content,
                provider=provider,
                model=model,
                tokens_used=response.usage.total_tokens,
                cost_usd=litellm.completion_cost(response)
            )
        except Exception as e:
            return await self._fallback(prompt, system, provider, str(e))

    async def _fallback(self, prompt, system, failed_provider, error):
        """Auto-fallback to next provider if primary fails"""
        for provider in self.FALLBACK_CHAIN:
            if provider == failed_provider:
                continue
            try:
                model = self.MODEL_MAP[provider]
                api_key = await get_setting(f"{provider}_api_key")
                if not api_key:
                    continue
                messages = [{"role": "user", "content": prompt}]
                response = await acompletion(model=model, messages=messages, api_key=api_key)
                return LLMResponse(
                    content=response.choices[0].message.content,
                    provider=f"{provider}(fallback)",
                    model=model,
                    tokens_used=response.usage.total_tokens,
                    cost_usd=0.0
                )
            except:
                continue
        raise Exception(f"All LLM providers failed. Primary error: {error}")
```

### backend/llm/factory.py
```python
from backend.llm.litellm_client import LiteLLMClient

_client = None

def get_llm_client() -> LiteLLMClient:
    global _client
    if _client is None:
        _client = LiteLLMClient()
    return _client

def reset_llm_client():
    """Call when LLM settings change from UI"""
    global _client
    _client = None
```

---

## Prompts Implementation

### backend/prompts/sentiment.py
\n
### backend/prompts/trade_analysis.py
\n
### backend/prompts/market_summary.py
\n
---

## Analysis Engine

### backend/analysis/ai_insights.py
\n
---

## API Routes (backend/api/llm.py)

\n
---

## Module HLD

\n
## Module LLD

### Class: LiteLLMClient
| Method | Input | Output | Description |
|---|---|---|---|
| complete() | prompt, system | LLMResponse | Generic completion |
| analyze_sentiment() | news: list[str] | SentimentResult | Market sentiment |
| analyze_trade() | trade: dict | TradeReview | Post-trade analysis |
| _fallback() | prompt, failed_provider | LLMResponse | Auto-retry next provider |
| _get_config() | - | (provider, model, key) | Load from DB |

### DB Tables Used
- settings: active_llm, llm_api_key, claude_api_key, gpt_api_key, etc.
- llm_logs: every LLM call logged (provider, tokens, cost, timestamp)

---

## Dependencies
\n
## Testing Checklist
- [ ] Claude responds correctly with litellm key
- [ ] GPT-5/4o responds correctly
- [ ] DeepSeek responds correctly
- [ ] Gemini responds correctly
- [ ] Fallback triggers when primary fails
- [ ] Provider switch from UI takes effect immediately
- [ ] API keys encrypted in DB, never logged
- [ ] Token usage tracked per call
- [ ] Sentiment returns valid JSON always
- [ ] Trade review returns valid JSON always
