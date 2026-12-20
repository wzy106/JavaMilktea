import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from evaluation.baseline import compare_with_baseline, load_baseline
from evaluation.embedding_cache import CachingEmbeddingClient


class BaselineCompareTest(unittest.TestCase):
    def test_no_baseline_skips(self):
        res = compare_with_baseline({"total": 60}, None, max_drop={"hit_rate": 0.03})
        self.assertFalse(res["compared"])
        self.assertEqual(res["failures"], [])

    def test_matching_metrics_pass_and_include_nested_path(self):
        baseline = {"total": 60, "hit_rate": 1.0, "abstain": {"abstain_recall": 1.0}}
        report = {"total": 60, "hit_rate": 0.98, "abstain": {"abstain_recall": 0.95}}
        res = compare_with_baseline(
            report, baseline,
            max_drop={"hit_rate": 0.03, "abstain.abstain_recall": 0.10},
        )
        self.assertTrue(res["compared"])
        self.assertEqual(res["failures"], [])
        self.assertAlmostEqual(res["deltas"]["hit_rate"], -0.02)

    def test_drop_beyond_tolerance_fails(self):
        baseline = {"total": 60, "mrr": 0.99}
        report = {"total": 60, "mrr": 0.90}
        res = compare_with_baseline(report, baseline, max_drop={"mrr": 0.05})
        self.assertTrue(any("mrr" in f for f in res["failures"]))

    def test_rise_beyond_tolerance_fails(self):
        baseline = {"total": 60, "degraded_rate": 0.0}
        report = {"total": 60, "degraded_rate": 0.2}
        res = compare_with_baseline(report, baseline, max_rise={"degraded_rate": 0.05})
        self.assertTrue(any("degraded_rate" in f for f in res["failures"]))

    def test_total_mismatch_fails_by_default_but_can_be_skipped(self):
        baseline = {"total": 36, "hit_rate": 1.0}
        report = {"total": 60, "hit_rate": 1.0}
        strict = compare_with_baseline(report, baseline, max_drop={"hit_rate": 0.03})
        self.assertFalse(strict["compared"])
        self.assertTrue(strict["failures"])
        loose = compare_with_baseline(report, baseline, max_drop={"hit_rate": 0.03},
                                      total_mismatch_fails=False)
        self.assertEqual(loose["failures"], [])

    def test_load_baseline_missing_returns_none(self):
        self.assertIsNone(load_baseline(None))
        self.assertIsNone(load_baseline(Path("/nonexistent/baseline.json")))


class _FakeInner:
    def __init__(self):
        self.config = SimpleNamespace(model="m", dimension=3, send_dimensions=False)
        self.calls = []
        self.closed = False

    async def embed(self, texts):
        self.calls.append(list(texts))
        return [[float(len(t)), 0.0, 1.0] for t in texts]

    async def aclose(self):
        self.closed = True


class EmbeddingCacheTest(unittest.IsolatedAsyncioTestCase):
    async def test_second_call_and_new_instance_reuse_disk_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "embeddings.json"
            inner1 = _FakeInner()
            client1 = CachingEmbeddingClient(inner1, cache_file)
            v1 = await client1.embed(["你好", "会员积分"])
            v2 = await client1.embed(["你好"])
            self.assertEqual(v1[0], v2[0])
            self.assertEqual(len(inner1.calls), 1)
            self.assertEqual(inner1.calls[0], ["你好", "会员积分"])
            await client1.aclose()
            self.assertTrue(inner1.closed)
            self.assertTrue(cache_file.exists())

            inner2 = _FakeInner()
            client2 = CachingEmbeddingClient(inner2, cache_file)
            v3 = await client2.embed(["你好", "会员积分"])
            self.assertEqual(v1, v3)
            self.assertEqual(inner2.calls, [])
            self.assertEqual(client2.misses, 0)
            await client2.aclose()

    async def test_cache_key_differs_by_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "embeddings.json"
            inner = _FakeInner()
            client = CachingEmbeddingClient(inner, cache_file)
            await client.embed(["同一个问题"])
            inner.config.model = "m2"
            await client.embed(["同一个问题"])
            self.assertEqual(len(inner.calls), 2)
            await client.aclose()


if __name__ == "__main__":
    unittest.main()
