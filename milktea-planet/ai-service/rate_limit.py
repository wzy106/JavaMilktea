"""
分布式令牌桶限流（P6）：Redis + Lua 原子执行；Redis 不可用时 fail-open 并使用本地内存桶兜底。
- Redis 失败进入指数退避冷却（1s→2s→…封顶 30s），冷却结束后自动重试 Redis，成功后重置退避
- 内存桶兜底带空闲条目清理与 key 数量上限（超限淘汰最旧 ts 条目）
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Callable

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None

TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_per_sec = tonumber(ARGV[2])
local now_ms = tonumber(ARGV[3])
local ttl_ms = tonumber(ARGV[4])

local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil or ts == nil then
  tokens = capacity
  ts = now_ms
end
local elapsed = math.max(0, now_ms - ts) / 1000.0
tokens = math.min(capacity, tokens + elapsed * refill_per_sec)
if tokens < 1 then
  redis.call('HSET', key, 'tokens', tostring(tokens), 'ts', tostring(now_ms))
  redis.call('PEXPIRE', key, ttl_ms)
  return 0
end
tokens = tokens - 1
redis.call('HSET', key, 'tokens', tostring(tokens), 'ts', tostring(now_ms))
redis.call('PEXPIRE', key, ttl_ms)
return 1
"""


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


class TokenBucketLimiter:
    def __init__(self, redis_url: str | None = None, *,
                 clock: Callable[[], float] | None = None,
                 max_memory_keys: int | None = None,
                 memory_idle_seconds: float | None = None,
                 retry_base_seconds: float | None = None,
                 retry_max_seconds: float | None = None):
        self._clock = clock or (lambda: time.time())
        self.max_memory_keys = max(1, max_memory_keys if max_memory_keys is not None
                                   else _env_int("AI_RATE_MEMORY_MAX_KEYS", 10000))
        idle_s = (memory_idle_seconds if memory_idle_seconds is not None
                  else _env_float("AI_RATE_MEMORY_IDLE_SECONDS", 600.0))
        self.memory_idle_ms = int(max(0.0, idle_s) * 1000)
        self._cleanup_interval_ms = max(1, min(self.memory_idle_ms or 30000, 30000))
        self._last_cleanup_ms = int(self._clock() * 1000)
        self._retry_base = (retry_base_seconds if retry_base_seconds is not None
                            else _env_float("AI_REDIS_RETRY_BASE_SECONDS", 1.0))
        self._retry_max = (retry_max_seconds if retry_max_seconds is not None
                           else _env_float("AI_REDIS_RETRY_MAX_SECONDS", 30.0))
        self._redis_failures = 0
        self._redis_retry_at = 0.0
        self._redis = None
        if aioredis is not None and os.getenv("AI_REDIS_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
            try:
                self._redis = aioredis.from_url(
                    redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0"),
                    decode_responses=True, socket_connect_timeout=1.0, socket_timeout=1.0,
                )
            except Exception as e:
                print(f"[WARN] TokenBucketLimiter Redis 初始化失败，内存兜底：{e}")
        self._mem: dict[str, tuple[float, float]] = {}
        self._mem_lock = asyncio.Lock()

    # ---------------- Redis 退避 ----------------
    def _redis_ready(self) -> bool:
        return self._redis is not None and self._clock() >= self._redis_retry_at

    def _mark_redis_failure(self, exc: Exception) -> None:
        self._redis_failures += 1
        delay = min(self._retry_max, self._retry_base * (2 ** (self._redis_failures - 1)))
        self._redis_retry_at = self._clock() + delay
        if self._redis_failures == 1 or (self._redis_failures & (self._redis_failures - 1)) == 0:
            print(f"[WARN] TokenBucketLimiter Redis 失败，{delay:.1f}s 后重试（期间内存兜底）：{exc}")

    def _mark_redis_success(self) -> None:
        self._redis_failures = 0
        self._redis_retry_at = 0.0

    # ---------------- 内存桶清理 ----------------
    def _purge_mem(self, now_ms: int) -> None:
        expired = [k for k, (_, ts) in self._mem.items() if now_ms - ts > self.memory_idle_ms]
        for k in expired:
            self._mem.pop(k, None)

    def _maybe_cleanup(self, now_ms: int) -> None:
        if (now_ms - self._last_cleanup_ms >= self._cleanup_interval_ms
                or len(self._mem) >= self.max_memory_keys):
            self._purge_mem(now_ms)
            self._last_cleanup_ms = now_ms

    async def allow(self, key: str, *, capacity: int, refill_per_sec: float) -> bool:
        now_ms = int(self._clock() * 1000)
        ttl_ms = int(max(60.0, (capacity / max(refill_per_sec, 0.001)) * 2) * 1000)
        if self._redis_ready():
            try:
                allowed = await self._redis.eval(
                    TOKEN_BUCKET_LUA, 1, key, capacity, refill_per_sec, now_ms, ttl_ms)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()
                return int(allowed) == 1
        async with self._mem_lock:
            self._maybe_cleanup(now_ms)
            if key not in self._mem:
                while len(self._mem) >= self.max_memory_keys:
                    oldest = min(self._mem.items(), key=lambda kv: kv[1][1])[0]
                    self._mem.pop(oldest, None)
            tokens, ts = self._mem.get(key, (float(capacity), float(now_ms)))
            elapsed = max(0.0, now_ms - ts) / 1000.0
            tokens = min(float(capacity), tokens + elapsed * refill_per_sec)
            if tokens >= 1:
                self._mem[key] = (tokens - 1, float(now_ms))
                return True
            self._mem[key] = (tokens, float(now_ms))
            return False

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
