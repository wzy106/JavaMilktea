import os
import unittest
from unittest.mock import patch

from cache import AnswerCache
from rate_limit import TokenBucketLimiter
from session_store import SessionStore


class FakeClock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeRedis:
    def __init__(self):
        self.fail = False
        self.calls = 0
        self.kv = {}
        self.lists = {}
        self.expires = {}
        self.eval_result = 1
        self.closed = False

    def _maybe_fail(self):
        self.calls += 1
        if self.fail:
            raise ConnectionError("redis unavailable")

    async def get(self, key):
        self._maybe_fail()
        return self.kv.get(key)

    async def set(self, key, value, ex=None):
        self._maybe_fail()
        self.kv[key] = value

    async def rpush(self, key, value):
        self._maybe_fail()
        self.lists.setdefault(key, []).append(value)

    async def ltrim(self, key, start, end):
        self._maybe_fail()
        items = self.lists.get(key, [])
        if start < 0:
            start = max(0, len(items) + start)
        self.lists[key] = items[start:] if end == -1 else items[start:end + 1]

    async def expire(self, key, ttl):
        self._maybe_fail()
        self.expires[key] = ttl

    async def lrange(self, key, start, end):
        self._maybe_fail()
        return list(self.lists.get(key, []))

    async def delete(self, key):
        self._maybe_fail()
        self.lists.pop(key, None)
        self.kv.pop(key, None)

    async def eval(self, script, numkeys, key, capacity, refill, now_ms, ttl_ms):
        self._maybe_fail()
        return self.eval_result

    async def aclose(self):
        self.closed = True


def make_cache(clock, **kwargs):
    with patch.dict(os.environ, {"AI_CACHE_REDIS_ENABLED": "false"}, clear=False):
        cache = AnswerCache(clock=clock, **kwargs)
    cache._redis = FakeRedis()
    return cache


def make_sessions(clock, **kwargs):
    with patch.dict(os.environ, {"AI_SESSION_REDIS_ENABLED": "false"}, clear=False):
        store = SessionStore(clock=clock, **kwargs)
    store._redis = FakeRedis()
    return store


class AnswerCacheResilienceTest(unittest.IsolatedAsyncioTestCase):
    async def test_redis_failure_backoff_then_recovery(self):
        clock = FakeClock(1000.0)
        cache = make_cache(clock, retry_base_seconds=1.0, retry_max_seconds=30.0)
        redis = cache._redis

        await cache.set("k1", {"answer": "v1"})
        self.assertIn("k1", redis.kv)
        self.assertEqual((await cache.get("k1"))["answer"], "v1")

        redis.fail = True
        await cache.set("k2", {"answer": "v2"})
        self.assertIn("k2", cache._mem, "Redis 失败时写内存兜底")
        self.assertEqual(cache._redis_failures, 1)
        self.assertAlmostEqual(cache._redis_retry_at, 1001.0)
        self.assertIs(cache._redis, redis, "失败后不应丢弃 Redis 客户端")

        calls = redis.calls
        clock.advance(0.5)
        self.assertEqual((await cache.get("k2"))["answer"], "v2")
        self.assertEqual(redis.calls, calls, "冷却期内不访问 Redis")

        # 冷却结束但仍失败：指数退避 1s -> 2s
        clock.advance(0.6)
        self.assertEqual((await cache.get("k2"))["answer"], "v2")
        self.assertEqual(redis.calls, calls + 1)
        self.assertEqual(cache._redis_failures, 2)
        self.assertAlmostEqual(cache._redis_retry_at, clock.t + 2.0)

        # Redis 恢复：冷却后自动重试成功并重置退避
        redis.fail = False
        clock.advance(2.1)
        await cache.set("k3", {"answer": "v3"})
        self.assertIn("k3", redis.kv)
        self.assertEqual(cache._redis_failures, 0)
        self.assertEqual(cache._redis_retry_at, 0.0)
        self.assertEqual((await cache.get("k3"))["answer"], "v3")

    async def test_memory_ttl_and_capacity_lru(self):
        clock = FakeClock(1000.0)
        with patch.dict(os.environ, {"AI_CACHE_REDIS_ENABLED": "false"}, clear=False):
            cache = AnswerCache(ttl_seconds=10, clock=clock, max_memory_entries=2)
        self.assertIsNone(cache._redis)

        await cache.set("a", {"v": 1})
        clock.advance(1)
        await cache.set("b", {"v": 2})
        await cache.get("a")  # 命中更新 LRU 顺序
        clock.advance(1)
        await cache.set("c", {"v": 3})  # 超限淘汰最久未使用的 b
        self.assertNotIn("b", cache._mem)
        self.assertIn("a", cache._mem)
        self.assertIn("c", cache._mem)
        self.assertEqual((await cache.get("a"))["v"], 1)

        clock.advance(11)  # 超过 ttl=10
        self.assertIsNone(await cache.get("a"))
        self.assertNotIn("a", cache._mem)
        await cache.close()


