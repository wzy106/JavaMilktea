import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import httpx

from evaluation.baseline import compare_with_baseline, load_baseline
from evaluation.embedding_cache import CachingEmbeddingClient
from evaluation.export_bad_cases import (
    build_candidates, candidate_from_feedback, candidate_from_history, feedback_query,
    history_query, normalize_question,
)
from evaluation.evaluate_guardrails import evaluate_rows as evaluate_guardrail_rows, load_cases
from evaluation.evaluate_generation import summarize_results as summarize_generation_results
from evaluation.evaluate_judge import (
    JUDGE_PROMPT_VERSION, build_judge_config, compute_agreement, parse_judge_json,
)
from evaluation.evaluate_streaming import _percentile, summarize_results as summarize_stream_results
from evaluation.gate_config import check_absolute, load_gate_config
from evaluation.report_summary import build_summary, render_markdown, write_summary
from trace import clear_trace_id, get_trace_id, log as trace_log, normalize_trace_id, set_trace_id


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


class GateConfigAndSummaryTest(unittest.TestCase):
    def test_check_absolute_with_dotted_metric(self):
        rules = {"hit_rate_min": 0.85, "abstain.false_abstain_rate_max": 0.10}
        self.assertEqual(check_absolute({"hit_rate": 0.9, "abstain": {"false_abstain_rate": 0.05}}, rules), [])
        fails = check_absolute({"hit_rate": 0.8, "abstain": {"false_abstain_rate": 0.2}}, rules)
        self.assertEqual(len(fails), 2)

    def test_gate_config_sections_exist(self):
        cfg = load_gate_config()
        for section in ("retrieval", "generation", "guardrails", "streaming", "judge"):
            self.assertIn(section, cfg)
            self.assertIn("absolute", cfg[section])

    def test_build_and_write_summary_markdown_and_json(self):
        report = {"total": 60, "hit_rate": 0.99, "abstain": {"abstain_recall": 0.95},
                  "by_category": {"a": {}}, "misses": []}
        base = {"compared": True, "deltas": {"hit_rate": -0.01}, "lines": ["hit_rate: 1.0 -> 0.99"], "failures": []}
        summary = build_summary("retrieval_eval", report, gate_passed=False,
                                failures=["hit_rate < 1.0"], baseline_result=base)
        md = render_markdown(summary)
        self.assertIn("FAIL", md)
        self.assertIn("hit_rate", md)
        self.assertNotIn("by_category", md)
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "retrieval_eval.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            jp, mp = write_summary(summary, report_path)
            self.assertTrue(jp.exists() and mp.exists())
            data = json.loads(jp.read_text(encoding="utf-8"))
            self.assertEqual(data["failures"], ["hit_rate < 1.0"])
            self.assertTrue(data["baseline"]["compared"])


class BadCaseExportTest(unittest.TestCase):
    def test_candidate_mapping_and_queries(self):
        fb = candidate_from_feedback({
            "feedback_id": 7, "chat_history_id": 9, "member_id": 1, "rating": -1,
            "comment": " 答非所问 ", "question": "优惠券能叠加吗", "answer": "旧回答",
            "hit": 1, "degraded": 0, "created_at": "2026-12-20T10:00:00",
        })
        self.assertEqual(fb["id"], "fb-7")
        self.assertEqual(fb["source"], "online_feedback")
        self.assertTrue(fb["needs_review"])
        self.assertEqual(fb["feedback_comment"], "答非所问")
        self.assertIsNone(fb["should_abstain"])
        hist = candidate_from_history({
            "chat_history_id": 10, "member_id": 1, "question": "会员积分怎么算",
            "answer": "降级回答", "hit": 1, "degraded": 1, "created_at": "x",
        }, "degraded")
        self.assertEqual(hist["id"], "ch-10")
        self.assertEqual(hist["source"], "chat_history_degraded")
        self.assertIn("INTERVAL 7 DAY", feedback_query(7, 10))
        self.assertIn("h.degraded = 1 OR h.hit = 0", history_query(7, 10, include_degraded=True, include_miss=True))
        self.assertIsNone(history_query(7, 10, include_degraded=False, include_miss=False))

    def test_build_candidates_dedupes_existing_and_duplicate_questions(self):
        fb_row = {"feedback_id": 1, "chat_history_id": 2, "member_id": 1, "rating": -1,
                  "comment": "", "question": "新问题？", "answer": "a", "hit": 1, "degraded": 0, "created_at": "x"}
        h_rows = [
            {"chat_history_id": 3, "member_id": 1, "question": "新问题？", "answer": "a", "hit": 0, "degraded": 0},
            {"chat_history_id": 4, "member_id": 1, "question": "会员积分怎么算？", "answer": "a", "hit": 0, "degraded": 0},
        ]
        out, stats = build_candidates(feedback_rows=[fb_row], history_rows=h_rows,
                                      existing_questions={normalize_question("会员积分怎么算？")})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["source"], "online_feedback")
        self.assertEqual(stats["duplicate_skipped"], 1)
        self.assertEqual(stats["existing_skipped"], 1)


