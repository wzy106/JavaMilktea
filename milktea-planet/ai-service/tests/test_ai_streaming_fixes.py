import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import ai_service
import llm_client
from ai_service import app, generate_answer
from llm_client import LLMError, LLMResult, LLMUsage
from prompts import REFUSAL_TEXT

CONTEXTS = [{"title": "优惠券使用规则", "content": "优惠券不可叠加使用，退款 1-3 个工作日到账。"}]


def parse_sse(text: str):
    events = []
    done_count = 0
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            done_count += 1
            continue
        events.append(json.loads(payload))
    return events, done_count


class FakeLLMClient:
    def __init__(self, chunks=None, error=None, chat_result=None):
        self.config = SimpleNamespace(enabled=True, model="fake-model")
        self.chunks = list(chunks or [])
        self.error = error
        self.chat_result = chat_result or LLMResult(text="正常回答 [1]", finish_reason="stop")
        self.stream_calls = 0
        self.chat_calls = 0

    async def stream_chat(self, messages, *, session_id=None, usage_out=None):
        self.stream_calls += 1
        for c in self.chunks:
            yield c
        if self.error is not None:
            raise self.error

    async def chat(self, messages, *, session_id=None):
        self.chat_calls += 1
        return self.chat_result


class AiStreamingFixTest(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {}, clear=False)
        self.env_patch.start()
        for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL",
                    "EMBEDDING_BASE_URL", "EMBEDDING_API_KEY"):
            os.environ.pop(key, None)
        os.environ["AI_SESSION_REDIS_ENABLED"] = "false"
        os.environ["AI_CACHE_REDIS_ENABLED"] = "false"
        os.environ["AI_REDIS_ENABLED"] = "false"
        os.environ["AI_RATE_LIMIT_ENABLED"] = "false"
        llm_client._llm_client = None
        ai_service._runtime = None
        self.kb_patch = patch.object(ai_service.AiRuntime, "active_kb_version",
                                     new=AsyncMock(return_value="milktea_kb_v1"))
        self.kb_patch.start()

    def tearDown(self):
        self.kb_patch.stop()
        llm_client._llm_client = None
        ai_service._runtime = None
        self.env_patch.stop()

    def test_cache_hit_stream_has_single_done_marker(self):
        fake = FakeLLMClient(chunks=["优惠券", "不可叠加使用。 [1]"])
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=(CONTEXTS, False, None, "hybrid"))), \
             patch("ai_service.get_llm_client", return_value=fake):
            with TestClient(app) as client:
                r1 = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                self.assertEqual(r1.status_code, 200)
                events1, done_count1 = parse_sse(r1.text)
                self.assertEqual(done_count1, 1)
                done1 = [e for e in events1 if e.get("type") == "done"][-1]
                self.assertFalse(done1["degraded"])
                self.assertFalse(done1["cached"])
                self.assertEqual(fake.stream_calls, 1)

                r2 = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                events2, done_count2 = parse_sse(r2.text)
                done2 = [e for e in events2 if e.get("type") == "done"][-1]
                self.assertEqual(done_count2, 1)
                self.assertTrue(done2["cached"])
                self.assertEqual(fake.stream_calls, 1, "第二次应命中缓存不再调用 LLM")
                self.assertIn('"type": "delta"', r2.text)

    def test_refusal_stream_has_single_done_marker(self):
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=([], False, None, "empty"))):
            with TestClient(app) as client:
                r = client.post("/api/rag/chat/stream", json={"question": "今天天气怎么样？"})
                self.assertEqual(r.status_code, 200)
                events, done_count = parse_sse(r.text)
                self.assertEqual(done_count, 1)
                done = [e for e in events if e.get("type") == "done"][-1]
                self.assertFalse(done["hit"])
                self.assertEqual(done["answer"], REFUSAL_TEXT)

    def test_error_stream_has_error_and_single_done_marker(self):
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(side_effect=RuntimeError("boom"))):
            with TestClient(app) as client:
                r = client.post("/api/rag/chat/stream", json={"question": "会员积分怎么算？"})
                self.assertEqual(r.status_code, 200)
                events, done_count = parse_sse(r.text)
                self.assertEqual(done_count, 1)
                self.assertTrue(any(e.get("type") == "error" for e in events))
                self.assertIn("data: [DONE]", r.text)

    def test_stream_deltas_are_sanitized_and_keep_newlines(self):
        fake = FakeLLMClient(chunks=[
            "第一行\n",
            "<script>alert(1)</script>",
            "第二行 <img src=x onerror=alert(2)>",
        ])
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=(CONTEXTS, False, None, "hybrid"))), \
             patch("ai_service.get_llm_client", return_value=fake):
            with TestClient(app) as client:
                r = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                events, done_count = parse_sse(r.text)
                self.assertEqual(done_count, 1)
                deltas = [e["content"] for e in events if e.get("type") == "delta"]
                joined = "".join(deltas)
                self.assertNotIn("<script", joined.lower())
                self.assertNotIn("onerror", joined.lower())
                self.assertIn("第一行\n", joined)
                self.assertIn("第二行", joined)
                done = [e for e in events if e.get("type") == "done"][-1]
                self.assertEqual(done["answer"], joined, "最终答案应与流式 delta 一致")
                self.assertFalse(done["degraded"])

    def test_truncated_stream_keeps_partial_marks_degraded_and_not_cached(self):
        fake = FakeLLMClient(chunks=["部分回答"],
                             error=LLMError("LLM 流式响应异常结束：缺少 [DONE] 标记", retryable=False))
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=(CONTEXTS, False, None, "hybrid"))), \
             patch("ai_service.get_llm_client", return_value=fake):
            with TestClient(app) as client:
                r1 = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                events1, done_count1 = parse_sse(r1.text)
                self.assertEqual(done_count1, 1)
                done1 = [e for e in events1 if e.get("type") == "done"][-1]
                self.assertTrue(done1["degraded"])
                self.assertEqual(done1["degraded_stage"], "llm")
                self.assertEqual(done1["answer"], "部分回答")
                self.assertEqual(fake.stream_calls, 1)

                r2 = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                events2, done_count2 = parse_sse(r2.text)
                done2 = [e for e in events2 if e.get("type") == "done"][-1]
                self.assertEqual(done_count2, 1)
                self.assertTrue(done2["degraded"])
                self.assertEqual(fake.stream_calls, 2, "截断回答不应被缓存")

    def test_stream_error_before_output_falls_back_to_mock_with_single_done(self):
        fake = FakeLLMClient(chunks=[],
                             error=LLMError("LLM 流式响应返回错误: quota exceeded", retryable=False))
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=(CONTEXTS, False, None, "hybrid"))), \
             patch("ai_service.get_llm_client", return_value=fake):
            with TestClient(app) as client:
                r = client.post("/api/rag/chat/stream", json={"question": "优惠券可以叠加吗？"})
                events, done_count = parse_sse(r.text)
                self.assertEqual(done_count, 1)
                done = [e for e in events if e.get("type") == "done"][-1]
                self.assertTrue(done["degraded"])
                self.assertIn("根据门店知识库", done["answer"])
                self.assertEqual(fake.stream_calls, 1)

    def test_non_stream_truncated_answer_not_returned_as_success(self):
        fake = FakeLLMClient(chat_result=LLMResult(text="被截断的回答", finish_reason="length",
                                                   usage=LLMUsage(10, 5)))
        with patch("ai_service.get_llm_client", return_value=fake):
            answer, degraded, stage = asyncio.run(generate_answer("优惠券可以叠加吗？", CONTEXTS))
        self.assertTrue(degraded)
        self.assertEqual(stage, "llm")
        self.assertNotEqual(answer, "被截断的回答")
        self.assertIn("根据门店知识库", answer)

    def test_non_stream_truncated_answer_not_cached(self):
        fake = FakeLLMClient(chat_result=LLMResult(text="被截断的回答", finish_reason="length",
                                                   usage=LLMUsage(10, 5)))
        with patch("ai_service._retrieve_contexts",
                   new=AsyncMock(return_value=(CONTEXTS, False, None, "hybrid"))), \
             patch("ai_service.get_llm_client", return_value=fake):
            with TestClient(app) as client:
                r1 = client.post("/api/rag/chat", json={"question": "优惠券可以叠加吗？"})
                self.assertTrue(r1.json()["degraded"])
                self.assertEqual(fake.chat_calls, 1)
                r2 = client.post("/api/rag/chat", json={"question": "优惠券可以叠加吗？"})
                self.assertTrue(r2.json()["degraded"])
                self.assertEqual(fake.chat_calls, 2, "截断回答不应写入缓存")


if __name__ == "__main__":
    unittest.main()
