"""
Qdrant 向量库封装（HTTP API，仅依赖 httpx）。生产可换 Pgvector / Milvus，接口保持一致即可。
支持 Alias 蓝绿切换（第 32 课）：代码/检索只认别名（如 milktea_kb_current），
物理集合命名为 milktea_kb_v1 / milktea_kb_v2，入库完成后原子切换 Alias、可一键回滚。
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

    # ---------------- Alias / 集合管理 ----------------
    async def get_aliases(self) -> dict[str, str]:
        """返回 {alias_name: collection_name}。"""
        resp = await self._client.get("/aliases")
        if resp.status_code != 200:
            raise VectorStoreError(f"读取 Alias 失败: {resp.status_code} {resp.text[:200]}")
        items = (resp.json().get("result") or {}).get("aliases") or []
        return {
            item["alias_name"]: item["collection_name"]
            for item in items
            if item.get("alias_name") and item.get("collection_name")
        }

    async def get_alias_target(self, alias: str | None = None) -> str | None:
        return (await self.get_aliases()).get(alias or self.collection)

    async def resolve_collection(self) -> str:
        """别名存在时解析到物理集合名；否则原样返回（兼容没有 Alias 的旧部署）。"""
        try:
            return await self.get_alias_target() or self.collection
        except Exception:
            return self.collection

    async def list_collections(self) -> list[str]:
        resp = await self._client.get("/collections")
        if resp.status_code != 200:
            raise VectorStoreError(f"读取集合列表失败: {resp.status_code} {resp.text[:200]}")
        items = (resp.json().get("result") or {}).get("collections") or []
        return [item["name"] for item in items if item.get("name")]

    async def delete_collection(self, name: str | None = None) -> None:
        target = name or self.collection
        resp = await self._client.delete(f"/collections/{target}")
        if resp.status_code not in (200, 202, 404):
            raise VectorStoreError(f"删除集合 {target} 失败: {resp.status_code} {resp.text[:200]}")

    async def switch_alias(self, alias_name: str, target_collection: str) -> None:
        """原子切换别名（delete_alias + create_alias 在同一个请求里执行）。"""
        aliases = await self.get_aliases()
        if aliases.get(alias_name) == target_collection:
            return
        actions: list[dict] = []
        if alias_name in aliases:
            actions.append({"delete_alias": {"alias_name": alias_name}})
        actions.append({"create_alias": {"collection_name": target_collection, "alias_name": alias_name}})
        resp = await self._client.post("/collections/aliases", json={"actions": actions})
        if resp.status_code not in (200, 201):
            raise VectorStoreError(f"切换 Alias [{alias_name}] -> [{target_collection}] 失败: "
                                   f"{resp.status_code} {resp.text[:200]}")

    # ---------------- 集合/向量操作 ----------------
    async def ensure_collection(self, *, recreate_on_dimension_mismatch: bool = False,
                                collection_name: str | None = None) -> None:
        """确保目标集合存在且维度正确。若 self.collection 是 Alias，则校验/创建其指向的物理集合。"""
        name = collection_name or await self.resolve_collection()
        resp = await self._client.get(f"/collections/{name}")
        if resp.status_code == 200:
            vectors = resp.json()["result"]["config"]["params"]["vectors"]
            size = vectors["size"] if isinstance(vectors, dict) else None
            if size is not None and size != self.dimension:
                if not recreate_on_dimension_mismatch:
                    raise VectorStoreError(
                        f"集合 {name} 维度 {size} != 期望 {self.dimension}，请重建或换集合名")
                await self._client.delete(f"/collections/{name}")
            else:
                return
        elif resp.status_code != 404:
            raise VectorStoreError(f"检查集合失败: {resp.status_code} {resp.text[:200]}")

        create = await self._client.put(
            f"/collections/{name}",
            json={
                "vectors": {"size": self.dimension, "distance": "Cosine"},
                "hnsw_config": {"m": 16, "ef_construct": 100},
            },
        )
        if create.status_code not in (200, 201):
            raise VectorStoreError(f"建集合失败: {create.status_code} {create.text[:200]}")
        for field in ("doc_id", "visibility", "doc_version"):
            await self._client.put(
                f"/collections/{name}/index?wait=true",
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
        # Qdrant 的 points/search 支持直接用 Alias 作为集合名
        resp = await self._client.post(f"/collections/{self.collection}/points/search", json=body)
        if resp.status_code != 200:
            raise VectorStoreError(f"向量检索失败: {resp.status_code} {resp.text[:200]}")
        result = resp.json().get("result", [])
        return [VectorHit(str(p["id"]), float(p["score"]), p.get("payload") or {}) for p in result]

    async def count(self, collection_name: str | None = None) -> int:
        name = collection_name or await self.resolve_collection()
        resp = await self._client.get(f"/collections/{name}")
        if resp.status_code != 200:
            raise VectorStoreError(f"读取集合信息失败: {resp.status_code} {resp.text[:200]}")
        return int(resp.json()["result"].get("points_count") or 0)

    async def get_sample_payload(self, collection_name: str | None = None) -> dict | None:
        """读取集合中一个样本点的 payload（用于识别伪向量构建的集合等）；失败/空集合返回 None。"""
        name = collection_name or await self.resolve_collection()
        resp = await self._client.post(
            f"/collections/{name}/points/scroll",
            json={"limit": 1, "with_payload": True, "with_vector": False},
        )
        if resp.status_code != 200:
            return None
        points = (resp.json().get("result") or {}).get("points") or []
        return (points[0].get("payload") or {}) if points else None

    async def health(self) -> bool:
        try:
            r = await self._client.get("/readyz", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False