class GuardrailEvalTest(unittest.TestCase):
    def test_all_guardrail_cases_pass(self):
        rows = load_cases(Path(__file__).resolve().parents[1] / "evaluation" / "guardrail_cases.jsonl")
        report = evaluate_guardrail_rows(rows)
        self.assertGreaterEqual(report["total"], 30)
        self.assertEqual(report["injection_block_recall"], 1.0)
        self.assertEqual(report["normal_false_positive_rate"], 0.0)
        self.assertEqual(report["failures"], [])


class GenerationEvalSummaryTest(unittest.TestCase):
    def test_errors_excluded_from_quality_metrics_and_citation_denominator(self):
        results = [
            # ok + 应拒答且正确拒答：计入 refusal_accuracy，不进 citation_rate 分母
            {"status": "ok", "should_abstain": True, "hit": False, "refusal_ok": True,
             "has_citation": False, "keyword_coverage": 0.0, "degraded": False,
             "latency_s": 1.0, "multi_turn": False},
            # ok + 有回答且带引用：计入 refusal_accuracy 与 citation_rate 分母/分子
            {"status": "ok", "should_abstain": False, "hit": True, "refusal_ok": True,
             "has_citation": True, "keyword_coverage": 1.0, "degraded": False,
             "latency_s": 2.0, "multi_turn": False},
            # ok + 有回答但没引用：进 citation_rate 分母、不进分子
            {"status": "ok", "should_abstain": False, "hit": True, "refusal_ok": True,
             "has_citation": False, "keyword_coverage": 1.0, "degraded": True,
             "latency_s": 3.0, "multi_turn": False},
            # error + should_abstain：不能因为 hit=false 被算作拒答成功
            {"status": "error:timeout", "should_abstain": True, "hit": False, "refusal_ok": None,
             "has_citation": False, "keyword_coverage": 0.0, "degraded": None,
             "latency_s": 0.0, "multi_turn": True},
            # error + 普通题：也不参与任何质量指标
            {"status": "error:500", "should_abstain": False, "hit": False, "refusal_ok": None,
             "has_citation": False, "keyword_coverage": 0.0, "degraded": None,
             "latency_s": 0.0, "multi_turn": False},
        ]
        report = summarize_generation_results(results)
        self.assertEqual(report["total"], 5)
        self.assertEqual(report["ok_total"], 3)
        self.assertEqual(report["errors"], 2)
        self.assertEqual(report["multi_turn_cases"], 1)
        self.assertEqual(report["refusal_accuracy"], 1.0)  # 3/3 ok，error 不混入
        self.assertEqual(report["citation_rate"], 0.5)     # 1/2 有回答的 ok 样本（拒答题不在分母）
        self.assertEqual(report["avg_keyword_coverage"], round(2 / 3, 3))
        self.assertEqual(report["degraded_rate"], round(1 / 3, 3))
        self.assertEqual(report["avg_latency_s"], 2.0)

    def test_all_error_samples_have_zero_quality_scores(self):
        results = [
            {"status": "error:boom", "should_abstain": True, "hit": False, "refusal_ok": None,
             "has_citation": False, "keyword_coverage": 0.0, "degraded": None,
             "latency_s": 0.0},
        ]
        report = summarize_generation_results(results)
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["ok_total"], 0)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["refusal_accuracy"], 0.0)
        self.assertEqual(report["citation_rate"], 0.0)

    def test_citation_rate_excludes_abstain_rows_only(self):
        results = [
            {"status": "ok", "should_abstain": True, "hit": False, "refusal_ok": True,
             "has_citation": False, "keyword_coverage": 0.0, "degraded": False, "latency_s": 0.0},
            {"status": "ok", "should_abstain": False, "hit": True, "refusal_ok": True,
             "has_citation": True, "keyword_coverage": 1.0, "degraded": False, "latency_s": 0.0},
        ]
        report = summarize_generation_results(results)
        self.assertEqual(report["citation_rate"], 1.0)


