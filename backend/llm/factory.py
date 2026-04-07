"""
LLM client singleton factory.

Usage
-----
    from backend.llm.factory import get_llm_client

    client = get_llm_client()
    response = await client.complete("What is VWAP?")
"""
from backend.llm.litellm_client import LiteLLMClient

_client: LiteLLMClient | None = None


def get_llm_client() -> LiteLLMClient:
    """Return the process-wide LLM client singleton."""
    global _client
    if _client is None:
        _client = LiteLLMClient()
    return _client


def reset_llm_client() -> None:
    """
    Force re-creation on next call.

    Call this when LLM settings change from the UI (provider switch,
    API key update, etc.) so the next request picks up the new config.
    """
    global _client
    _client = None
