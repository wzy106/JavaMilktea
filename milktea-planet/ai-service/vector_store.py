"""
Qdrant 向量库封装（HTTP API，仅依赖 httpx）。生产可换 Pgvector / Milvus，接口保持一致即可。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx


class VectorStoreError(RuntimeError):
    pass


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    payload: dict[str, Any]


class QdrantVectorStore:
    def __init__(self, url: str | None = None, collection: str | None = None,
                 api_key: str | None = None, dimension: int | None = None,
                 http_client: httpx.AsyncClient | None = None):
        self.url = (url or os.getenv("QDRANT_URL", "http://localhost:6333")).rstrip("/")
        self.collection = collection or os.getenv("QDRANT_COLLECTION", "milktea_kb_current")
        self.dimension = dimension or int(os.getenv("EMBEDDING_DIMENSION", "1024"))
        headers = {"Content-Type": "application/json"}
        if api_key := (api_key or os.getenv("QDRANT_API_KEY", "").strip()):
            headers["api-key"] = api_key
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(base_url=self.url, headers=headers, timeout=10.0)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def ensure_collection(self, *, recreate_on_dimension_mismatch: bool = False) -> None:
        resp = await self._client.get(f"/collections/{self.collection}")
        if resp.status_code == 200:
            vectors = resp.json()["result"]["config"]["params"]["vectors"]
            size = vectors["size"] if isinstance(vectors, dict) else None
            if size is not None and size != self.dimension:
                if not recreate_on_dimension_mismatch:
                    raise VectorStoreError(
                        f"集合 {self.collection} 维度 {size} != 期望 {self.dimension}，请重建或换集合名")
                await self._client.delete(f"/collections/{self.collection}")
            else:
                return
        elif resp.status_code != 404:
            raise VectorStoreError(f"检查集合失败: {resp.status_code} {resp.text[:200]}")

        create = await self._client.put(
            f"/collections/{self.collection}",
            json={
                "vectors": {"size": self.dimension, "distance": "Cosine"},
                "hnsw_config": {"m": 16, "ef_construct": 100},
            },
        )
        if create.status_code not in (200, 201):
            raise VectorStoreError(f"建集合失败: {create.status_code} {create.text[:200]}")
        for field in ("doc_id", "visibility", "doc_version"):
            await self._client.put(
                f"/collections/{self.collection}/index?wait=true",
                json={"field_name": field, "field_schema": "keyword"},
            )

    async def upsert(self, points: list[dict]) -> None:
        """points: [{"id": uuid, "vector": [...], "payload": {...}}]"""
        if not points:
            return
        resp = await self._client.put(
            f"/collections/{self.collection}/points?wait=true",
            json={"points": points},
        )
        if resp.status_code not in (200, 201):
            raise VectorStoreError(f"写入向量失败: {resp.status_code} {resp.text[:200]}")

    async def delete_by_doc(self, doc_id: str) -> None:
        resp = await self._client.post(
            f"/collections/{self.collection}/points/delete?wait=true",
            json={"filter": {"must": [{"key": "doc_id", "match": {"value": doc_id}}]}},
        )
        if resp.status_code not in (200, 201):
            raise VectorStoreError(f"删除文档向量失败: {resp.status_code} {resp.text[:200]}")

    async def search(self, vector: list[float], top_k: int = 8, *,
                     visibility: str | None = None, doc_id: str | None = None) -> list[VectorHit]:
        must: list[dict] = []
        if visibility:
            must.append({"key": "visibility", "match": {"value": visibility}})
        if doc_id:
            must.append({"key": "doc_id", "match": {"value": doc_id}})
        body: dict[str, Any] = {"vector": vector, "limit": top_k, "with_payload": True}
        if must:
            body["filter"] = {"must": must}
        resp = await self._client.post(f"/collections/{self.collection}/points/search", json=body)
        if resp.status_code != 200:
            raise VectorStoreError(f"向量检索失败: {resp.status_code} {resp.text[:200]}")
        result = resp.json().get("result", [])
        return [VectorHit(str(p["id"]), float(p["score"]), p.get("payload") or {}) for p in result]

    async def count(self) -> int:
        resp = await self._client.get(f"/collections/{self.collection}")
        if resp.status_code != 200:
            raise VectorStoreError(f"读取集合信息失败: {resp.status_code} {resp.text[:200]}")
        return int(resp.json()["result"].get("points_count") or 0)

    async def health(self) -> bool:
        try:
            r = await self._client.get("/readyz", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False
