"""
Rerank 客户端（Cross-Encoder 重排；如 bge-reranker-v2-m3 / Cohere / Jina / TEI）。
未配置 RERANK_URL 时禁用，由 HybridRetriever 跳过重排保留 RRF 顺序（不算降级）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx


class RerankError(RuntimeError):
    pass


@dataclass
class RerankConfig:
    url: str = ""                 # 完整 rerank URL，如 https://api.siliconflow.cn/v1/rerank 或 http://tei:8080/rerank
    api_key: str = ""
    model: str = "BAAI/bge-reranker-v2-m3"
    timeout_seconds: float = 8.0

    @classmethod
    def from_env(cls) -> "RerankConfig":
        return cls(
            url=os.getenv("RERANK_URL", "").strip(),
            api_key=os.getenv("RERANK_API_KEY", "").strip(),
            model=os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3").strip(),
            timeout_seconds=float(os.getenv("RERANK_TIMEOUT_SECONDS", "8")),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.url)


class Reranker:
    """
    兼容两种常见返回：
    - SiliconFlow / Jina / Cohere v2：{"results": [{"index": 0, "relevance_score": 0.93}, ...]}
    - HuggingFace TEI：              [{"index": 0, "score": 0.93}, ...]
    """

    def __init__(self, config: RerankConfig | None = None,
                 http_client: httpx.AsyncClient | None = None):
        self.config = config or RerankConfig.from_env()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=self.config.timeout_seconds)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
        """返回 [(原下标, 分数)] 按分数降序。未配置/失败统一抛 RerankError。"""
        if not self.config.enabled or not documents:
            raise RerankError("Rerank 未配置或文档为空")
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        payload = {"model": self.config.model, "query": query, "documents": documents, "top_n": top_n}
        try:
            resp = await self._client.post(self.config.url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise RerankError(f"Rerank 网络/超时错误: {e}") from e
        if resp.status_code != 200:
            raise RerankError(f"Rerank HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            data = resp.json()
        except Exception as e:
            raise RerankError(f"Rerank 响应不是 JSON: {e}") from e
        items = data.get("results") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise RerankError("Rerank 响应格式不认识")
        out: list[tuple[int, float]] = []
        for item in items:
            score = item.get("relevance_score", item.get("score"))
            if item.get("index") is not None and score is not None:
                out.append((int(item["index"]), float(score)))
        if not out:
            raise RerankError("Rerank 没有返回有效 index/score")
        out.sort(key=lambda x: x[1], reverse=True)
        return out[:top_n]
