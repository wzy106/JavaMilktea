import unittest
from unittest.mock import AsyncMock, patch

import httpx

from chunking import chunk_id, chunk_markdown, content_version, split_text
from embeddings import EmbeddingClient, EmbeddingConfig, fake_embedding


class ChunkingTest(unittest.TestCase):
    def test_split_text_limits_and_overlap(self):
        text = "第一句话。第二句话。第三句话。第四句话。第五句话。第六句话。第七句话。" * 3
        chunks = split_text(text, chunk_size=40, overlap=10)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertLessEqual(len(c), 40)
        # 相邻块存在重叠（后一块开头包含前一块结尾的若干内容）
        self.assertTrue(any(chunks[i + 1][:5] in chunks[i] for i in range(len(chunks) - 1)))

    def test_empty_text(self):
        self.assertEqual(split_text("   \n\t "), [])
        self.assertEqual(split_text("短文本。"), ["短文本。"])

    def test_chunk_markdown_uses_headings(self):
        content = "开头一段说明。\n\n## 第一节\n第一节内容。\n\n### 小节\n小节内容。\n"
        chunks = chunk_markdown("规则文档", content, chunk_size=500)
        sections = [c["section"] for c in chunks]
        self.assertIn("规则文档", sections)
        self.assertTrue(any("第一节" in s for s in sections))
        self.assertTrue(any("小节" in s for s in sections))

    def test_chunk_id_is_deterministic_and_version_sensitive(self):
        text = "优惠券不可叠加使用。"
        v1 = content_version(text)
        v2 = content_version(text + "新增规则")
        self.assertNotEqual(v1, v2)
        a = chunk_id("KB002", v1, 0, text)
        b = chunk_id("KB002", v1, 0, text)
        c = chunk_id("KB002", v2, 0, text)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        # 修改文档版本会得到新 ID，旧块可被清理
        self.assertEqual(len(a), 36)  # UUID 字符串长度


class EmbeddingTest(unittest.IsolatedAsyncioTestCase):
    def test_fake_embedding_is_normalized(self):
        v = fake_embedding("奶茶", 1024)
        self.assertEqual(len(v), 1024)
        norm = sum(x * x for x in v) ** 0.5
        self.assertAlmostEqual(norm, 1.0, places=6)
        self.assertEqual(v, fake_embedding("奶茶", 1024))
        self.assertNotEqual(v, fake_embedding("咖啡", 1024))

    async def test_disabled_embedding_client_uses_fake(self):
        client = EmbeddingClient(EmbeddingConfig(dimension=64))
        try:
            vectors = await client.embed(["a", "b"])
            self.assertEqual(len(vectors), 2)
            self.assertEqual(len(vectors[0]), 64)
        finally:
            await client.aclose()

    def test_embedding_env_falls_back_to_llm_base_and_key(self):
        import os
        from unittest.mock import patch
        env = {
            "LLM_BASE_URL": "https://opencode.ai/inference/go/openai/v1",
            "LLM_API_KEY": "oc_sk_test",
            "EMBEDDING_BASE_URL": "",
            "EMBEDDING_API_KEY": "",
            "EMBEDDING_MODEL": "qwen3-embedding-8b",
            "EMBEDDING_DIMENSION": "1024",
            "EMBEDDING_SEND_DIMENSIONS": "true",
        }
        with patch.dict(os.environ, env, clear=False):
            cfg = EmbeddingConfig.from_env()
        self.assertEqual(cfg.base_url, "https://opencode.ai/inference/go/openai/v1")
        self.assertEqual(cfg.api_key, "oc_sk_test")
        self.assertEqual(cfg.model, "qwen3-embedding-8b")
        self.assertEqual(cfg.dimension, 1024)
        self.assertTrue(cfg.send_dimensions)

    async def test_real_embedding_request_and_response_order(self):
        calls = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            self.assertEqual(request.url.path, "/v1/embeddings")
            body = __import__("json").loads(request.content)
            self.assertEqual(body["dimensions"], 2)
            self.assertEqual(body["encoding_format"], "float")
            # 故意乱序返回，客户端应按 index 排序
            return httpx.Response(200, json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            })

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        cfg = EmbeddingConfig(base_url="http://emb.test/v1", api_key="k", model="m",
                              dimension=2, batch_size=8, send_dimensions=True)
        client = EmbeddingClient(cfg, http_client=http)
        try:
            vectors = await client.embed(["first", "second"])
        finally:
            await client.aclose()
            await http.aclose()
        self.assertEqual(calls["n"], 1)
        self.assertEqual(vectors[0], [1.0, 0.0])
        self.assertEqual(vectors[1], [0.0, 1.0])


if __name__ == "__main__":
    unittest.main()
