"""
多轮会话存储（P5）：Redis 滑动窗口（按 memberId + sessionId 隔离），Redis 不可用时内存兜底。
- Redis 失败进入指数退避冷却（1s→2s→…封顶 30s），冷却结束后自动重试 Redis，成功后重置退避
- 内存兜底每会话带 TTL（append 刷新过期时间），并带过期清理与会话数上限（淘汰最久未使用）
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections import OrderedDict
from typing import Callable

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None

MAX_TURNS = 6               # 保留最近 6 条消息（3 轮对话）
TTL_SECONDS = 30 * 60
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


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


def safe_session_id(session_id: str | None) -> str:
    """客户端可传 session_id，但必须满足白名单；缺失或非法时服务端生成。"""
    if isinstance(session_id, str) and _SESSION_ID_RE.fullmatch(session_id.strip()):
        return session_id.strip()
    return uuid.uuid4().hex[:16]


class SessionStore:
    def __init__(self, redis_url: str | None = None, *,
                 clock: Callable[[], float] | None = None,
                 max_sessions: int | None = None,
                 ttl_seconds: int | None = None,
                 retry_base_seconds: float | None = None,
                 retry_max_seconds: float | None = None):
        self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._clock = clock or (lambda: time.time())
        self.ttl_seconds = ttl_seconds or TTL_SECONDS
        self.max_sessions = (max_sessions if max_sessions is not None
                             else _env_int("AI_SESSION_MEMORY_MAX_SESSIONS", 1000))
        self._retry_base = (retry_base_seconds if retry_base_seconds is not None
                            else _env_float("AI_REDIS_RETRY_BASE_SECONDS", 1.0))
        self._retry_max = (retry_max_seconds if retry_max_seconds is not None
                           else _env_float("AI_REDIS_RETRY_MAX_SECONDS", 30.0))
        self._redis_failures = 0
        self._redis_retry_at = 0.0
        self._redis = None
        if aioredis is not None and os.getenv("AI_SESSION_REDIS_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
            try:
                self._redis = aioredis.from_url(
                    self.redis_url, decode_responses=True,
                    socket_connect_timeout=1.0, socket_timeout=1.0,
                )
            except Exception as e:
                print(f"[WARN] SessionStore Redis 初始化失败，使用内存兜底：{e}")
        # key -> (expires_at, messages)
        self._memory: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()

    # ---------------- Redis 退避 ----------------
    def _redis_ready(self) -> bool:
        return self._redis is not None and self._clock() >= self._redis_retry_at

    def _mark_redis_failure(self, exc: Exception) -> None:
        self._redis_failures += 1
        delay = min(self._retry_max, self._retry_base * (2 ** (self._redis_failures - 1)))
        self._redis_retry_at = self._clock() + delay
        if self._redis_failures == 1 or (self._redis_failures & (self._redis_failures - 1)) == 0:
            print(f"[WARN] SessionStore Redis 失败，{delay:.1f}s 后重试（期间内存兜底）：{exc}")

    def _mark_redis_success(self) -> None:
        self._redis_failures = 0
        self._redis_retry_at = 0.0

    # ---------------- 内存兜底（TTL + 容量上限） ----------------
    def _purge_mem(self, now: float) -> None:
        expired = [k for k, (expires_at, _) in self._memory.items() if expires_at <= now]
        for k in expired:
            self._memory.pop(k, None)

    @staticmethod
    def _key(member_id, session_id: str) -> str:
        return f"milktea:ai:session:{member_id}:{session_id}"

    async def append(self, member_id, session_id: str, role: str, content: str) -> None:
        msg = {"role": role, "content": (content or "")[:4000], "ts": int(time.time())}
        key = self._key(member_id, session_id)
        if self._redis_ready():
            try:
                await self._redis.rpush(key, json.dumps(msg, ensure_ascii=False))
                await self._redis.ltrim(key, -MAX_TURNS, -1)
                await self._redis.expire(key, self.ttl_seconds)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()
                return
        now = self._clock()
        self._purge_mem(now)
        msgs = self._memory.get(key, (0.0, []))[1]
        msgs = (msgs + [msg])[-MAX_TURNS:]
        self._memory[key] = (now + self.ttl_seconds, msgs)
        self._memory.move_to_end(key)
        limit = max(0, int(self.max_sessions))
        while len(self._memory) > limit:
            self._memory.popitem(last=False)

    async def history(self, member_id, session_id: str) -> list[dict]:
        key = self._key(member_id, session_id)
        if self._redis_ready():
            try:
                raw = await self._redis.lrange(key, 0, -1)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()
                out: list[dict] = []
                for x in raw:
                    try:
                        out.append(json.loads(x))
                    except Exception:
                        continue
                return out
        entry = self._memory.get(key)
        if not entry:
            return []
        expires_at, msgs = entry
        if expires_at <= self._clock():
            self._memory.pop(key, None)
            return []
        self._memory.move_to_end(key)
        return list(msgs)

    async def clear(self, member_id, session_id: str) -> None:
        key = self._key(member_id, session_id)
        self._memory.pop(key, None)
        if self._redis_ready():
            try:
                await self._redis.delete(key)
            except Exception as e:
                self._mark_redis_failure(e)
            else:
                self._mark_redis_success()

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
