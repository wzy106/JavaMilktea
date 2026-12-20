"""
检索评估脚本（P4）
用法（在 ai-service/ 下）：
  python evaluation/evaluate_retrieval.py --gate
  python evaluation/evaluate_retrieval.py --concurrency 4 --no-baseline --report /tmp/retrieval_eval.json
环境：需要 QDRANT_URL 指向已入库的 Qdrant，以及 EMBEDDING_*（或复用 LLM_*）配置；未配置时使用确定性伪向量（离线 mock）。
特性：
- `--concurrency`：并发执行多行评估（默认 4，可用 EVAL_CONCURRENCY 覆盖）
- Embedding 磁盘缓存：默认 evaluation/.cache/embeddings.json（--no-cache 可关），重复评估毫秒级命中
- `--gate`：同时检查绝对阈值与相对基线（evaluation/baselines/retrieval_eval.json）的回退
指标：Hit Rate@K / Recall@K / MRR@K / NDCG@K / 拒答正确率（should_abstain 行）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bm25_index import Bm25Index  # noqa: E402
from embeddings import EmbeddingClient  # noqa: E402
from evaluation.baseline import compare_with_baseline, load_baseline  # noqa: E402
from evaluation.embedding_cache import CachingEmbeddingClient  # noqa: E402
from evaluation.gate_config import check_absolute, load_gate_config  # noqa: E402
from evaluation.metrics import (  # noqa: E402
    abstain_accuracy, hit_rate_at_k, mrr_at_k, ndcg_mean_at_k, recall_at_k,
)
from evaluation.report_summary import build_summary, write_summary  # noqa: E402
from retrieval import HybridRetriever, build_local_chunks  # noqa: E402
from vector_store import QdrantVectorStore  # noqa: E402

# 门禁阈值主配置在 evaluation/gate_thresholds.json；以下为配置缺失时的兜底
DEFAULT_RETRIEVAL_ABS = {
    "hit_rate_min": 0.85,
    "abstain.false_abstain_rate_max": 0.10,
    "abstain.abstain_recall_min": 0.80,
}
RETRIEVAL_MAX_DROP = {
    "hit_rate": 0.03,
    "recall": 0.05,
    "mrr": 0.05,
    "ndcg": 0.05,
    "abstain.abstain_recall": 0.10,
}
RETRIEVAL_MAX_RISE = {
    "abstain.false_abstain_rate": 0.05,
}


def load_dataset(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


async def run_eval(rows: list[dict], k: int, *, concurrency: int = 4,
                   cache_file: str | Path | None = None) -> tuple[list[dict], dict]:
    raw_embedder = EmbeddingClient()
    embedder = CachingEmbeddingClient(raw_embedder, cache_file) if cache_file else raw_embedder
    store = QdrantVectorStore(dimension=embedder.config.dimension)
    bm25 = Bm25Index()
    bm25.build(build_local_chunks())
    retriever = HybridRetriever(embedder=embedder, vector_store=store, bm25=bm25)
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def evaluate_row(row: dict) -> dict:
        async with semaphore:
            res = await retriever.retrieve(row["question"], history=row.get("history") or [],
                                           visibility="public", top_n=k)
        retrieved_ids: list[str] = []
        for h in res.hits:
            doc_id = h.payload.get("doc_id")
            if doc_id and doc_id not in retrieved_ids:
                retrieved_ids.append(doc_id)
        return {
            **row,
            "retrieved_docs": retrieved_ids,
            "retrieved": retrieved_ids,
            "relevant": row.get("relevant_doc_ids", []),
            "route": res.route,
            "degraded": res.degraded,
            "degraded_stage": res.degraded_stage,
            "rewritten_query": res.rewritten_query,
            "context_titles": [c.get("title") for c in res.contexts],
        }

    try:
        evaluated = list(await asyncio.gather(*(evaluate_row(row) for row in rows)))
    finally:
        await store.aclose()
        await embedder.aclose()
    if isinstance(embedder, CachingEmbeddingClient):
        print(f"[cache] Embedding 命中 {embedder.hits} 条，新请求 {embedder.misses} 条")
    return evaluated, summarize(evaluated, k)


def summarize(rows: list[dict], k: int) -> dict:
    report = {
        "k": k,
        "total": len(rows),
        "hit_rate": round(hit_rate_at_k(rows, k), 4),
        "recall": round(recall_at_k(rows, k), 4),
        "mrr": round(mrr_at_k(rows, k), 4),
        "ndcg": round(ndcg_mean_at_k(rows, k), 4),
        "abstain": abstain_accuracy(rows, k),
        "by_category": {},
        "misses": [],
    }
    categories = sorted({r.get("category", "未分类") for r in rows})
    for cat in categories:
        sub = [r for r in rows if r.get("category", "未分类") == cat]
        report["by_category"][cat] = {
            "total": len(sub),
            "hit_rate": round(hit_rate_at_k(sub, k), 3),
            "ndcg": round(ndcg_mean_at_k(sub, k), 3),
        }
    for r in rows:
        if r.get("should_abstain"):
            if r["retrieved"][:k]:
                report["misses"].append({"id": r["id"], "question": r["question"],
                                         "issue": "should_abstain_but_retrieved",
                                         "got": r["retrieved"][:k]})
        elif not (set(r["retrieved"][:k]) & set(r["relevant"])):
            report["misses"].append({"id": r["id"], "question": r["question"],
                                     "issue": "no_relevant_in_top_k",
                                     "expected": r["relevant"], "got": r["retrieved"][:k]})
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（调试用，跳过基线对比）")
    parser.add_argument("--concurrency", type=int, default=int(os.getenv("EVAL_CONCURRENCY", "4")),
                        help="并发评估行数（默认 4）")
    parser.add_argument("--cache-dir", default=str(ROOT / "evaluation" / ".cache"),
                        help="Embedding 磁盘缓存目录（默认 evaluation/.cache）")
    parser.add_argument("--no-cache", action="store_true", help="禁用 Embedding 磁盘缓存")
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "retrieval_eval.json"))
    parser.add_argument("--baseline", default=str(ROOT / "evaluation" / "baselines" / "retrieval_eval.json"))
    parser.add_argument("--no-baseline", action="store_true", help="不做基线回退对比（mock/调试用）")
    parser.add_argument("--gate-config", default=str(ROOT / "evaluation" / "gate_thresholds.json"),
                        help="门禁阈值配置文件（绝对值 + 基线容忍度）")
    parser.add_argument("--no-summary", action="store_true", help="不生成 .summary.json/.md 摘要")
    parser.add_argument("--gate", action="store_true", help="开启 CI 门禁：低于阈值或回退基线则返回非零退出码")
    args = parser.parse_args()

    rows = load_dataset(Path(args.dataset))
    if args.limit > 0:
        rows = rows[:args.limit]
    cache_file = None if args.no_cache else Path(args.cache_dir) / "embeddings.json"

    evaluated, report = asyncio.run(run_eval(
        rows, args.k, concurrency=args.concurrency, cache_file=cache_file))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")

    gate_cfg = load_gate_config(args.gate_config).get("retrieval", {})
    abs_rules = gate_cfg.get("absolute") or DEFAULT_RETRIEVAL_ABS
    max_drop = gate_cfg.get("max_drop") or RETRIEVAL_MAX_DROP
    max_rise = gate_cfg.get("max_rise") or RETRIEVAL_MAX_RISE

    baseline_path = None if args.no_baseline else args.baseline
    baseline = load_baseline(baseline_path)
    if baseline_path and baseline is None:
        print(f"[BASELINE] 未找到基线文件：{baseline_path}（跳过基线对比）")
    base_res = compare_with_baseline(
        report, baseline, max_drop=max_drop, max_rise=max_rise,
        total_mismatch_fails=args.limit == 0,
    )
    for line in base_res["lines"]:
        print(f"[BASELINE] {line}")

    failures: list[str] = []
    gate_passed = None
    if args.gate:
        failures = check_absolute(report, abs_rules)
        failures.extend(base_res["failures"])
        gate_passed = not failures

    if args.report and not args.no_summary:
        summary = build_summary("retrieval_eval", report, gate_passed=gate_passed,
                                failures=failures, baseline_result=base_res)
        json_path, md_path = write_summary(summary, args.report)
        print(f"[SUMMARY] {md_path} / {json_path.name}")

    if args.gate:
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print(f"[GATE PASS] hit_rate={report['hit_rate']} mrr={report['mrr']} ndcg={report['ndcg']}"
              + (" baseline=OK" if base_res["compared"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
