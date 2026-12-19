"""
Embedding 客户端（OpenAI 兼容 /embeddings）。
未配置 EMBEDDING_BASE_URL / EMBEDDING_API_KEY 时返回确定性伪向量，用于离线流程测试。
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import random
from dataclasses import dataclass

import httpx


class EmbeddingError(RuntimeError):
    pass


@dataclass
class EmbeddingConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = "BAAI/bge-m3"
    dimension: int = 1024
    batch_size: int = 16
    timeout_seconds: float = 20.0
    # 有些 Embedding 模型（text-embedding-3-*/qwen3-embedding）支持 dimensions 参数缩短维度
    send_dimensions: bool = False

    @classmethod
    def from_env(cls) -> "EmbeddingConfig":
        # Embedding 未单独配置时，默认复用 LLM 的 base_url / api_key（OpenCode Go 同一把 key、同一 base）
        base_url = os.getenv("EMBEDDING_BASE_URL", "").strip().rstrip("/") or os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
        api_key = os.getenv("EMBEDDING_API_KEY", "").strip() or os.getenv("LLM_API_KEY", "").strip()
        return cls(
            base_url=base_url,
            api_key=api_key,
            model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3").strip(),
            dimension=int(os.getenv("EMBEDDING_DIMENSION", "1024")),
            batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "16")),
            timeout_seconds=float(os.getenv("EMBEDDING_TIMEOUT_SECONDS", "20")),
            send_dimensions=os.getenv("EMBEDDING_SEND_DIMENSIONS", "false").strip().lower() in ("1", "true", "yes", "on"),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


def fake_embedding(text: str, dim: int) -> list[float]:
    """离线/单元测试用确定性伪向量（已归一化）。不可用于评估真实语义检索质量。"""
    raw = hashlib.sha256(text.encode("utf-8")).digest()
    vals = [((raw[i % len(raw)] / 255.0) * 2 - 1) for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in vals)) or 1.0
    return [v / norm for v in vals]


class EmbeddingClient:
    def __init__(self, config: EmbeddingConfig | None = None,
                 http_client: httpx.AsyncClient | None = None):
        self.config = config or EmbeddingConfig.from_env()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=self.config.timeout_seconds)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """批量向量化；未启用真实模型时返回伪向量（测试/离线模式）。"""
        if not texts:
            return []
        if not self.config.enabled:
            return [fake_embedding(t, self.config.dimension) for t in texts]

        url = f"{self.config.base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "milktea-planet-ai/0.7.0",
        }
        all_vectors: list[list[float]] = []

        for i in range(0, len(texts), self.config.batch_size):
            batch = texts[i:i + self.config.batch_size]
            payload = {"model": self.config.model, "input": batch, "encoding_format": "float"}
            if self.config.send_dimensions:
                payload["dimensions"] = self.config.dimension
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    resp = await self._client.post(url, headers=headers, json=payload)
                    if resp.status_code != 200:
                        text = resp.text[:200]
                        retryable = resp.status_code in (429, 500, 502, 503, 504)
                        if retryable and attempt < 2:
                            await asyncio.sleep(0.5 * (2 ** attempt) + random.uniform(0, 0.2))
                            continue
                        raise EmbeddingError(f"Embedding HTTP {resp.status_code}: {text}")
                    data = resp.json()["data"]
                    data.sort(key=lambda d: d.get("index", 0))
                    vectors = [d["embedding"] for d in data]
                    if len(vectors) != len(batch):
                        raise EmbeddingError(f"Embedding 数量不符: 期望 {len(batch)} 得到 {len(vectors)}")
                    all_vectors.extend(vectors)
                    last_err = None
                    break
                except (httpx.TimeoutException, httpx.TransportError, EmbeddingError) as e:
                    last_err = e
                    if attempt < 2:
                        await asyncio.sleep(0.5 * (2 ** attempt) + random.uniform(0, 0.2))
            if last_err:
                raise last_err

        return all_vectors
