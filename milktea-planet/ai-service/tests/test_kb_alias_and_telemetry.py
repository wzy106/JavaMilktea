import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

import ingest as ingest_module
from ai_service import AiRuntime
from ingest import (
    find_prunable_collections,
    kb_collection_prefix,
    main as ingest_main,
    physical_collection_name,
    prune_old_collections,
    switch_alias_to,
    validate_ingest_counts,
)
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
        "deleted": [],
        "sample_payload": {},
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
        if method == "POST" and path.endswith("/points/scroll"):
            name = path.split("/")[2]
            payload = state["sample_payload"].get(name, {"embedding_mode": "real"})
            points = [{"id": "p1", "payload": payload}] if name in state["collections"] else []
            return httpx.Response(200, json={"result": {"points": points}})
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
            state["deleted"].append(name)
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


class IngestSafetyTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state, self.http = make_fake_qdrant()

    async def asyncTearDown(self):
        await self.http.aclose()

    def patch_store(self):
        def factory(*args, **kwargs):
            collection = kwargs.get("collection") or (args[0] if args else "milktea_kb_current")
            return QdrantVectorStore(collection=collection, http_client=self.http)
        return patch("ingest.QdrantVectorStore", new=factory)

    async def test_physical_name_cannot_equal_alias(self):
        with self.assertRaises(ValueError):
            physical_collection_name("milktea_kb_current", "current")
        self.assertEqual(physical_collection_name("milktea_kb_current", "v2"), "milktea_kb_v2")

    async def test_switch_alias_rejects_same_name_target(self):
        with self.assertRaises(ValueError):
            await switch_alias_to("milktea_kb_current", "milktea_kb_current")

    async def test_switch_alias_refuses_to_delete_alias_named_physical_collection(self):
        self.state["collections"] = {"milktea_kb_current": 5, "milktea_kb_v2": 6}
        self.state["aliases"] = {}
        with self.patch_store():
            with self.assertRaises(RuntimeError) as ctx:
                await switch_alias_to("milktea_kb_current", "milktea_kb_v2")
        self.assertIn("手工", str(ctx.exception))
        self.assertIn("milktea_kb_current", self.state["collections"])
        self.assertEqual(self.state["deleted"], [])
        self.assertEqual(self.state["aliases"], {})

    async def test_switch_alias_happy_path(self):
        self.state["collections"]["milktea_kb_v2"] = 6
        with self.patch_store():
            await switch_alias_to("milktea_kb_current", "milktea_kb_v2")
        self.assertEqual(self.state["aliases"]["milktea_kb_current"], "milktea_kb_v2")
        self.assertEqual(self.state["deleted"], [])

    async def test_switch_alias_refuses_fake_embedding_target(self):
        self.state["collections"]["milktea_kb_v2"] = 6
        self.state["sample_payload"]["milktea_kb_v2"] = {"embedding_mode": "fake"}
        with self.patch_store():
            with self.assertRaises(RuntimeError):
                await switch_alias_to("milktea_kb_current", "milktea_kb_v2")
        self.assertEqual(self.state["aliases"]["milktea_kb_current"], "milktea_kb_v1")

    async def test_prune_only_matches_version_prefix_and_requires_confirmation(self):
        self.state["collections"].update({
            "milktea_kb_v2": 6, "milktea_kb_v3": 6,
            "milktea_kb_ops": 1, "milktea_kb_v1_backup": 2,
            "milktea_kb_current": 0,
        })
        self.state["aliases"]["milktea_kb_current"] = "milktea_kb_v3"
        with self.patch_store():
            candidates = await find_prunable_collections("milktea_kb_current", keep="milktea_kb_v3")
            self.assertEqual(candidates, ["milktea_kb_v1", "milktea_kb_v2"])

            removed = await prune_old_collections("milktea_kb_current", keep="milktea_kb_v3",
                                                   confirm=False)
            self.assertEqual(removed, [])
            self.assertEqual(self.state["deleted"], [])
            self.assertIn("milktea_kb_v1", self.state["collections"])

            removed = await prune_old_collections("milktea_kb_current", keep="milktea_kb_v3",
                                                   confirm=True)
        self.assertEqual(removed, ["milktea_kb_v1", "milktea_kb_v2"])
        self.assertEqual(self.state["deleted"], ["milktea_kb_v1", "milktea_kb_v2"])
        for kept in ("milktea_kb_v3", "milktea_kb_ops", "milktea_kb_v1_backup", "milktea_kb_current"):
            self.assertIn(kept, self.state["collections"])

    async def test_prune_refuses_fake_target(self):
        self.state["collections"].update({"milktea_kb_v2": 6, "milktea_kb_v3": 6})
        self.state["aliases"]["milktea_kb_current"] = "milktea_kb_v3"
        self.state["sample_payload"]["milktea_kb_v3"] = {"embedding_mode": "fake"}
        with self.patch_store():
            with self.assertRaises(RuntimeError):
                await prune_old_collections("milktea_kb_current", keep="milktea_kb_v3", confirm=True)
        self.assertEqual(self.state["deleted"], [])

    async def test_cli_prune_old_requires_yes(self):
        self.state["collections"].update({"milktea_kb_v2": 6, "milktea_kb_v3": 6})
        self.state["aliases"]["milktea_kb_current"] = "milktea_kb_v1"
        with self.patch_store(), patch.object(
                sys, "argv", ["ingest.py", "--switch", "v3", "--prune-old"]):
            await ingest_main()
        self.assertEqual(self.state["aliases"]["milktea_kb_current"], "milktea_kb_v3")
        self.assertEqual(self.state["deleted"], [], "未加 --yes 时 --prune-old 只预览不删除")
        self.assertIn("milktea_kb_v1", self.state["collections"])
        self.assertIn("milktea_kb_v2", self.state["collections"])

        with self.patch_store(), patch.object(
                sys, "argv", ["ingest.py", "--switch", "v3", "--prune-old", "--yes"]):
            await ingest_main()
        self.assertEqual(self.state["deleted"], ["milktea_kb_v1", "milktea_kb_v2"])
        self.assertIn("milktea_kb_v3", self.state["collections"])

    async def test_validate_ingest_counts_uses_this_run_total(self):
        with self.assertRaises(RuntimeError):
            validate_ingest_counts(0, 0, "milktea_kb_v2")
        with self.assertRaises(RuntimeError):
            validate_ingest_counts(6, 5, "milktea_kb_v2")
        validate_ingest_counts(6, 6, "milktea_kb_v2")
        validate_ingest_counts(6, 20, "milktea_kb_v2")  # 集合含旧数据时允许 count > total

    async def test_main_rejects_collection_equal_alias(self):
        with patch.object(sys, "argv",
                          ["ingest.py", "--collection", "milktea_kb_current"]), \
             self.patch_store():
            with self.assertRaises(SystemExit):
                await ingest_main()
        self.assertEqual(self.state["alias_requests"], [])

    async def test_main_fake_embedding_never_switches_alias(self):
        class FakeEmbedder:
            def __init__(self, *args, **kwargs):
                self.config = SimpleNamespace(enabled=False, model="fake-embed", dimension=1024)

            async def embed(self, texts):
                return [[0.1] * 1024 for _ in texts]

            async def aclose(self):
                pass

        docs = [{"id": "KB001", "title": "会员积分", "content": "会员每消费 1 元积 1 分。", "tags": []}]
        with patch.object(sys, "argv", ["ingest.py", "--version", "v9"]), \
             patch.object(ingest_module, "KNOWLEDGE_BASE", docs), \
             patch("ingest.EmbeddingClient", new=FakeEmbedder), \
             self.patch_store():
            with self.assertRaises(RuntimeError):
                await ingest_main()
        self.assertIn("milktea_kb_v9", self.state["collections"])
        self.assertEqual(self.state["aliases"]["milktea_kb_current"], "milktea_kb_v1")
        self.assertEqual(self.state["alias_requests"], [])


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
