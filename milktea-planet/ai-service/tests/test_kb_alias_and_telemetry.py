import json
import unittest
from types import SimpleNamespace

import httpx

from ai_service import AiRuntime
from ingest import kb_collection_prefix, physical_collection_name
from telemetry import (
    AI_LLM_USAGE_ESTIMATED,
    estimate_tokens,
    record_llm_usage,
)
from vector_store import QdrantVectorStore, VectorStoreError


def make_fake_qdrant():
    state = {
        "collections": {"milktea_kb_v1": 6},
        "aliases": {"milktea_kb_current": "milktea_kb_v1"},
        "dimensions": {"milktea_kb_v1": 1024},
        "created": [],
        "alias_requests": [],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if method == "GET" and path == "/aliases":
            return httpx.Response(200, json={"result": {"aliases": [
                {"alias_name": a, "collection_name": c} for a, c in state["aliases"].items()
            ]}})
        if method == "GET" and path == "/collections":
            return httpx.Response(200, json={"result": {"collections": [
                {"name": n} for n in state["collections"]
            ]}})
        if method == "POST" and path == "/collections/aliases":
            body = json.loads(request.content)
            state["alias_requests"].append(body)
            for action in body.get("actions", []):
                if "delete_alias" in action:
                    state["aliases"].pop(action["delete_alias"]["alias_name"], None)
                if "create_alias" in action:
                    a = action["create_alias"]
                    state["aliases"][a["alias_name"]] = a["collection_name"]
            return httpx.Response(200, json={"result": True})
        if method == "GET" and path.startswith("/collections/"):
            name = path.split("/")[2]
            if name not in state["collections"]:
                return httpx.Response(404, json={"status": {"error": "Not found"}})
            return httpx.Response(200, json={"result": {
                "points_count": state["collections"][name],
                "config": {"params": {"vectors": {"size": state["dimensions"].get(name, 1024)}}},
            }})
        if method == "DELETE" and path.startswith("/collections/") and path.count("/") == 2:
            name = path.split("/")[2]
            state["collections"].pop(name, None)
            return httpx.Response(200, json={"result": True})
        if method == "PUT" and path.startswith("/collections/") and path.count("/") == 2:
            name = path.split("/")[2]
            state["collections"][name] = 0
            state["dimensions"][name] = 1024
            body = json.loads(request.content)
            state.setdefault("created", []).append((name, body))
            return httpx.Response(200, json={"result": True})
        if method == "PUT" and "/index" in path:
            return httpx.Response(200, json={"result": True})
        if method == "POST" and path.endswith("/points/delete"):
            return httpx.Response(200, json={"result": True})
        if method == "PUT" and path.endswith("/points"):
            name = state["aliases"].get(path.split("/")[2], path.split("/")[2])
            body = json.loads(request.content)
            state["collections"][name] = state["collections"].get(name, 0) + len(body.get("points", []))
            return httpx.Response(200, json={"result": True})
        if method == "POST" and path.endswith("/points/search"):
            name = state["aliases"].get(path.split("/")[2], path.split("/")[2])
            if name not in state["collections"]:
                return httpx.Response(404, json={"status": {"error": "Not found"}})
            return httpx.Response(200, json={"result": [
                {"id": "p1", "score": 0.8, "payload": {"doc_id": "KB001", "content": "x"}}
            ]})
        return httpx.Response(404, json={"unexpected": f"{method} {path}"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://qdrant.test")
    return state, client


class IngestNamingTest(unittest.TestCase):
    def test_physical_collection_name(self):
        self.assertEqual(physical_collection_name("milktea_kb_current", "v2"), "milktea_kb_v2")
        self.assertEqual(physical_collection_name("custom_kb", "2026-12"), "custom_kb_2026-12")

    def test_physical_collection_name_requires_version(self):
        with self.assertRaises(ValueError):
            physical_collection_name("milktea_kb_current", "")

    def test_kb_collection_prefix(self):
        self.assertEqual(kb_collection_prefix("milktea_kb_current"), "milktea_kb_")
        self.assertEqual(kb_collection_prefix("custom_kb"), "custom_kb_")


class QdrantAliasTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state, self.http = make_fake_qdrant()
        self.store = QdrantVectorStore(collection="milktea_kb_current", http_client=self.http)

    async def asyncTearDown(self):
        await self.http.aclose()

    async def test_alias_resolution_and_count(self):
        self.assertEqual(await self.store.get_alias_target(), "milktea_kb_v1")
        self.assertEqual(await self.store.resolve_collection(), "milktea_kb_v1")
        self.assertEqual(await self.store.count(), 6)

    async def test_ensure_collection_follows_alias_target(self):
        await self.store.ensure_collection()

        self.assertEqual(self.state["created"], [])
        self.assertEqual(self.store.collection, "milktea_kb_current")

    async def test_switch_alias_atomic_and_idempotent(self):
        self.state["collections"]["milktea_kb_v2"] = 6
        await self.store.switch_alias("milktea_kb_current", "milktea_kb_v2")

        self.assertEqual(self.state["aliases"]["milktea_kb_current"], "milktea_kb_v2")
        actions = self.state["alias_requests"][0]["actions"]
        self.assertIn({"delete_alias": {"alias_name": "milktea_kb_current"}}, actions)
        self.assertIn({"create_alias": {"collection_name": "milktea_kb_v2",
                                        "alias_name": "milktea_kb_current"}}, actions)

        await self.store.switch_alias("milktea_kb_current", "milktea_kb_v2")
        self.assertEqual(len(self.state["alias_requests"]), 1, "指向相同目标时不应重复请求")

    async def test_switch_alias_creates_when_absent(self):
        self.state["aliases"].clear()
        self.state["collections"].pop("milktea_kb_v1")

        await self.store.switch_alias("milktea_kb_current", "milktea_kb_v2")

        actions = self.state["alias_requests"][0]["actions"]
        self.assertEqual(actions, [{"create_alias": {
            "collection_name": "milktea_kb_v2", "alias_name": "milktea_kb_current"}}])

    async def test_ensure_collection_creates_missing_physical_collection(self):
        store = QdrantVectorStore(collection="milktea_kb_v2", http_client=self.http)

        await store.ensure_collection()

        self.assertIn("milktea_kb_v2", self.state["collections"])
        created = [c for c in self.state["created"] if c[0] == "milktea_kb_v2"]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0][1]["vectors"]["size"], 1024)

    async def test_dimension_mismatch_raises(self):
        self.state["dimensions"]["milktea_kb_v1"] = 768

        with self.assertRaises(VectorStoreError):
            await self.store.ensure_collection()

    async def test_delete_collection(self):
        await self.store.delete_collection("milktea_kb_v1")
        self.assertNotIn("milktea_kb_v1", self.state["collections"])

    async def test_search_and_upsert_via_alias_name(self):
        hits = await self.store.search([0.1, 0.2], top_k=3, visibility="public")
        self.assertEqual(hits[0].chunk_id, "p1")
        self.assertAlmostEqual(hits[0].score, 0.8)

        await self.store.upsert([{"id": "p1", "vector": [0.1, 0.2], "payload": {}}])
        self.assertEqual(self.state["collections"]["milktea_kb_v1"], 7)


class TelemetryEstimateTest(unittest.TestCase):
    def test_estimate_tokens(self):
        self.assertEqual(estimate_tokens(""), 0)
        self.assertEqual(estimate_tokens("你好世界"), 4)
        self.assertEqual(estimate_tokens("abcdefgh"), 2)
        self.assertEqual(estimate_tokens("你好 abcd"), 3)

    def test_record_llm_usage_marks_estimated(self):
        model = "unit-test-model"
        before_tokens = 0.0
        try:
            before_tokens = AI_LLM_USAGE_ESTIMATED.labels(model=model, type="prompt")._value.get()
        except Exception:
            pass
        record_llm_usage(model, 12, 5, estimated=True)
        after = AI_LLM_USAGE_ESTIMATED.labels(model=model, type="prompt")._value.get()
        self.assertEqual(after - before_tokens, 12.0)


class ActiveKbVersionTest(unittest.IsolatedAsyncioTestCase):
    async def test_prefers_alias_target(self):
        runtime = AiRuntime.__new__(AiRuntime)
        runtime._kb_alias_cache = None

        async def get_alias_target():
            return "milktea_kb_v2"

        runtime.vector_store = SimpleNamespace(get_alias_target=get_alias_target)
        self.assertEqual(await runtime.active_kb_version(), "milktea_kb_v2")

        # 第二次命中短时缓存，不再访问 Qdrant
        async def boom():
            raise AssertionError("should use cache")

        runtime.vector_store = SimpleNamespace(get_alias_target=boom)
        self.assertEqual(await runtime.active_kb_version(), "milktea_kb_v2")

    async def test_falls_back_to_env_when_alias_unavailable(self):
        runtime = AiRuntime.__new__(AiRuntime)
        runtime._kb_alias_cache = None

        async def boom():
            raise RuntimeError("qdrant down")

        runtime.vector_store = SimpleNamespace(get_alias_target=boom)
        self.assertTrue((await runtime.active_kb_version()).startswith("v"))


if __name__ == "__main__":
    unittest.main()
