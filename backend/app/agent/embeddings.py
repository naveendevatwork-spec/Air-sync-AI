"""NVIDIA Nemotron embedding provider abstraction for Air sync AI policy RAG."""

from __future__ import annotations

import hashlib
import logging
import math
import time
from dataclasses import dataclass
from typing import Any

import httpx
from app.agent.llm_config import PLACEHOLDER_KEYS
from app.core.config import get_settings
from app.integrations.redis_cache import cache_manager

logger = logging.getLogger(__name__)


class EmbeddingProviderError(RuntimeError):
    """Raised when configured embedding provider is missing credentials or fails."""


@dataclass(frozen=True)
class EmbeddingConfig:
    provider: str
    model: str
    dimensions: int
    api_key: str
    base_url: str
    timeout_seconds: float
    max_retries: int
    is_configured: bool
    configuration_issue: str | None = None


def load_embedding_config() -> EmbeddingConfig:
    s = get_settings()
    provider = (s.EMBEDDING_PROVIDER or "openrouter").lower().strip()
    model = (s.EMBEDDING_MODEL or "nvidia/nemotron-3.5-embed-1b:free").strip()
    dims = int(s.EMBEDDING_DIMENSIONS or 1024)

    if provider == "openrouter":
        key = s.OPENROUTER_API_KEY.strip()
        ok = key not in PLACEHOLDER_KEYS and len(key) >= 10
        return EmbeddingConfig(
            provider="openrouter",
            model=model,
            dimensions=dims,
            api_key=key,
            base_url=s.OPENROUTER_BASE_URL.rstrip("/"),
            timeout_seconds=s.EMBEDDING_TIMEOUT_SECONDS,
            max_retries=s.EMBEDDING_MAX_RETRIES,
            is_configured=ok,
            configuration_issue=None if ok else "OPENROUTER_API_KEY is missing or placeholder.",
        )

    if provider == "nvidia":
        key = s.NVIDIA_API_KEY.strip()
        ok = key not in PLACEHOLDER_KEYS and len(key) >= 10
        return EmbeddingConfig(
            provider="nvidia",
            model=model,
            dimensions=dims,
            api_key=key,
            base_url=s.NVIDIA_BASE_URL.rstrip("/"),
            timeout_seconds=s.EMBEDDING_TIMEOUT_SECONDS,
            max_retries=s.EMBEDDING_MAX_RETRIES,
            is_configured=ok,
            configuration_issue=None if ok else "NVIDIA_API_KEY is missing or placeholder.",
        )

    if provider == "google":
        key = s.GEMINI_API_KEY.strip()
        ok = key not in PLACEHOLDER_KEYS and len(key) >= 10
        return EmbeddingConfig(
            provider="google",
            model=model,
            dimensions=dims,
            api_key=key,
            base_url="https://generativelanguage.googleapis.com/v1beta",
            timeout_seconds=s.EMBEDDING_TIMEOUT_SECONDS,
            max_retries=s.EMBEDDING_MAX_RETRIES,
            is_configured=ok,
            configuration_issue=None if ok else "GEMINI_API_KEY is missing or placeholder.",
        )

    return EmbeddingConfig(
        provider=provider,
        model=model,
        dimensions=dims,
        api_key="",
        base_url="",
        timeout_seconds=s.EMBEDDING_TIMEOUT_SECONDS,
        max_retries=s.EMBEDDING_MAX_RETRIES,
        is_configured=False,
        configuration_issue=f"Unsupported EMBEDDING_PROVIDER '{provider}'.",
    )


def _normalize_vector(vec: list[float], expected_dims: int) -> list[float]:
    if len(vec) != expected_dims:
        if len(vec) > expected_dims:
            vec = vec[:expected_dims]
        else:
            raise EmbeddingProviderError(
                f"Embedding dimension mismatch: expected {expected_dims}, got {len(vec)}."
            )
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm <= 0:
        return [float(x) for x in vec]
    return [float(x) / norm for x in vec]


