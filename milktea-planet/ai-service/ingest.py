"""
知识入库 Pipeline（P2）：
读取门店知识文档 → 清洗/分块 → 批量 Embedding → 按 doc_id 删旧块 → upsert 到 Qdrant。

用法：
  cd ai-service
  # 使用真实 Embedding（推荐生产）
  EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1 EMBEDDING_API_KEY=sk-xxx EMBEDDING_MODEL=BAAI/bge-m3 \
  QDRANT_URL=http://localhost:6333 python ingest.py
  # 未配置 Embedding 时使用确定性伪向量（仅验证流程；检索语义质量无意义）
  QDRANT_URL=http://localhost:6333 python ingest.py

注意：向量集合维度必须与 EMBEDDING_DIMENSION 一致（默认 1024，适合 bge-m3）。
换 Embedding 模型请换新集合名（如 milktea_kb_v1 → v2）重建并验证后再切流量。
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from chunking import chunk_id, chunk_markdown, content_version
from embeddings import EmbeddingClient
from knowledge_base import KNOWLEDGE_BASE
from vector_store import QdrantVectorStore


def _as_doc(doc: dict, *, visibility: str = "public", content: str | None = None) -> dict:
    return {
        "id": doc["id"],
        "title": doc["title"],
        "content": content if content is not None else doc["content"],
        "tags": doc.get("tags", []),
        "visibility": doc.get("visibility", visibility),
    }


async def ingest_documents(docs: list[dict], *, store: QdrantVectorStore, embedder: EmbeddingClient,
                           verbose: bool = True) -> int:
    await store.ensure_collection()
    total = 0
    for doc in docs:
        doc_id = doc["id"]
        version = content_version(doc["content"])
        chunks = chunk_markdown(doc["title"], doc["content"])
        if not chunks:
            if verbose:
                print(f"[ingest] 跳过空文档 {doc_id}")
            continue

        # 拼上标题路径再向量化：语义更完整
        texts = [f"{c['section']}\n{c['content']}" for c in chunks]
        vectors = await embedder.embed(texts)
        now = datetime.now(timezone.utc).isoformat()

        points = []
        for idx, (chunk, text, vec) in enumerate(zip(chunks, texts, vectors)):
            cid = chunk_id(doc_id, version, idx, text)
            points.append({
                "id": cid,
                "vector": vec,
                "payload": {
                    "chunk_id": cid,
                    "doc_id": doc_id,
                    "title": doc["title"],
                    "section": chunk["section"],
                    "content": chunk["content"],
                    "tags": doc.get("tags", []),
                    "doc_version": version,
                    "embedding_model": embedder.config.model,
                    "visibility": doc.get("visibility", "public"),
                    "updated_at": now,
                },
            })

        # 先删旧文档块，再写新块（幂等增量；大规模生产升级为蓝绿集合 + Alias，见笔记第 32 课）
        await store.delete_by_doc(doc_id)
        await store.upsert(points)
        total += len(points)
        if verbose:
            print(f"[ingest] {doc_id}《{doc['title']}》v={version} chunks={len(points)} "
                  f"model={embedder.config.model} mode={'real' if embedder.config.enabled else 'fake'}")
    return total


async def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect / ingest MilkTea Planet knowledge base into Qdrant")
    parser.add_argument("--dry-run", action="store_true", help="只展示分块结果，不访问任何服务")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 篇文档（调试用）")
    args = parser.parse_args()

    docs = [_as_doc(d) for d in KNOWLEDGE_BASE]
    if args.limit > 0:
        docs = docs[:args.limit]

    if args.dry_run:
        for doc in docs:
            chunks = chunk_markdown(doc["title"], doc["content"])
            print(f"{doc['id']}《{doc['title']}》 chunks={len(chunks)} version={content_version(doc['content'])}")
            for c in chunks:
                print(f"  - [{c['section']}] {c['content'][:40]}... ({len(c['content'])} chars)")
        return

    embedder = EmbeddingClient()
    store = QdrantVectorStore(dimension=embedder.config.dimension)
    try:
        if not embedder.config.enabled:
            print("[WARN] Embedding 未配置（EMBEDDING_BASE_URL / EMBEDDING_API_KEY 为空），"
                  "使用确定性伪向量，仅用于验证入库流程")
        total = await ingest_documents(docs, store=store, embedder=embedder)
        points = await store.count()
        print(f"[ingest] 完成：写入 {total} 个 chunk -> collection={store.collection}，当前 points_count={points}")
    finally:
        await store.aclose()
        await embedder.aclose()


if __name__ == "__main__":
    asyncio.run(main())
