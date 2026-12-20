"""
混合检索流水线（P3）：
  查询改写（多轮时）→ 向量检索 ∥ BM25 → RRF 融合 → （可选）Rerank → 阈值拒答 → 上下文组装
每层失败自动降级：向量失败用 BM25；Rerank 失败保留 RRF；全失败由 ai_service 回退旧关键词检索。
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field

from bm25_index import Bm25Index
from chunking import chunk_id, chunk_markdown, content_version
from context_builder import assemble_contexts
from embeddings import EmbeddingClient
from fusion import rrf_fuse
from knowledge_base import KNOWLEDGE_BASE
from query_rewrite import rewrite_query
from rerank import Reranker, RerankError
from trace import log
from vector_store import QdrantVectorStore


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def build_local_chunks() -> list[dict]:
    """把本地知识库切块，与 ingest.py 使用相同的 chunk_id 算法 / payload 结构，供 BM25 与降级使用。"""
    docs: list[dict] = []
    for doc in KNOWLEDGE_BASE:
        version = content_version(doc["content"])
        chunks = chunk_markdown(doc["title"], doc["content"])
        for idx, c in enumerate(chunks):
            text = f"{c['section']}\n{c['content']}"
            cid = chunk_id(doc["id"], version, idx, text)
            payload = {
                "chunk_id": cid,
                "doc_id": doc["id"],
                "title": doc["title"],
                "section": c["section"],
                "content": c["content"],
                "tags": doc.get("tags", []),
                "doc_version": version,
                "visibility": doc.get("visibility", "public"),
            }
            docs.append({"chunk_id": cid, "doc_id": doc["id"], "text": text, "payload": payload})
    return docs


@dataclass
class RetrievalResult:
    contexts: list[dict] = field(default_factory=list)
    rewritten_query: str = ""
    degraded: bool = False
    degraded_stage: str | None = None
    route: str = "hybrid"          # hybrid / bm25_only / empty
    hits: list = field(default_factory=list)


class HybridRetriever:
    def __init__(self, *, embedder: EmbeddingClient, vector_store: QdrantVectorStore,
                 bm25: Bm25Index, reranker: Reranker | None = None,
                 vector_top_k: int | None = None, bm25_top_k: int | None = None,
                 candidate_limit: int | None = None, top_n: int | None = None,
                 vector_min_score: float | None = None, bm25_min_score: float | None = None,
                 rerank_min_score: float | None = None,
                 max_context_chars: int | None = None):
        self.embedder = embedder
        self.vector_store = vector_store
        self.bm25 = bm25
        self.reranker = reranker or Reranker()
        self.vector_top_k = vector_top_k or int(os.getenv("VECTOR_TOP_K", "20"))
        self.bm25_top_k = bm25_top_k or int(os.getenv("BM25_TOP_K", "20"))
        self.candidate_limit = candidate_limit or int(os.getenv("CANDIDATE_LIMIT", "20"))
        self.top_n = top_n or int(os.getenv("RERANK_TOP_N", "3"))
        # Cosine 阈值（用 qwen3-embedding-8b 实测：相关问题通常 >0.55，无关 <0.36）
        self.vector_min_score = vector_min_score if vector_min_score is not None else _env_float("VECTOR_MIN_SCORE", 0.40)
        # BM25 绝对分阈值（小语料校准）：过滤仅由“一张/去”等停用词弱重合触发的噪声命中；
        # 评估集 36 条中相关题 top1 ≥2.63，误命中题 1.64。换语料/分词后应用评估集重新校准。
        self.bm25_min_score = bm25_min_score if bm25_min_score is not None else _env_float("BM25_MIN_SCORE", 2.0)
        # Cross-Encoder 阈值随模型不同，仅在 Rerank 启用时生效；按评估集校准
        self.rerank_min_score = rerank_min_score if rerank_min_score is not None else _env_float("RERANK_MIN_SCORE", 0.25)
        self.max_context_chars = max_context_chars or int(os.getenv("CONTEXT_MAX_CHARS", "2400"))

    async def _vector_search(self, query: str, visibility: str):
        vector = (await self.embedder.embed([query]))[0]
        hits = await self.vector_store.search(vector, top_k=self.vector_top_k, visibility=visibility)
        return [h for h in hits if h.score >= self.vector_min_score]

    async def retrieve(self, question: str, history: list[dict] | None = None, *,
                       visibility: str = "public", top_n: int | None = None,
                       session_id: str | None = None) -> RetrievalResult:
        history = history or []
        rewritten = question
        if history:
            rewritten = await rewrite_query(question, history, session_id=session_id)

        degraded = False
        stage: str | None = None

        vec_res, bm25_res = await asyncio.gather(
            self._vector_search(rewritten, visibility),
            asyncio.to_thread(self.bm25.search, rewritten, self.bm25_top_k),
            return_exceptions=True,
        )

        vector_hits = []
        if isinstance(vec_res, Exception):
            log(f"[WARN] 向量检索失败，降级 BM25：{vec_res}")
            degraded, stage = True, "vector"
        else:
            vector_hits = vec_res

        bm25_hits = []
        if isinstance(bm25_res, Exception):
            log(f"[WARN] BM25 检索失败：{bm25_res}")
            degraded = True
            stage = stage or "bm25"
        else:
            bm25_hits = [h for h in bm25_res if h.score >= self.bm25_min_score]

        candidates = rrf_fuse(vector_hits, bm25_hits, k=60)[: self.candidate_limit]
        if not candidates:
            return RetrievalResult(contexts=[], rewritten_query=rewritten,
                                   degraded=degraded, degraded_stage=stage, route="empty")

        # 可选 Rerank：未配置时跳过；配置后失败标记 rerank 降级但保留 RRF 顺序
        if self.reranker.config.enabled:
            try:
                ranked = await self.reranker.rerank(
                    rewritten, [c.text for c in candidates], top_n=len(candidates))
                score_by_idx = dict(ranked)
                for idx, c in enumerate(candidates):
                    c.rerank_score = score_by_idx.get(idx)
                candidates.sort(key=lambda c: (c.rerank_score is not None, c.rerank_score if c.rerank_score is not None else float("-inf")), reverse=True)
                candidates = [c for c in candidates
                              if c.rerank_score is not None and c.rerank_score >= self.rerank_min_score]
            except RerankError as e:
                log(f"[WARN] Rerank 失败，保留 RRF 顺序：{e}")
                degraded = True
                stage = stage or "rerank"

        limit = top_n or self.top_n
        hits = candidates[:limit]
        contexts = assemble_contexts(hits, max_items=limit, max_chars=self.max_context_chars)
        route = "hybrid" if vector_hits and bm25_hits else ("vector_only" if vector_hits else "bm25_only")
        return RetrievalResult(contexts=contexts, rewritten_query=rewritten,
                               degraded=degraded, degraded_stage=stage if contexts else (stage or "empty"),
                               route=route if contexts else "empty", hits=hits)
