import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from llm_client import LLMClient, LLMConfig, LLMError


class FailingStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b'data: {"choices":[{"delta":{"content":"half"}}]}\n\n'
        raise httpx.ReadError("connection reset")

    async def aclose(self):
        pass


class LLMClientTest(unittest.IsolatedAsyncioTestCase):
    def make_client(self, handler, **config_kwargs):
        self.config = LLMConfig(
            base_url="http://llm.test/v1",
            api_key="test-key",
            model="test-model",
            max_retries=config_kwargs.pop("max_retries", 2),
            **config_kwargs,
        )
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.client = LLMClient(self.config, http_client=self.http)
        return self.client

    async def asyncTearDown(self):
        if hasattr(self, "client"):
            await self.client.aclose()
        if hasattr(self, "http"):
            await self.http.aclose()

    async def test_chat_success(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer test-key")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "test-model")
            self.assertFalse(body["stream"])
            return httpx.Response(200, json={
                "choices": [{"message": {"role": "assistant", "content": " 你好 "}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            })

        self.make_client(handler)
        result = await self.client.chat([{"role": "user", "content": "hi"}])

        self.assertEqual(result.text, "你好")
        self.assertEqual(result.usage.total_tokens, 15)
        self.assertEqual(result.finish_reason, "stop")

    async def test_chat_retries_429_then_succeeds(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(429, json={"error": {"message": "rate limited"}})
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            })

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            result = await self.client.chat([{"role": "user", "content": "hi"}])

        self.assertEqual(result.text, "ok")
        self.assertEqual(calls["n"], 2)

    async def test_chat_does_not_retry_400(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(400, json={"error": {"message": "bad request"}})

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            with self.assertRaises(LLMError) as ctx:
                await self.client.chat([{"role": "user", "content": "hi"}])

        self.assertEqual(ctx.exception.status, 400)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(calls["n"], 1)

    async def test_stream_chat_yields_tokens(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.assertTrue(body["stream"])
            content = (
                'data: {"choices":[{"delta":{"role":"assistant","content":""}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"好"}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                'data: [DONE]\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler)
        chunks = [c async for c in self.client.stream_chat([{"role": "user", "content": "hi"}])]
        self.assertEqual("".join(chunks), "你好")

    async def test_stream_does_not_retry_after_partial_output(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=FailingStream())

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            got = []
            with self.assertRaises(LLMError):
                async for chunk in self.client.stream_chat([{"role": "user", "content": "hi"}]):
                    got.append(chunk)

        self.assertEqual(got, ["half"])
        self.assertEqual(calls["n"], 1, "已输出部分内容后不应重试")

    async def test_disabled_config_raises(self):
        config = LLMConfig(base_url="", api_key="", model="x")
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
        client = LLMClient(config, http_client=http)
        try:
            self.assertFalse(config.enabled)
            with self.assertRaises(LLMError):
                await client.chat([{"role": "user", "content": "hi"}])
        finally:
            await client.aclose()
            await http.aclose()


if __name__ == "__main__":
    unittest.main()
