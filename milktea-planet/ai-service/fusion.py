"""
RRF（Reciprocal Rank Fusion）：把向量检索与 BM25 的排名融合为统一候选列表。
RRF_score(doc) = Σ 1 / (k + rank_i(doc))，k 常取 60；不依赖两路原始分数可比性。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Candidate:
    chunk_id: str
    payload: dict
    text: str
    vector_rank: int | None = None
    vector_score: float | None = None
    bm25_rank: int | None = None
    bm25_score: float | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None


def rrf_fuse(vector_hits, bm25_hits, *, k: int = 60, text_resolver=None) -> list[Candidate]:
    """
    vector_hits: 至少含 .chunk_id / .payload / .score（按排名顺序）
    bm25_hits:   至少含 .chunk_id / .payload / .score（按排名顺序）
    text_resolver(chunk_id, payload) -> str：返回用于 Rerank 的文本
    """
    if text_resolver is None:
        def text_resolver(chunk_id: str, payload: dict) -> str:
            section = payload.get("section") or ""
            content = payload.get("content") or ""
            return f"{section}\n{content}".strip()

    merged: dict[str, Candidate] = {}

    def ensure(chunk_id: str, payload: dict) -> Candidate:
        if chunk_id not in merged:
            merged[chunk_id] = Candidate(chunk_id=chunk_id, payload=payload or {},
                                         text=text_resolver(chunk_id, payload or {}))
        return merged[chunk_id]

    for rank, hit in enumerate(vector_hits, start=1):
        c = ensure(str(hit.chunk_id), hit.payload)
        c.vector_rank = rank
        c.vector_score = float(hit.score)
        c.rrf_score += 1.0 / (k + rank)

    for rank, hit in enumerate(bm25_hits, start=1):
        c = ensure(str(hit.chunk_id), hit.payload)
        c.bm25_rank = rank
        c.bm25_score = float(hit.score)
        c.rrf_score += 1.0 / (k + rank)

    return sorted(merged.values(), key=lambda c: c.rrf_score, reverse=True)
