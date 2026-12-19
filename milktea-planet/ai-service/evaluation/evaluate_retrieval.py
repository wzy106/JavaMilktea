"""
检索评估脚本（P4）
用法（在 ai-service/ 下）：
  python evaluation/evaluate_retrieval.py --k 3 --report evaluation/reports/retrieval_eval.json [--gate]
环境：需要 QDRANT_URL 指向已入库的 Qdrant，以及 EMBEDDING_*（或复用 LLM_*）配置；读取项目的 .env 由启动命令注入。

指标：Hit Rate@K / Recall@K / MRR@K / NDCG@K / 拒答正确率（should_abstain 行）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bm25_index import Bm25Index  # noqa: E402
from embeddings import EmbeddingClient  # noqa: E402
from evaluation.metrics import (  # noqa: E402
    abstain_accuracy, hit_rate_at_k, mrr_at_k, ndcg_mean_at_k, recall_at_k,
)
from retrieval import HybridRetriever, build_local_chunks  # noqa: E402
from vector_store import QdrantVectorStore  # noqa: E402


def load_dataset(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


async def run_eval(rows: list[dict], k: int) -> tuple[list[dict], dict]:
    embedder = EmbeddingClient()
    store = QdrantVectorStore(dimension=embedder.config.dimension)
    bm25 = Bm25Index()
    bm25.build(build_local_chunks())
    retriever = HybridRetriever(embedder=embedder, vector_store=store, bm25=bm25)
    evaluated = []
    try:
        for row in rows:
            res = await retriever.retrieve(row["question"], history=row.get("history") or [],
                                           visibility="public", top_n=k)
            retrieved_ids: list[str] = []
            for h in res.hits:
                doc_id = h.payload.get("doc_id")
                if doc_id and doc_id not in retrieved_ids:
                    retrieved_ids.append(doc_id)
            evaluated.append({
                **row,
                "retrieved_docs": retrieved_ids,
                "retrieved": retrieved_ids,
                "relevant": row.get("relevant_doc_ids", []),
                "route": res.route,
                "degraded": res.degraded,
                "degraded_stage": res.degraded_stage,
                "rewritten_query": res.rewritten_query,
                "context_titles": [c.get("title") for c in res.contexts],
            })
    finally:
        await store.aclose()
        await embedder.aclose()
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
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "retrieval_eval.json"))
    parser.add_argument("--gate", action="store_true", help="开启 CI 门禁：低于阈值返回非零退出码")
    args = parser.parse_args()

    rows = load_dataset(Path(args.dataset))
    evaluated, report = asyncio.run(run_eval(rows, args.k))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    if args.gate:
        failures = []
        if report["hit_rate"] < 0.85:
            failures.append(f"hit_rate {report['hit_rate']} < 0.85")
        if report["abstain"]["false_abstain_rate"] > 0.10:
            failures.append(f"false_abstain_rate {report['abstain']['false_abstain_rate']} > 0.10")
        if report["abstain"]["abstain_recall"] < 0.80:
            failures.append(f"abstain_recall {report['abstain']['abstain_recall']} < 0.80")
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print(f"[GATE PASS] hit_rate={report['hit_rate']} mrr={report['mrr']} ndcg={report['ndcg']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