class NemotronEmbeddingClient:
    """Thread-safe embedding client with connection pooling, TTL cache, and retries."""

    def __init__(self) -> None:
        self._http: httpx.Client | None = None

    def _client(self, timeout: float) -> httpx.Client:
        if self._http is None or self._http.is_closed:
            self._http = httpx.Client(
                timeout=timeout,
                limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
            )
        return self._http

    def get_config(self) -> EmbeddingConfig:
        return load_embedding_config()

    def check_status(self) -> dict[str, Any]:
        cfg = self.get_config()
        return {
            "provider": cfg.provider,
            "model": cfg.model,
            "dimensions": cfg.dimensions,
            "configured": cfg.is_configured,
            "issue": cfg.configuration_issue,
        }

    def embed_texts(self, texts: list[str], *, input_type: str = "passage") -> list[list[float]]:
        if not texts:
            return []
        cfg = self.get_config()
        if not cfg.is_configured:
            raise EmbeddingProviderError(
                cfg.configuration_issue or "Embedding provider credentials are not configured."
            )

        batch_size = 16
        all_vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = [t.strip() or "empty policy section" for t in texts[start : start + batch_size]]
            vectors = self._embed_batch_with_retry(cfg, batch, input_type=input_type)
            all_vectors.extend(vectors)
        return all_vectors

    def embed_query(self, query: str) -> list[float]:
        cfg = self.get_config()
        q_norm = query.strip()
        q_hash = hashlib.sha256(f"{cfg.model}:{cfg.dimensions}:{q_norm}".encode()).hexdigest()[:20]
        cache_key = f"rag:qemb:{q_hash}"
        cached = cache_manager.get_json(cache_key)
        if isinstance(cached, list) and len(cached) == cfg.dimensions:
            return cached
        res = self.embed_texts([q_norm], input_type="query")
        vec = res[0]
        cache_manager.set_json(cache_key, vec, ttl_seconds=300)
        return vec

    def _embed_batch_with_retry(
        self, cfg: EmbeddingConfig, batch: list[str], *, input_type: str
    ) -> list[list[float]]:
        last_exc: Exception | None = None
        for attempt in range(cfg.max_retries + 1):
            try:
                if cfg.provider in {"openrouter", "nvidia"}:
                    return self._call_openai_compatible(cfg, batch, input_type=input_type)
                if cfg.provider == "google":
                    return self._call_google_embeddings(cfg, batch)
                raise EmbeddingProviderError(f"Unsupported embedding provider '{cfg.provider}'.")
            except EmbeddingProviderError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                logger.warning("Embedding network error (attempt %d): %s", attempt + 1, type(exc).__name__)
            except Exception as exc:
                last_exc = exc
                logger.warning("Embedding request error (attempt %d): %s", attempt + 1, exc)
            if attempt < cfg.max_retries:
                time.sleep(min(4.0, 0.8 * (2**attempt)))

        raise EmbeddingProviderError(f"Embedding provider request failed: {last_exc}")

    def _call_openai_compatible(
        self, cfg: EmbeddingConfig, batch: list[str], *, input_type: str
    ) -> list[list[float]]:
        url = f"{cfg.base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {cfg.api_key}",
            "Content-Type": "application/json",
        }
        if cfg.provider == "openrouter":
            headers["HTTP-Referer"] = "https://airsync.local"
            headers["X-Title"] = "Air sync AI"

        payload: dict[str, Any] = {
            "model": cfg.model,
            "input": batch,
            "dimensions": cfg.dimensions,
        }
        if cfg.provider == "nvidia":
            payload["input_type"] = input_type
            payload["truncate"] = "END"

        resp = self._client(cfg.timeout_seconds).post(url, headers=headers, json=payload)

        if resp.status_code == 429:
            raise RuntimeError("Embedding provider rate limit (HTTP 429)")
        if resp.status_code >= 500:
            raise RuntimeError(f"Embedding provider upstream error (HTTP {resp.status_code})")
        if resp.status_code >= 400:
            raise EmbeddingProviderError(
                f"Embedding API rejected request (HTTP {resp.status_code}). Verify EMBEDDING_MODEL '{cfg.model}'."
            )

        body = resp.json()
        items = sorted(body.get("data", []), key=lambda item: item.get("index", 0))
        if len(items) != len(batch):
            raise EmbeddingProviderError("Embedding response count mismatch.")
        return [_normalize_vector(item["embedding"], cfg.dimensions) for item in items]

    def _call_google_embeddings(self, cfg: EmbeddingConfig, batch: list[str]) -> list[list[float]]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=cfg.api_key)
        vectors: list[list[float]] = []
        for text in batch:
            result = client.models.embed_content(
                model=cfg.model,
                contents=text,
                config=types.EmbedContentConfig(output_dimensionality=cfg.dimensions),
            )
            emb = result.embeddings[0].values
            vectors.append(_normalize_vector(list(emb), cfg.dimensions))
        return vectors


embedding_client = NemotronEmbeddingClient()
