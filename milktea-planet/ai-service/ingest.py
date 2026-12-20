"""
知识入库 Pipeline（P2 + 第 32 课蓝绿 Alias）：
读取门店知识文档 → 清洗/分块 → 批量 Embedding → 写入版本化物理集合（milktea_kb_v{N}）
→ 校验 points_count → 原子切换 Alias（milktea_kb_current）→ 旧集合保留用于回滚。

常用命令（在 ai-service/ 下）：
  python ingest.py --dry-run                 # 只看分块结果，不访问服务
  python ingest.py --version v2              # 蓝绿：写入 milktea_kb_v2，成功后切换 Alias 并生效
  python ingest.py --version v2 --no-switch  # 只构建，不切流量（验证后再 --switch v2）
  python ingest.py --status                  # 查看 Alias 指向与各集合 points_count
  python ingest.py --switch v1               # 一键回滚/切换到 milktea_kb_v1
  python ingest.py --collection custom_name  # 显式指定物理集合名（高级用法）

Embedding 配置：EMBEDDING_*（留空 api_key 时复用 LLM_API_KEY）；未配置时使用确定性伪向量（仅验证流程）。
换 Embedding 模型请用新版本号构建并跑评估后再切流量；不要直接改写正在服务的物理集合。
"""

from __future__ import annotations

import argparse
import asyncio
import os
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


def physical_collection_name(alias: str, version: str) -> str:
    """由 Alias 与知识库版本号推导物理集合名：milktea_kb_current + v2 -> milktea_kb_v2。"""
    alias = (alias or "").strip()
    version = (version or "").strip()
    if not version:
        raise ValueError("version 不能为空")
    if alias.endswith("_current"):
        return f"{alias[:-len('_current')]}_{version}"
    return f"{alias}_{version}"


def kb_collection_prefix(alias: str) -> str:
    """物理知识库集合前缀：milktea_kb_current -> milktea_kb_；自定义别名 -> <alias>_。"""
    alias = (alias or "").strip()
    if alias.endswith("_current"):
        return alias[:-len("_current")] + "_"
    return alias + "_"


async def prune_old_collections(alias: str, *, keep: str | None = None) -> list[str]:
    """删除别名前缀下的旧版本物理集合（保留当前别名目标 keep / Alias 自身），用于蓝绿发布后清理。"""
    store = QdrantVectorStore(collection=alias)
    try:
        target = keep or await store.get_alias_target(alias)
        prefix = kb_collection_prefix(alias)
        removed: list[str] = []
        for name in await store.list_collections():
            if name == alias or name == target:
                continue
            if name.startswith(prefix):
                await store.delete_collection(name)
                removed.append(name)
        return removed
    finally:
        await store.aclose()


async def ingest_documents(docs: list[dict], *, store: QdrantVectorStore, embedder: EmbeddingClient,
                           verbose: bool = True) -> int:
    await store.ensure_collection(collection_name=store.collection)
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

        # 同一物理集合内按 doc_id 删旧写新（幂等）；跨版本升级走新物理集合 + Alias 蓝绿切换
        await store.delete_by_doc(doc_id)
        await store.upsert(points)
        total += len(points)
        if verbose:
            print(f"[ingest] {doc_id}《{doc['title']}》v={version} chunks={len(points)} "
                  f"model={embedder.config.model} mode={'real' if embedder.config.enabled else 'fake'}")
    return total


async def switch_alias_to(alias: str, target: str) -> None:
    """原子切换 Alias → 物理集合；若旧的物理集合恰好占用了 Alias 同名（v0.7.0 旧部署），先删除它。"""
    store = QdrantVectorStore(collection=alias)
    try:
        collections = await store.list_collections()
        aliases = await store.get_aliases()
        if target not in collections:
            raise RuntimeError(f"目标物理集合 {target} 不存在，无法切换 Alias")
        if alias in collections and alias not in aliases:
            print(f"[ingest] 检测到旧版同名物理集合 {alias}（非 Alias），删除后创建 Alias → {target}")
            await store.delete_collection(alias)
        await store.switch_alias(alias, target)
        current = await store.get_alias_target(alias)
        if current != target:
            raise RuntimeError(f"Alias 切换校验失败：期望 {target}，实际 {current}")
        print(f"[ingest] Alias 已切换：{alias} -> {target}")
    finally:
        await store.aclose()


