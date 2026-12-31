"""
答案缓存（P6）：
- 精确缓存：规范化问题 + prompt_version + kb_version + embedding_model + llm_model + scope 的哈希作为 key
- 只缓存“无历史、命中、非降级、完整回答”；带历史的对话/降级回答不缓存
- Redis 不可用时内存兜底；Redis 失败进入指数退避冷却（1s→2s→…封顶 30s），冷却结束后自动重试
- 内存兜底带 TTL 过期清理与容量上限（超限淘汰最久未使用项）
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import OrderedDict
from typing import Callable

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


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
    def __init__(self, redis_url: str | None = None, ttl_seconds: int | None = None, *,
                 clock: Callable[[], float] | None = None,
                 max_memory_entries: int | None = None,
                 retry_base_seconds: float | None = None,
                 retry_max_seconds: float | None = None):
        self.ttl = ttl_seconds or int(os.getenv("AI_CACHE_TTL_SECONDS", "21600"))
        self._clock = clock or (lambda: time.time())
        self.max_memory_entries = (max_memory_entries if max_memory_entries is not None
                                   else _env_int("AI_CACHE_MEMORY_MAX_ENTRIES", 1000))
        self._retry_base = (retry_base_seconds if retry_base_seconds is not None
                            else _env_float("AI_REDIS_RETRY_BASE_SECONDS", 1.0))
        self._retry_max = (retry_max_seconds if retry_max_seconds is not None
                           else _env_float("AI_REDIS_RETRY_MAX_SECONDS", 30.0))
        self._redis_failures = 0
        self._redis_retry_at = 0.0
        self._redis = None
        if aioredis is not None and os.getenv("AI_CACHE_REDIS_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
            try:
                self._redis = aioredis.from_url(
                    redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0"),
                    decode_responses=True, socket_connect_timeout=1.0, socket_timeout=1.0,
                )
            except Exception as e:
                print(f"[WARN] AnswerCache Redis 初始化失败，内存兜底：{e}")
        self._mem: OrderedDict[str, tuple[float, str]] = OrderedDict()

    # ---------------- Redis 退避 ----------------
    def _redis_ready(self) -> bool:
        return self._redis is not None and self._clock() >= self._redis_retry_at

    def _mark_redis_failure(self, exc: Exception) -> None:
        self._redis_failures += 1
        delay = min(self._retry_max, self._retry_base * (2 ** (self._redis_failures - 1)))
        self._redis_retry_at = self._clock() + delay
        # 节流日志：仅第 1/2/4/8... 次失败打印，避免刷屏
        if self._redis_failures == 1 or (self._redis_failures & (self._redis_failures - 1)) == 0:
            print(f"[WARN] AnswerCache Redis 失败，{delay:.1f}s 后重试（期间内存兜底）：{exc}")

    def _mark_redis_success(self) -> None:
        self._redis_failures = 0
        self._redis_retry_at = 0.0

    # ---------------- 内存兜底（TTL + 容量上限 LRU） ----------------
    def _purge_mem(self, now: float) -> None:
        expired = [k for k, (expires_at, _) in self._mem.items() if expires_at <= now]
        for k in expired:
            self._mem.pop(k, None)

    def _mem_get(self, key: str) -> str | None:
        item = self._mem.get(key)
        if not item:
            return None
        expires_at, raw = item
        if expires_at <= self._clock():
            self._mem.pop(key, None)
            return None
        self._mem.move_to_end(key)
        return raw

    def _mem_set(self, key: str, raw: str, ttl: int) -> None:
        now = self._clock()
        self._purge_mem(now)
        self._mem[key] = (now + ttl, raw)
        self._mem.move_to_end(key)
        limit = max(0, int(self.max_memory_entries))
        while len(self._mem) > limit:
            self._mem.popitem(last=False)

    async def get(self, key: str) -> dict | None:
        if self._redis_ready():
            try:
                raw = await self._redis.get(key)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()
                if not raw:
                    return None
                try:
                    return json.loads(raw)
                except Exception:
                    return None
        raw = self._mem_get(key)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    async def set(self, key: str, value: dict, ttl: int | None = None) -> None:
        raw = json.dumps(value, ensure_ascii=False)
        ttl = ttl or self.ttl
        if self._redis_ready():
            try:
                await self._redis.set(key, raw, ex=ttl)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()
                return
        self._mem_set(key, raw, ttl)

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
