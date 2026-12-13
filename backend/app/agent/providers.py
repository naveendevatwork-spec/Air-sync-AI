"""Switchable LLM provider abstraction with error classification, failover & live token streaming."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from typing import Any

import httpx
from app.agent.llm_config import LLMConfig, load_llm_config, load_secondary_google_config
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class StructuredAssistantOutput(BaseModel):
    """Pydantic validation layer for structured LLM output (safe for Nemotron & Gemini)."""

    summary: str = Field(min_length=1)
    recommended_flight_number: str | None = None
    recommended_action: str | None = None
    reasoning: str = ""


class LLMUpstreamError(RuntimeError):
    """Structured upstream LLM error with sanitized passenger message and classification."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        category: str,
        http_status: int | None,
        duration_ms: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.category = category
        self.http_status = http_status
        self.duration_ms = duration_ms


def _classify_http_status(status_code: int) -> tuple[str, str]:
    if status_code in (401, 403):
        return "authentication_error", f"LLM authentication failed (HTTP {status_code})"
    if status_code == 429:
        return "rate_limit_exceeded", "LLM rate limit exceeded (HTTP 429)"
    if status_code >= 500:
        return "provider_server_error", f"LLM provider server error (HTTP {status_code})"
    return "provider_error", f"LLM provider returned HTTP {status_code}"


def _classify_exception(exc: Exception) -> tuple[str, int | None, str]:
    if isinstance(exc, LLMUpstreamError):
        return exc.category, exc.http_status, str(exc)
    msg = str(exc)
    low = msg.lower()
    if isinstance(exc, httpx.TimeoutException) or "timeout" in low or "timed out" in low:
        return "timeout", None, "LLM request timed out"
    if isinstance(exc, httpx.RequestError) or "connection" in low:
        return "network_error", None, "LLM network connection error"
    if "429" in msg or "rate limit" in low or "quota" in low or "resource_exhausted" in low:
        return "rate_limit_exceeded", 429, "LLM rate limit exceeded (HTTP 429)"
    if "401" in msg or "403" in msg or "unauthorized" in low or "invalid api key" in low:
        return "authentication_error", 401, "LLM authentication failed"
    return "provider_error", None, "LLM upstream failure"