async def print_status(alias: str) -> None:
    store = QdrantVectorStore(collection=alias)
    try:
        aliases = await store.get_aliases()
        collections = await store.list_collections()
        target = aliases.get(alias)
        print(f"[status] alias={alias} -> {target or '(未设置，当前可能仍是同名物理集合)'}")
        for name in sorted(collections):
            try:
                count = await store.count(collection_name=name)
            except Exception as e:
                count = f"error: {e}"
            mark = " *" if name == target or (target is None and name == alias) else ""
            print(f"[status]   collection={name} points_count={count}{mark}")
    finally:
        await store.aclose()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect / ingest MilkTea Planet knowledge base into Qdrant")
    parser.add_argument("--dry-run", action="store_true", help="只展示分块结果，不访问任何服务")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 篇文档（调试用；不会切换 Alias）")
    parser.add_argument("--version", default=None,
                        help="知识库版本号（默认取 KB_VERSION 或 v1），用于命名物理集合 <base>_<version>")
    parser.add_argument("--alias", default=None,
                        help="别名/逻辑集合名（默认取 QDRANT_COLLECTION，即 milktea_kb_current）")
    parser.add_argument("--collection", default=None, help="显式指定物理集合名（覆盖 <base>_<version>）")
    parser.add_argument("--no-switch", action="store_true", help="只构建新集合，不切换 Alias")
    parser.add_argument("--switch", metavar="VERSION", default=None,
                        help="不重新入库，仅把 Alias 切换到指定版本对应的物理集合（如 --switch v1 回滚）")
    parser.add_argument("--status", action="store_true", help="查看 Alias 指向与各集合 points_count")
    parser.add_argument("--prune-old", action="store_true",
                        help="切换 Alias 后删除同前缀的旧版本物理集合（保留当前目标；确认评估通过后使用）")
    args = parser.parse_args()

    alias = (args.alias or os.getenv("QDRANT_COLLECTION", "milktea_kb_current")).strip()
    version = (args.version or os.getenv("KB_VERSION", "v1") or "v1").strip()
    physical = args.collection or physical_collection_name(alias, version)

    if args.status:
        await print_status(alias)
        return

    if args.switch:
        target = physical_collection_name(alias, args.switch)
        await switch_alias_to(alias, target)
        if args.prune_old:
            removed = await prune_old_collections(alias, keep=target)
            print(f"[ingest] 已清理旧集合：{removed or '(无)'}")
        return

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
    store = QdrantVectorStore(collection=physical, dimension=embedder.config.dimension)
    try:
        if not embedder.config.enabled:
            print("[WARN] Embedding 未配置（EMBEDDING_BASE_URL / EMBEDDING_API_KEY 为空），"
                  "使用确定性伪向量，仅用于验证入库流程")
        total = await ingest_documents(docs, store=store, embedder=embedder)
        points = await store.count(collection_name=physical)
        print(f"[ingest] 完成：写入 {total} 个 chunk -> collection={physical}，当前 points_count={points}")
        if points == 0:
            raise RuntimeError(f"物理集合 {physical} 为空，拒绝切换 Alias")

        if args.limit > 0:
            print("[ingest] --limit 调试模式：跳过 Alias 切换")
            return
        if args.no_switch:
            print(f"[ingest] --no-switch：未切换 Alias；验证后执行 python ingest.py --switch {version}")
            return
        await switch_alias_to(alias, physical)
        print(f"[ingest] 完成蓝绿切换：{alias} -> {physical}；回滚可执行 python ingest.py --switch <旧版本>")
        if args.prune_old:
            removed = await prune_old_collections(alias, keep=physical)
            print(f"[ingest] 已清理旧集合：{removed or '(无)'}")
    finally:
        await store.aclose()
        await embedder.aclose()


if __name__ == "__main__":
    asyncio.run(main())
