"""
答案缓存（P6）：
- 精确缓存：规范化问题 + prompt_version + kb_version + embedding_model + llm_model + scope 的哈希作为 key
- 只缓存“无历史、命中、非降级、完整回答”；带历史的对话/降级回答不缓存
- Redis 不可用时内存兜底
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None


def normalize_question(q: str) -> str:
    q = re.sub(r"\s+", "", q or "")
    return (q.replace("？", "?").replace("！", "!").replace("，", ",")
            .replace("。", ".").strip().lower())


def get_kb_version() -> str:
    """知识库版本（P6）：用于缓存 key 自动失效；变更知识库后改 .env 的 KB_VERSION 并重启/重建容器。"""
    return (os.getenv("KB_VERSION", "v1") or "v1").strip()


def make_cache_key(question: str, *, prompt_version: str, kb_version: str,
                   embedding_model: str, llm_model: str, scope: str = "public") -> str:
    raw = "|".join([
        normalize_question(question), prompt_version, kb_version,
        embedding_model, llm_model, scope,
    ])
    return "milktea:ai:cache:answer:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AnswerCache:
    def __init__(self, redis_url: str | None = None, ttl_seconds: int | None = None):
        self.ttl = ttl_seconds or int(os.getenv("AI_CACHE_TTL_SECONDS", "21600"))
        self._redis = None
        if aioredis is not None and os.getenv("AI_CACHE_REDIS_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
            try:
                self._redis = aioredis.from_url(
                    redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0"),
                    decode_responses=True, socket_connect_timeout=1.0, socket_timeout=1.0,
                )
            except Exception as e:
                print(f"[WARN] AnswerCache Redis 初始化失败，内存兜底：{e}")
        self._mem: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> dict | None:
        try:
            if self._redis is not None:
                raw = await self._redis.get(key)
            else:
                item = self._mem.get(key)
                raw = item[1] if item and item[0] > time.time() else None
            return json.loads(raw) if raw else None
        except Exception as e:
            print(f"[WARN] AnswerCache get 失败，按未命中处理（本次进程后续用内存）：{e}")
            self._redis = None
            return None

    async def set(self, key: str, value: dict, ttl: int | None = None) -> None:
        try:
            raw = json.dumps(value, ensure_ascii=False)
            ttl = ttl or self.ttl
            if self._redis is not None:
                await self._redis.set(key, raw, ex=ttl)
            else:
                self._mem[key] = (time.time() + ttl, raw)
        except Exception as e:
            print(f"[WARN] AnswerCache set 失败（后续用内存）：{e}")
            self._redis = None

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
