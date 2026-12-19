"""检索评估指标：Hit Rate@K / Recall@K / MRR@K / NDCG@K（二值相关性）+ 拒答正确率。"""

from __future__ import annotations

import math


def hit_rate_at_k(rows: list[dict], k: int) -> float:
    graded = [r for r in rows if not r.get("should_abstain")]
    if not graded:
        return 0.0
    hits = sum(1 for r in graded if set(r["retrieved"][:k]) & set(r["relevant"]))
    return hits / len(graded)


def recall_at_k(rows: list[dict], k: int) -> float:
    graded = [r for r in rows if not r.get("should_abstain") and r["relevant"]]
    if not graded:
        return 0.0
    total = 0.0
    for r in graded:
        rel = set(r["relevant"])
        total += len(set(r["retrieved"][:k]) & rel) / len(rel)
    return total / len(graded)


def mrr_at_k(rows: list[dict], k: int) -> float:
    graded = [r for r in rows if not r.get("should_abstain") and r["relevant"]]
    if not graded:
        return 0.0
    total = 0.0
    for r in graded:
        rel = set(r["relevant"])
        rr = 0.0
        for rank, doc_id in enumerate(r["retrieved"][:k], start=1):
            if doc_id in rel:
                rr = 1.0 / rank
                break
        total += rr
    return total / len(graded)


def ndcg_at_k(retrieved: list[str], relevant: list[str], k: int) -> float:
    rel_set = set(relevant)

    def dcg(ids: list[str]) -> float:
        return sum((1.0 if i in rel_set else 0.0) / math.log2(idx + 2) for idx, i in enumerate(ids[:k]))

    # 理想排序：所有相关文档排最前（数量最多 k 个）
    ideal_hits = min(len(rel_set), k)
    idcg = sum(1.0 / math.log2(idx + 2) for idx in range(ideal_hits))
    return dcg(retrieved) / idcg if idcg > 0 else 0.0


def ndcg_mean_at_k(rows: list[dict], k: int) -> float:
    graded = [r for r in rows if not r.get("should_abstain") and r["relevant"]]
    if not graded:
        return 0.0
    return sum(ndcg_at_k(r["retrieved"], r["relevant"], k) for r in graded) / len(graded)


def abstain_accuracy(rows: list[dict], k: int) -> dict:
    abstain_rows = [r for r in rows if r.get("should_abstain")]
    normal_rows = [r for r in rows if not r.get("should_abstain")]
    missed_abstain = sum(1 for r in abstain_rows if r["retrieved"][:k])
    false_abstain = sum(1 for r in normal_rows if not r["retrieved"][:k])
    return {
        "abstain_total": len(abstain_rows),
        "missed_abstain": missed_abstain,
        "abstain_recall": (len(abstain_rows) - missed_abstain) / len(abstain_rows) if abstain_rows else 1.0,
        "false_abstain": false_abstain,
        "false_abstain_rate": false_abstain / len(normal_rows) if normal_rows else 0.0,
    }