class SessionStoreResilienceTest(unittest.IsolatedAsyncioTestCase):
    async def test_redis_failure_backoff_then_recovery(self):
        clock = FakeClock(2000.0)
        store = make_sessions(clock, retry_base_seconds=1.0, retry_max_seconds=30.0)
        redis = store._redis
        key = SessionStore._key(1, "s1")

        await store.append(1, "s1", "user", "hi")
        self.assertEqual(len(redis.lists[key]), 1)
        self.assertEqual(redis.expires[key], store.ttl_seconds)
        self.assertEqual((await store.history(1, "s1"))[0]["content"], "hi")

        redis.fail = True
        await store.append(1, "s1", "user", "fallback")
        self.assertEqual(store._redis_failures, 1)
        self.assertIs(store._redis, redis)
        self.assertEqual([m["content"] for m in await store.history(1, "s1")],
                         ["fallback"])

        calls = redis.calls
        clock.advance(0.5)
        self.assertEqual(len(await store.history(1, "s1")), 1)
        self.assertEqual(redis.calls, calls, "冷却期内不访问 Redis")

        redis.fail = False
        clock.advance(0.6)
        await store.append(1, "s1", "user", "recovered")
        self.assertEqual(store._redis_failures, 0)
        self.assertEqual(len(redis.lists[key]), 2)

    async def test_memory_ttl_refresh_expiry_and_capacity(self):
        clock = FakeClock(3000.0)
        with patch.dict(os.environ, {"AI_SESSION_REDIS_ENABLED": "false"}, clear=False):
            store = SessionStore(clock=clock, ttl_seconds=10, max_sessions=2)
        self.assertIsNone(store._redis)

        await store.append(1, "s", "user", "q1")
        clock.advance(6)
        await store.append(1, "s", "assistant", "a1")  # 刷新过期时间到 3016
        clock.advance(9)  # 3015
        self.assertEqual(len(await store.history(1, "s")), 2)
        clock.advance(2)  # 3017，过期
        self.assertEqual(await store.history(1, "s"), [])
        self.assertEqual(store._memory, {})

        # 容量上限：淘汰最久未使用会话
        clock2 = FakeClock(4000.0)
        with patch.dict(os.environ, {"AI_SESSION_REDIS_ENABLED": "false"}, clear=False):
            store2 = SessionStore(clock=clock2, ttl_seconds=100, max_sessions=2)
        await store2.append(1, "a", "user", "a")
        clock2.advance(1)
        await store2.append(1, "b", "user", "b")
        clock2.advance(1)
        await store2.history(1, "a")  # 访问 a，使 b 成为最久未使用
        clock2.advance(1)
        await store2.append(1, "c", "user", "c")
        self.assertNotIn(SessionStore._key(1, "b"), store2._memory)
        self.assertIn(SessionStore._key(1, "a"), store2._memory)
        self.assertIn(SessionStore._key(1, "c"), store2._memory)
        await store2.close()


class TokenBucketResilienceTest(unittest.IsolatedAsyncioTestCase):
    async def test_redis_failure_backoff_then_recovery(self):
        clock = FakeClock(5000.0)
        with patch.dict(os.environ, {"AI_REDIS_ENABLED": "false"}, clear=False):
            limiter = TokenBucketLimiter(clock=clock, retry_base_seconds=1.0,
                                         retry_max_seconds=30.0)
        redis = FakeRedis()
        redis.eval_result = 0
        limiter._redis = redis

        self.assertFalse(await limiter.allow("k", capacity=1, refill_per_sec=1))
        self.assertEqual(redis.calls, 1)

        redis.fail = True
        redis.eval_result = 1
        self.assertTrue(await limiter.allow("k", capacity=1, refill_per_sec=1))
        self.assertEqual(limiter._redis_failures, 1)
        self.assertIs(limiter._redis, redis)
        calls = redis.calls
        clock.advance(0.5)
        self.assertFalse(await limiter.allow("k", capacity=1, refill_per_sec=1))
        self.assertEqual(redis.calls, calls, "冷却期内不访问 Redis")

        redis.fail = False
        clock.advance(0.6)
        self.assertTrue(await limiter.allow("k", capacity=1, refill_per_sec=1))
        self.assertEqual(limiter._redis_failures, 0)
        self.assertEqual(limiter._redis_retry_at, 0.0)

    async def test_memory_idle_cleanup_and_capacity_eviction(self):
        clock = FakeClock(6000.0)
        with patch.dict(os.environ, {"AI_REDIS_ENABLED": "false"}, clear=False):
            limiter = TokenBucketLimiter(clock=clock, max_memory_keys=2,
                                         memory_idle_seconds=1.0)
        self.assertTrue(await limiter.allow("k1", capacity=5, refill_per_sec=0))
        clock.advance(0.5)
        self.assertTrue(await limiter.allow("k2", capacity=5, refill_per_sec=0))
        clock.advance(0.1)
        self.assertTrue(await limiter.allow("k1", capacity=5, refill_per_sec=0))  # 刷新 k1 时间戳
        clock.advance(0.1)
        self.assertTrue(await limiter.allow("k3", capacity=5, refill_per_sec=0))
        self.assertNotIn("k2", limiter._mem, "超限淘汰最旧 ts 条目")
        self.assertIn("k1", limiter._mem)
        self.assertIn("k3", limiter._mem)

        clock.advance(2.0)  # 空闲超过 1s，触发清理
        self.assertTrue(await limiter.allow("k4", capacity=5, refill_per_sec=0))
        self.assertNotIn("k1", limiter._mem)
        self.assertNotIn("k3", limiter._mem)
        self.assertIn("k4", limiter._mem)
        await limiter.close()


if __name__ == "__main__":
    unittest.main()
