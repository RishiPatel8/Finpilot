from abc import ABC, abstractmethod
from typing import List
import re
import math
import hashlib
import logging
from app.core.config import settings

logger = logging.getLogger("finpilot.rag.embeddings")

VECTOR_DIMENSION = 768


class BaseEmbeddingProvider(ABC):
    @property
    def dimension(self) -> int:
        return VECTOR_DIMENSION

    @property
    def model_name(self) -> str:
        return "base-embedding-768"

    @abstractmethod
    def embed_text(self, text: str) -> List[float]:
        pass

    @abstractmethod
    def embed_batch(self, texts: List[str], batch_size: int = 64) -> List[List[float]]:
        pass


class DeterministicEmbeddingProvider(BaseEmbeddingProvider):
    """
    Deterministic 768-dimensional feature-hashing embedding generator.
    Produces repeatable normalized vectors using term n-grams and hashing.
    Used for local development, automated testing, and offline fallback with zero cloud dependencies.
    """

    @property
    def model_name(self) -> str:
        return "deterministic-feature-hash-768"

    def embed_text(self, text: str) -> List[float]:
        vec = [0.0] * self.dimension
        words = re.findall(r"[a-z0-9]+", text.lower())
        if not words:
            return vec

        # Term and bigram hashing
        tokens = list(words)
        for i in range(len(words) - 1):
            tokens.append(f"{words[i]}_{words[i+1]}")

        for token in tokens:
            # Deterministic hash to dimension index
            h = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dimension
            sign = 1.0 if (h // self.dimension) % 2 == 0 else -1.0
            vec[idx] += sign * (1.0 + math.log(1 + len(token)))

        # L2 Normalization
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 1e-9:
            vec = [x / norm for x in vec]
        return vec

    def embed_batch(self, texts: List[str], batch_size: int = 64) -> List[List[float]]:
        return [self.embed_text(t) for t in texts]


class CloudGeminiEmbeddingProvider(BaseEmbeddingProvider):
    """
    Cloud embedding provider using Google Gemini's embedding model (768 dims).
    Supports batch generation (~64 items) with exponential backoff on HTTP 429.
    Falls back gracefully to DeterministicEmbeddingProvider if no API key or network fails.
    """

    def __init__(self, api_key: str, model_name: str = "gemini-embedding-001"):
        self.api_key = api_key
        self._model_name = model_name
        self.fallback = DeterministicEmbeddingProvider()
        self._quota_exhausted = False

    @property
    def model_name(self) -> str:
        if not self.api_key or self._quota_exhausted:
            return "deterministic-768"
        return self._model_name

    def embed_text(self, text: str) -> List[float]:
        if not self.api_key or self._quota_exhausted:
            return self.fallback.embed_text(text)

        import time

        max_retries = 3
        base_delay = 0.5

        for attempt in range(max_retries):
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=self.api_key)
                config = types.EmbedContentConfig(output_dimensionality=self.dimension)
                resp = client.models.embed_content(
                    model=self._model_name,
                    contents=text,
                    config=config
                )
                vals = None
                if hasattr(resp, "embeddings") and resp.embeddings:
                    vals = resp.embeddings[0].values
                elif hasattr(resp, "embedding") and resp.embedding:
                    vals = resp.embedding.values

                if vals:
                    # Enforce exact 768 dimensions with L2 normalization
                    vec = list(vals[:self.dimension])
                    norm = math.sqrt(sum(x * x for x in vec))
                    if norm > 1e-9:
                        vec = [x / norm for x in vec]
                    return vec
                break
            except Exception as e:
                err_str = str(e).lower()
                is_daily_quota = "per day limit" in err_str or "daily" in err_str or "quota exceeded" in err_str
                if is_daily_quota:
                    logger.warning("Gemini API daily quota reached. Seamlessly switching to deterministic 768-dim embedding provider.")
                    self._quota_exhausted = True
                    return self.fallback.embed_text(text)

                is_rate_limit = "429" in err_str or "resource_exhausted" in err_str or "rate limit" in err_str
                if is_rate_limit and attempt < max_retries - 1:
                    sleep_time = base_delay * (2 ** attempt)
                    logger.warning(f"Gemini API 429 rate limit reached. Backing off for {sleep_time:.1f}s (retry {attempt+1}/{max_retries})...")
                    time.sleep(sleep_time)
                    continue
                else:
                    logger.debug(f"Gemini embed_content note: {e}")
                    self._quota_exhausted = True
                    break

        return self.fallback.embed_text(text)

    def embed_batch(self, texts: List[str], batch_size: int = 64) -> List[List[float]]:
        """
        Embeds texts in batches of size up to 64 with exponential backoff on 429.
        """
        if not texts:
            return []

        if self._quota_exhausted:
            return self.fallback.embed_batch(texts, batch_size=batch_size)

        results: List[List[float]] = []
        for i in range(0, len(texts), batch_size):
            chunk_slice = texts[i : i + batch_size]
            for text in chunk_slice:
                vec = self.embed_text(text)
                results.append(vec)

        return results


def get_embedding_provider() -> BaseEmbeddingProvider:
    """
    Returns the active embedding provider.
    Priority:
    1. Dedicated EMBEDDING_API_KEY or GEMINI_API_KEY
    2. DeterministicEmbeddingProvider fallback (offline, tests, mock)
    """
    embedding_key = (
        getattr(settings, "EMBEDDING_API_KEY", "")
        or getattr(settings, "GEMINI_API_KEY", "")
    ).strip()

    if embedding_key:
        return CloudGeminiEmbeddingProvider(api_key=embedding_key)

    return DeterministicEmbeddingProvider()
