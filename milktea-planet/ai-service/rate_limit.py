"""
分布式令牌桶限流（P6）：Redis + Lua 原子执行；Redis 不可用时 fail-open 并使用本地内存桶兜底。
"""

from __future__ import annotations

import asyncio
import os
import time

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


class TokenBucketLimiter:
    def __init__(self, redis_url: str | None = None):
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

    async def allow(self, key: str, *, capacity: int, refill_per_sec: float) -> bool:
        now_ms = int(time.time() * 1000)
        ttl_ms = int(max(60.0, (capacity / max(refill_per_sec, 0.001)) * 2) * 1000)
        if self._redis is not None:
            try:
                allowed = await self._redis.eval(
                    TOKEN_BUCKET_LUA, 1, key, capacity, refill_per_sec, now_ms, ttl_ms)
                return int(allowed) == 1
            except Exception as e:
                print(f"[WARN] Redis 限流失败，降级为本地内存桶（本次进程后续直接本地）：{e}")
                self._redis = None
        async with self._mem_lock:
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