class StreamingAndJudgeTest(unittest.TestCase):
    def test_stream_summary(self):
        self.assertEqual(_percentile([1.0, 2.0, 3.0, 4.0], 0.95), 4.0)
        results = [
            {"has_done": True, "delta_count": 3, "ttft_s": 1.0, "total_s": 2.0, "degraded": False,
             "has_citation": True, "error": ""},
            {"has_done": False, "delta_count": 0, "ttft_s": 0.0, "total_s": 0.5, "degraded": False,
             "has_citation": False, "error": "timeout"},
        ]
        rep = summarize_stream_results(results)
        self.assertEqual(rep["total"], 2)
        self.assertEqual(rep["errors"], 1)
        self.assertEqual(rep["done_rate"], 0.5)
        self.assertEqual(rep["citation_rate"], 0.5)

    def test_parse_judge_json_variants(self):
        a = parse_judge_json('{"faithfulness": 4, "relevance": 5, "clarity": 3, "reason": "ok"}')
        self.assertEqual((a["faithfulness"], a["relevance"], a["clarity"]), (4, 5, 3))
        b = parse_judge_json('```json\n{"faithfulness": 5, "relevance": 4, "clarity": 5, "reason": "好"}\n```')
        self.assertEqual(b["faithfulness"], 5)
        c = parse_judge_json('评审结果：{"faithfulness": 9, "relevance": 0, "clarity": 3, "reason": "x"} 以上')
        self.assertEqual((c["faithfulness"], c["relevance"]), (5, 1))
        with self.assertRaises(ValueError):
            parse_judge_json("not json")
        with self.assertRaises(ValueError):
            parse_judge_json('{"faithfulness": 4}')

    def test_build_judge_config_falls_back_to_llm_env(self):
        import os
        from unittest.mock import patch
        env = {
            "LLM_BASE_URL": "http://llm.test/v1", "LLM_API_KEY": "k", "LLM_MODEL": "gen-model",
            "LLM_SESSION_HEADER": "x-opencode-session",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = build_judge_config()
        self.assertEqual(cfg.model, "gen-model")
        self.assertEqual(cfg.base_url, "http://llm.test/v1")
        self.assertEqual(cfg.api_key, "k")
        self.assertEqual(cfg.temperature, 0.0)
        self.assertEqual(cfg.session_header, "x-opencode-session")
        self.assertEqual(JUDGE_PROMPT_VERSION, "judge-2026-12-21-v1")

    def test_build_judge_config_honors_judge_env_and_override(self):
        import os
        from unittest.mock import patch
        env = {
            "LLM_BASE_URL": "http://llm.test/v1", "LLM_API_KEY": "k", "LLM_MODEL": "gen-model",
            "JUDGE_MODEL": "glm-5.3", "JUDGE_BASE_URL": "http://judge.test/v1",
            "JUDGE_API_KEY": "jk", "JUDGE_TEMPERATURE": "0.1", "JUDGE_MAX_TOKENS": "512",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = build_judge_config()
            overridden = build_judge_config("kimi-k3")
        self.assertEqual((cfg.model, cfg.base_url, cfg.api_key), ("glm-5.3", "http://judge.test/v1", "jk"))
        self.assertEqual((cfg.temperature, cfg.max_tokens), (0.1, 512))
        self.assertEqual(overridden.model, "kimi-k3")
        self.assertEqual(overridden.api_key, "jk")

    def test_compute_judge_agreement(self):
        results = [
            {"status": "ok", "scores": {"faithfulness": 5, "relevance": 4, "clarity": 5},
             "compare_scores": {"faithfulness": 5, "relevance": 4, "clarity": 4}},
            {"status": "ok", "scores": {"faithfulness": 4, "relevance": 5, "clarity": 4},
             "compare_scores": {"faithfulness": 4, "relevance": 5, "clarity": 4}},
            {"status": "ok", "scores": {"faithfulness": 4, "relevance": 4, "clarity": 4}},
        ]
        ag = compute_agreement(results)
        self.assertEqual(ag["compared_pairs"], 6)
        self.assertAlmostEqual(ag["exact_agreement_rate"], round(5 / 6, 3))
        self.assertAlmostEqual(ag["mean_abs_diff"], round(1 / 6, 3))
        self.assertEqual(ag["by_field"]["clarity"]["exact_agreement_rate"], 0.5)


class TraceTest(unittest.TestCase):
    def tearDown(self):
        clear_trace_id()

    def test_normalize_and_context_log(self):
        self.assertEqual(normalize_trace_id("trace-abc-123"), "trace-abc-123")
        gen = normalize_trace_id("<bad>")
        self.assertEqual(len(gen), 32)
        tid = set_trace_id("trace-eval-123456")
        self.assertEqual(tid, "trace-eval-123456")
        self.assertEqual(get_trace_id(), tid)
        buf = io.StringIO()
        with redirect_stdout(buf):
            trace_log("hello")
        self.assertIn("[trace=trace-eval-123456] hello", buf.getvalue())

    def test_llm_headers_carry_trace_id(self):
        from llm_client import LLMClient, LLMConfig
        cfg = LLMConfig(base_url="http://llm.test/v1", api_key="k", model="m", session_header="x-opencode-session")
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        client = LLMClient(cfg, http_client=http)
        set_trace_id("trace-llm-123456")
        headers = client._headers("sess-1")
        self.assertEqual(headers["X-Trace-Id"], "trace-llm-123456")
        self.assertEqual(headers["x-opencode-session"], "sess-1")
        # cleanup (sync test; transport client doesn't need real IO)
        import asyncio
        asyncio.run(client.aclose())


if __name__ == "__main__":
    unittest.main()
