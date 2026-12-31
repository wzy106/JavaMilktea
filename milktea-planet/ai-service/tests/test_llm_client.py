import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from llm_client import LLMClient, LLMConfig, LLMError, LLMUsage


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

    async def test_stream_chat_parses_usage_chunk_when_present(self):
        def handler(request: httpx.Request) -> httpx.Response:
            content = (
                'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"好"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":18,"completion_tokens":2}}\n\n'
                'data: [DONE]\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler, stream_include_usage=True)
        usage = LLMUsage()
        chunks = [c async for c in self.client.stream_chat(
            [{"role": "user", "content": "hi"}], usage_out=usage)]
        self.assertEqual("".join(chunks), "你好")
        self.assertEqual(usage.prompt_tokens, 18)
        self.assertEqual(usage.completion_tokens, 2)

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

    async def test_stream_missing_done_raises_not_retryable(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            content = (
                'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            got = []
            with self.assertRaises(LLMError) as ctx:
                async for chunk in self.client.stream_chat([{"role": "user", "content": "hi"}]):
                    got.append(chunk)

        self.assertEqual(got, ["你"])
        self.assertFalse(ctx.exception.retryable)
        self.assertIn("[DONE]", str(ctx.exception))
        self.assertEqual(calls["n"], 1)

    async def test_stream_error_chunk_raises_and_redacts_key(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            content = (
                'data: {"choices":[{"delta":{"content":"部分"}}]}\n\n'
                'data: {"error":{"message":"invalid key test-key"}}\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            got = []
            with self.assertRaises(LLMError) as ctx:
                async for chunk in self.client.stream_chat([{"role": "user", "content": "hi"}]):
                    got.append(chunk)

        self.assertEqual(got, ["部分"])
        self.assertFalse(ctx.exception.retryable)
        self.assertIn("invalid key", str(ctx.exception))
        self.assertNotIn("test-key", str(ctx.exception))
        self.assertEqual(calls["n"], 1)

    async def test_stream_finish_reason_length_raises(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            content = (
                'data: {"choices":[{"delta":{"content":"被截断"}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":3}}\n\n'
                'data: [DONE]\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler)
        with patch("llm_client.asyncio.sleep", new=AsyncMock()):
            got = []
            with self.assertRaises(LLMError) as ctx:
                async for chunk in self.client.stream_chat([{"role": "user", "content": "hi"}]):
                    got.append(chunk)

        self.assertEqual(got, ["被截断"])
        self.assertFalse(ctx.exception.retryable)
        self.assertIn("length", str(ctx.exception))
        self.assertEqual(calls["n"], 1)

    async def test_stream_finish_stop_then_usage_then_done_is_ok(self):
        def handler(request: httpx.Request) -> httpx.Response:
            content = (
                'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":2}}\n\n'
                'data: [DONE]\n\n'
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

        self.make_client(handler)
        usage = LLMUsage()
        chunks = [c async for c in self.client.stream_chat(
            [{"role": "user", "content": "hi"}], usage_out=usage)]
        self.assertEqual("".join(chunks), "你")
        self.assertEqual((usage.prompt_tokens, usage.completion_tokens), (7, 2))

    async def test_stream_error_response_redacts_api_key(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "bad key test-key"}})

        self.make_client(handler)
        with self.assertRaises(LLMError) as ctx:
            await self.client.chat([{"role": "user", "content": "hi"}])
        self.assertNotIn("test-key", str(ctx.exception))
        self.assertIn("***", str(ctx.exception))


    async def test_opencode_go_session_header_and_no_stream_options(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["user_agent"] = request.headers.get("user-agent")
            seen["session"] = request.headers.get("x-opencode-session")
            body = json.loads(request.content)
            seen["stream"] = body.get("stream")
            if body.get("stream"):
                return httpx.Response(
                    200, headers={"content-type": "text/event-stream"},
                    content=b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n')
            return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

        config = LLMConfig(
            base_url="https://opencode.ai/inference/go/openai/v1", api_key="oc_sk_test",
            model="deepseek-v4.1-flash", user_agent="milktea-planet-ai/0.7.0",
            session_header="x-opencode-session", stream_include_usage=False,
        )
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = LLMClient(config, http_client=http)
        try:
            await client.chat([{"role": "user", "content": "ping"}], session_id="milktea-planet-1-default")
            self.assertEqual(seen["user_agent"], "milktea-planet-ai/0.7.0")
            self.assertEqual(seen["session"], "milktea-planet-1-default")

            chunks = [c async for c in client.stream_chat([{"role": "user", "content": "ping"}],
                                                          session_id="milktea-planet-1-default")]
            self.assertEqual("".join(chunks), "ok")
            self.assertTrue(seen["stream"])
        finally:
            await client.aclose()
            await http.aclose()

    async def test_stream_options_omitted_when_disabled(self):
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content))
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  content=b'data: {"choices":[{"delta":{"content":"x"}}]}\n\ndata: [DONE]\n\n')

        config = LLMConfig(base_url="http://llm.test/v1", api_key="k", model="m", stream_include_usage=False)
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = LLMClient(config, http_client=http)
        try:
            _ = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
            self.assertNotIn("stream_options", captured)
        finally:
            await client.aclose()
            await http.aclose()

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
