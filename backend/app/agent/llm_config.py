"""Centralized LLM configuration and validation."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import get_settings

PLACEHOLDER_KEYS = {
    "",
    "your_openrouter_api_key",
    "your_google_gemini_api_key",
    "changeme",
}


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    api_key: str
    base_url: str | None
    timeout_seconds: float
    max_retries: int
    temperature: float
    is_configured: bool
    configuration_issue: str | None = None


def load_llm_config() -> LLMConfig:
    s = get_settings()
    provider = s.LLM_PROVIDER.lower().strip()

    if provider == "openrouter":
        key = s.OPENROUTER_API_KEY.strip()
        ok = key not in PLACEHOLDER_KEYS and len(key) >= 10
        return LLMConfig(
            provider="openrouter",
            model=s.LLM_MODEL or "nvidia/nemotron-3.5-lightning:free",
            api_key=key,
            base_url=s.OPENROUTER_BASE_URL,
            timeout_seconds=s.LLM_TIMEOUT_SECONDS,
            max_retries=s.LLM_MAX_RETRIES,
            temperature=s.LLM_TEMPERATURE,
            is_configured=ok,
            configuration_issue=None if ok else "OPENROUTER_API_KEY is missing or placeholder.",
        )

    if provider == "google":
        key = s.GEMINI_API_KEY.strip()
        ok = key not in PLACEHOLDER_KEYS and len(key) >= 10
        return LLMConfig(
            provider="google",
            model=s.LLM_MODEL or "gemini-3.5-flash-lite",
            api_key=key,
            base_url=None,
            timeout_seconds=s.LLM_TIMEOUT_SECONDS,
            max_retries=s.LLM_MAX_RETRIES,
            temperature=s.LLM_TEMPERATURE,
            is_configured=ok,
            configuration_issue=None if ok else "GEMINI_API_KEY is missing or placeholder.",
        )

    return LLMConfig(
        provider=provider,
        model=s.LLM_MODEL,
        api_key="",
        base_url=None,
        timeout_seconds=s.LLM_TIMEOUT_SECONDS,
        max_retries=s.LLM_MAX_RETRIES,
        temperature=s.LLM_TEMPERATURE,
        is_configured=False,
        configuration_issue=f"Unsupported LLM_PROVIDER '{provider}'. Expected 'openrouter' or 'google'.",
    )


def load_secondary_google_config() -> LLMConfig | None:
    """Return alternative Google Gemini config for resilient failover when primary OpenRouter fails."""
    s = get_settings()
    if s.LLM_PROVIDER.lower().strip() == "google":
        return None
    key = s.GEMINI_API_KEY.strip()
    if key in PLACEHOLDER_KEYS or len(key) < 10:
        return None
    return LLMConfig(
        provider="google",
        model=(s.GEMINI_MODEL or "gemini-3.5-flash-lite").strip(),
        api_key=key,
        base_url=None,
        timeout_seconds=s.LLM_TIMEOUT_SECONDS,
        max_retries=s.LLM_MAX_RETRIES,
        temperature=s.LLM_TEMPERATURE,
        is_configured=True,
        configuration_issue=None,
    )