class LLMProviderManager:
    """Initializes and streams from the configured chat model with failover & pooling."""

    def __init__(self) -> None:
        self._http: httpx.Client | None = None
        self._google_clients: dict[str, Any] = {}

    def _google_client(self, api_key: str) -> Any:
        client = self._google_clients.get(api_key)
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
            self._google_clients[api_key] = client
        return client

    def _http_client(self, timeout: float) -> httpx.Client:
        if self._http is None or self._http.is_closed:
            self._http = httpx.Client(
                timeout=timeout,
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            )
        return self._http

    def get_config(self) -> LLMConfig:
        return load_llm_config()

    def build_chat_model_for(self, cfg: LLMConfig, tools: list[Any] | None = None):
        if not cfg.is_configured:
            return None, cfg

        try:
            if cfg.provider == "openrouter":
                from langchain_openai import ChatOpenAI

                extra_body: dict[str, Any] = {}
                if "nemotron" in cfg.model.lower():
                    extra_body["reasoning"] = {"enabled": False}

                llm = ChatOpenAI(
                    model=cfg.model,
                    api_key=cfg.api_key,
                    base_url=cfg.base_url,
                    timeout=cfg.timeout_seconds,
                    max_retries=cfg.max_retries,
                    temperature=cfg.temperature,
                    extra_body=extra_body or None,
                    default_headers={
                        "HTTP-Referer": "https://airsync.local",
                        "X-Title": "Air sync AI",
                    },
                )
            elif cfg.provider == "google":
                from langchain_google_genai import ChatGoogleGenerativeAI

                llm = ChatGoogleGenerativeAI(
                    model=cfg.model,
                    google_api_key=cfg.api_key,
                    timeout=cfg.timeout_seconds,
                    max_retries=cfg.max_retries,
                    temperature=cfg.temperature,
                )
            else:
                return None, cfg

            if tools:
                llm = llm.bind_tools(tools)
            return llm, cfg
        except Exception as exc:
            logger.warning("Failed to initialize LLM provider %s (%s): %s", cfg.provider, cfg.model, exc)
            failed_cfg = LLMConfig(
                provider=cfg.provider,
                model=cfg.model,
                api_key="",
                base_url=cfg.base_url,
                timeout_seconds=cfg.timeout_seconds,
                max_retries=cfg.max_retries,
                temperature=cfg.temperature,
                is_configured=False,
                configuration_issue=f"Provider init error: {exc}",
            )
            return None, failed_cfg

    def build_chat_model(self, tools: list[Any] | None = None):
        return self.build_chat_model_for(self.get_config(), tools=tools)

    def _open_openrouter_stream(
        self, cfg: LLMConfig, system_prompt: str, user_prompt: str
    ) -> Iterator[str]:
        t0 = time.perf_counter()
        url = f"{(cfg.base_url or 'https://openrouter.ai/api/v1').rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {cfg.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://airsync.local",
            "X-Title": "Air sync AI",
        }
        payload: dict[str, Any] = {
            "model": cfg.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": cfg.temperature,
            "stream": True,
        }
        if "nemotron" in cfg.model.lower():
            payload["reasoning"] = {"enabled": False}

        client = self._http_client(cfg.timeout_seconds)
        ctx = client.stream("POST", url, headers=headers, json=payload)
        try:
            resp = ctx.__enter__()
        except Exception as exc:
            dur = int((time.perf_counter() - t0) * 1000)
            cat, code, msg = _classify_exception(exc)
            logger.warning(
                "LLM stream open failed: provider=%s model=%s category=%s duration_ms=%d err=%s",
                cfg.provider,
                cfg.model,
                cat,
                dur,
                msg,
            )
            raise LLMUpstreamError(
                provider=cfg.provider,
                model=cfg.model,
                category=cat,
                http_status=code,
                duration_ms=dur,
                message=msg,
            ) from exc

        if resp.status_code >= 400:
            dur = int((time.perf_counter() - t0) * 1000)
            err_excerpt = ""
            try:
                raw_err = resp.read().decode("utf-8", errors="ignore")
                err_excerpt = raw_err[:240]
            except Exception as read_exc:
                logger.debug("Unable to read error body (%s)", read_exc)
            finally:
                ctx.__exit__(None, None, None)

            cat, msg = _classify_http_status(resp.status_code)
            logger.warning(
                "LLM upstream HTTP error: provider=%s model=%s status=%d category=%s duration_ms=%d detail=%s",
                cfg.provider,
                cfg.model,
                resp.status_code,
                cat,
                dur,
                err_excerpt,
            )
            raise LLMUpstreamError(
                provider=cfg.provider,
                model=cfg.model,
                category=cat,
                http_status=resp.status_code,
                duration_ms=dur,
                message=msg,
            )

        def _gen() -> Iterator[str]:
            try:
                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                        delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                        text = delta.get("content")
                        if text:
                            yield text
                    except json.JSONDecodeError:
                        continue
            finally:
                ctx.__exit__(None, None, None)

        return _gen()

    def _open_google_stream(
        self, cfg: LLMConfig, system_prompt: str, user_prompt: str
    ) -> Iterator[str]:
        t0 = time.perf_counter()
        from google.genai import types

        g_client = self._google_client(cfg.api_key)
        try:
            stream = g_client.models.generate_content_stream(
                model=cfg.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=cfg.temperature,
                ),
            )
            first_chunk = None
            stream_iter = iter(stream)
            for chunk in stream_iter:
                txt = getattr(chunk, "text", None)
                if txt:
                    first_chunk = txt
                    break
        except Exception as exc:
            dur = int((time.perf_counter() - t0) * 1000)
            cat, code, msg = _classify_exception(exc)
            logger.warning(
                "LLM stream failed: provider=%s model=%s category=%s status=%s duration_ms=%d err=%s",
                cfg.provider,
                cfg.model,
                cat,
                code,
                dur,
                str(exc)[:200],
            )
            raise LLMUpstreamError(
                provider=cfg.provider,
                model=cfg.model,
                category=cat,
                http_status=code,
                duration_ms=dur,
                message=msg,
            ) from exc

        def _gen_google() -> Iterator[str]:
            if first_chunk:
                yield first_chunk
            for chunk in stream_iter:
                txt = getattr(chunk, "text", None)
                if txt:
                    yield txt

        return _gen_google()

    def _stream_for_config(
        self, cfg: LLMConfig, system_prompt: str, user_prompt: str
    ) -> Iterator[str] | None:
        if cfg.provider == "openrouter":
            return self._open_openrouter_stream(cfg, system_prompt, user_prompt)
        if cfg.provider == "google":
            return self._open_google_stream(cfg, system_prompt, user_prompt)
        return None

    def stream_chat_tokens(
        self, *, system_prompt: str, user_prompt: str
    ) -> tuple[Iterator[str] | None, LLMConfig]:
        """Return a live streaming token iterator, automatically failing over from OpenRouter to Gemini if needed."""
        cfg = self.get_config()
        if not cfg.is_configured:
            return None, cfg

        try:
            it = self._stream_for_config(cfg, system_prompt, user_prompt)
            return it, cfg
        except LLMUpstreamError as primary_err:
            secondary = load_secondary_google_config()
            if secondary is None or primary_err.category == "authentication_error" and secondary.provider == cfg.provider:
                raise
            if secondary is not None:
                logger.warning(
                    "Primary LLM %s/%s failed (%s); failing over to %s/%s.",
                    cfg.provider,
                    cfg.model,
                    primary_err.category,
                    secondary.provider,
                    secondary.model,
                )
                it = self._stream_for_config(secondary, system_prompt, user_prompt)
                return it, secondary
            raise

    def invoke_chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        primary_llm: Any = None,
        primary_cfg: LLMConfig | None = None,
    ) -> tuple[str, LLMConfig]:
        """Non-streaming chat invocation with classification, duration logging, and Gemini failover."""
        from langchain_core.messages import HumanMessage, SystemMessage

        cfg = primary_cfg or self.get_config()
        llm = primary_llm
        if llm is None:
            llm, cfg = self.build_chat_model_for(cfg)
        if llm is None:
            raise LLMUpstreamError(
                provider=cfg.provider,
                model=cfg.model,
                category="configuration_error",
                http_status=None,
                duration_ms=0,
                message=cfg.configuration_issue or "LLM not configured",
            )

        t0 = time.perf_counter()
        try:
            ai_msg = llm.invoke(
                [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
            )
            text = ai_msg.content if isinstance(ai_msg.content, str) else str(ai_msg.content)
            return text.strip(), cfg
        except Exception as exc:
            dur = int((time.perf_counter() - t0) * 1000)
            cat, code, msg = _classify_exception(exc)
            logger.warning(
                "LLM invoke failed: provider=%s model=%s category=%s status=%s duration_ms=%d err=%s",
                cfg.provider,
                cfg.model,
                cat,
                code,
                dur,
                str(exc)[:220],
            )
            secondary = load_secondary_google_config()
            if secondary is not None:
                sec_llm, sec_cfg = self.build_chat_model_for(secondary)
                if sec_llm is not None:
                    logger.warning(
                        "Failing over non-streaming invocation from %s/%s (%s) to %s/%s.",
                        cfg.provider,
                        cfg.model,
                        cat,
                        sec_cfg.provider,
                        sec_cfg.model,
                    )
                    t_sec = time.perf_counter()
                    try:
                        ai_msg = sec_llm.invoke(
                            [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
                        )
                        text = ai_msg.content if isinstance(ai_msg.content, str) else str(ai_msg.content)
                        return text.strip(), sec_cfg
                    except Exception as sec_exc:
                        sec_dur = int((time.perf_counter() - t_sec) * 1000)
                        scat, scode, smsg = _classify_exception(sec_exc)
                        logger.warning(
                            "Secondary LLM invoke failed: provider=%s model=%s category=%s status=%s duration_ms=%d",
                            sec_cfg.provider,
                            sec_cfg.model,
                            scat,
                            scode,
                            sec_dur,
                        )
                        raise LLMUpstreamError(
                            provider=sec_cfg.provider,
                            model=sec_cfg.model,
                            category=scat,
                            http_status=scode,
                            duration_ms=sec_dur,
                            message=smsg,
                        ) from sec_exc

            raise LLMUpstreamError(
                provider=cfg.provider,
                model=cfg.model,
                category=cat,
                http_status=code,
                duration_ms=dur,
                message=msg,
            ) from exc

    def check_status(self) -> dict[str, Any]:
        cfg = self.get_config()
        secondary = load_secondary_google_config()
        return {
            "provider": cfg.provider,
            "model": cfg.model,
            "configured": cfg.is_configured,
            "secondary_provider": secondary.provider if secondary else None,
            "secondary_model": secondary.model if secondary else None,
            "mode": "llm" if cfg.is_configured else "demo_fallback",
            "issue": cfg.configuration_issue,
        }


llm_provider_manager = LLMProviderManager()
