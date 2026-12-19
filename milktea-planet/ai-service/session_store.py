"""
多轮会话存储（P5）：Redis 滑动窗口（按 memberId + sessionId 隔离），Redis 不可用时内存兜底。
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None

MAX_TURNS = 6               # 保留最近 6 条消息（3 轮对话）
TTL_SECONDS = 30 * 60
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def safe_session_id(session_id: str | None) -> str:
    """客户端可传 session_id，但必须满足白名单；缺失或非法时服务端生成。"""
    if isinstance(session_id, str) and _SESSION_ID_RE.fullmatch(session_id.strip()):
        return session_id.strip()
    return uuid.uuid4().hex[:16]


class SessionStore:
    def __init__(self, redis_url: str | None = None):
        self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._redis = None
        if aioredis is not None and os.getenv("AI_SESSION_REDIS_ENABLED", "true").lower() in ("1", "true", "yes", "on"):
            try:
                self._redis = aioredis.from_url(
                    self.redis_url, decode_responses=True,
                    socket_connect_timeout=1.0, socket_timeout=1.0,
                )
            except Exception as e:
                print(f"[WARN] SessionStore Redis 初始化失败，使用内存兜底：{e}")
        self._memory: dict[str, list[dict]] = {}

    @staticmethod
    def _key(member_id, session_id: str) -> str:
        return f"milktea:ai:session:{member_id}:{session_id}"

    async def append(self, member_id, session_id: str, role: str, content: str) -> None:
        msg = {"role": role, "content": (content or "")[:4000], "ts": int(time.time())}
        key = self._key(member_id, session_id)
        if self._redis is not None:
            try:
                await self._redis.rpush(key, json.dumps(msg, ensure_ascii=False))
                await self._redis.ltrim(key, -MAX_TURNS, -1)
                await self._redis.expire(key, TTL_SECONDS)
                return
            except Exception as e:
                print(f"[WARN] SessionStore Redis 读写失败，使用内存兜底（本次进程后续直接内存）：{e}")
                self._redis = None
        self._memory.setdefault(key, []).append(msg)
        self._memory[key] = self._memory[key][-MAX_TURNS:]

    async def history(self, member_id, session_id: str) -> list[dict]:
        key = self._key(member_id, session_id)
        if self._redis is not None:
            try:
                raw = await self._redis.lrange(key, 0, -1)
                return [json.loads(x) for x in raw]
            except Exception as e:
                print(f"[WARN] SessionStore Redis 读取失败，使用内存兜底（本次进程后续直接内存）：{e}")
                self._redis = None
        return list(self._memory.get(key, []))

    async def clear(self, member_id, session_id: str) -> None:
        key = self._key(member_id, session_id)
        if self._redis is not None:
            try:
                await self._redis.delete(key)
            except Exception:
                pass
        self._memory.pop(key, None)

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
