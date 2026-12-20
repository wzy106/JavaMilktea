"""
评估用 Embedding 磁盘缓存：同一 (model, dimension, text) 只调用一次 Embedding API。
用于缩短检索评估循环耗时（首次运行付费/耗时，后续仅读本地缓存，毫秒级）。
缓存文件默认 evaluation/.cache/embeddings.json（已 .gitignore），可删除重建。
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


class CachingEmbeddingClient:
    def __init__(self, inner, cache_file: str | Path | None):
        self._inner = inner
        self.config = inner.config
        self._path = Path(cache_file) if cache_file else None
        self._cache: dict[str, list[float]] = {}
        self._dirty = False
        self.hits = 0
        self.misses = 0
        if self._path and self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._cache = data
            except Exception as e:
                print(f"[WARN] 读取 Embedding 缓存失败，忽略旧缓存：{e}")

    def _key(self, text: str) -> str:
        raw = "|".join([
            str(getattr(self.config, "model", "")),
            str(getattr(self.config, "dimension", "")),
            "dim" if getattr(self.config, "send_dimensions", False) else "nodim",
            text,
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        keys = [self._key(t) for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in self._cache]
        self.hits += len(keys) - len(missing)
        self.misses += len(missing)
        if missing:
            vectors = await self._inner.embed([texts[i] for i in missing])
            for i, vec in zip(missing, vectors):
                self._cache[keys[i]] = vec
            self._dirty = True
        return [self._cache[k] for k in keys]

    def save(self) -> None:
        if not self._path or not self._dirty:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(self._cache), encoding="utf-8")
            os.replace(tmp, self._path)
            print(f"[cache] Embedding 缓存已写入 {self._path}（共 {len(self._cache)} 条）")
        except Exception as e:
            print(f"[WARN] 写入 Embedding 缓存失败：{e}")

    async def aclose(self) -> None:
        self.save()
        aclose = getattr(self._inner, "aclose", None)
        if aclose is not None:
            await aclose()
