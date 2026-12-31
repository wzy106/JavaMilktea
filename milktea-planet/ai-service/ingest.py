"""
知识入库 Pipeline（P2 + 第 32 课蓝绿 Alias）：
读取门店知识文档 → 清洗/分块 → 批量 Embedding → 写入版本化物理集合（milktea_kb_v{N}）
→ 按本次写入数校验 → 原子切换 Alias（milktea_kb_current）→ 旧集合保留用于回滚。

常用命令（在 ai-service/ 下）：
  python ingest.py --dry-run                 # 只看分块结果，不访问服务
  python ingest.py --version v2              # 蓝绿：写入 milktea_kb_v2，成功后切换 Alias 并生效
  python ingest.py --version v2 --no-switch  # 只构建，不切流量（验证后再 --switch v2）
  python ingest.py --status                  # 查看 Alias 指向与各集合 points_count
  python ingest.py --switch v1               # 一键回滚/切换到 milktea_kb_v1
  python ingest.py --switch v1 --prune-old   # 切换到 v1 后清理旧版本集合并打印候选（不加 --yes 不删）
  python ingest.py --switch v1 --prune-old --yes  # 确认删除旧版本集合
  python ingest.py --collection custom_name  # 显式指定物理集合名（不得与 Alias 同名）

Embedding 配置：EMBEDDING_*（留空 api_key 时复用 LLM_API_KEY）；未配置时使用确定性伪向量（仅流程验证，
禁止自动切换 Alias / 清理旧集合）。
换 Embedding 模型请用新版本号构建并跑评估后再切流量；不要直接改写正在服务的物理集合。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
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
    """由 Alias 与知识库版本号推导物理集合名：milktea_kb_current + v2 -> milktea_kb_v2。
    物理集合名不得与 Alias 同名（如 version=current），否则抛 ValueError。"""
    alias = (alias or "").strip()
    version = (version or "").strip()
    if not alias:
        raise ValueError("alias 不能为空")
    if not version:
        raise ValueError("version 不能为空")
    if alias.endswith("_current"):
        name = f"{alias[:-len('_current')]}_{version}"
    else:
        name = f"{alias}_{version}"
    if name == alias:
        raise ValueError(
            f"物理集合名不能与 Alias 同名（{alias}）；请使用不同的版本号（如 v1/v2），"
            "或通过 --collection 指定独立物理集合名"
        )
    return name


def kb_collection_prefix(alias: str) -> str:
    """物理知识库集合前缀：milktea_kb_current -> milktea_kb_；自定义别名 -> <alias>_。"""
    alias = (alias or "").strip()
    if alias.endswith("_current"):
        return alias[:-len("_current")] + "_"
    return alias + "_"


def _version_collection_pattern(alias: str) -> re.Pattern[str]:
    """只匹配本知识库的版本化物理集合（<prefix>vN），避免误删同前缀的非版本集合（如 milktea_kb_ops）。"""
    return re.compile(rf"^{re.escape(kb_collection_prefix(alias))}v\d+$")


async def _prunable_from_store(store: QdrantVectorStore, alias: str, target: str | None) -> list[str]:
    pattern = _version_collection_pattern(alias)
    names = await store.list_collections()
    return sorted(
        name for name in names
        if name not in (alias, target) and pattern.match(name)
    )


async def _sample_is_fake(store: QdrantVectorStore, collection_name: str | None) -> bool:
    if not collection_name:
        return False
    try:
        payload = await store.get_sample_payload(collection_name)
    except Exception as e:
        print(f"[WARN] 无法检查集合 {collection_name} 的向量来源（跳过伪向量校验）：{e}")
        return False
    if not isinstance(payload, dict):
        return False
    return payload.get("embedding_mode") == "fake" or payload.get("embedding_fake") is True


async def find_prunable_collections(alias: str, *, keep: str | None = None) -> list[str]:
    """只读：列出可被 --prune-old 清理的旧版本物理集合（不含 alias 与当前保留目标 keep）。"""
    store = QdrantVectorStore(collection=alias)
    try:
        target = keep or await store.get_alias_target(alias)
        return await _prunable_from_store(store, alias, target)
    finally:
        await store.aclose()


async def prune_old_collections(alias: str, *, keep: str | None = None,
                                confirm: bool = False) -> list[str]:
    """删除别名前缀下严格匹配版本命名（<prefix>vN）的旧物理集合，保留 Alias 与当前目标 keep。
    confirm=False 时仅 dry-run（打印候选，不删除，返回 []）；禁止删除伪向量构建的目标集合。"""
    store = QdrantVectorStore(collection=alias)
    try:
        target = keep or await store.get_alias_target(alias)
        if confirm and await _sample_is_fake(store, target):
            raise RuntimeError(f"目标集合 {target} 为伪向量（fake embedding）构建，拒绝执行 --prune-old")
        candidates = await _prunable_from_store(store, alias, target)
        if not confirm:
            if candidates:
                print(f"[ingest] 待清理旧版本集合（未确认，不执行）：{candidates}")
            return []
        removed: list[str] = []
        for name in candidates:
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
                    "embedding_mode": "real" if embedder.config.enabled else "fake",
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
    """原子切换 Alias → 物理集合。
    禁止 target == alias；若存在与 Alias 同名的旧物理集合，不自动删除（避免误删数据），
    要求人工确认/迁移改名后重试；伪向量构建的目标集合也拒绝切换。"""
    alias = (alias or "").strip()
    target = (target or "").strip()
    if not target:
        raise ValueError("目标物理集合名不能为空")
    if target == alias:
        raise ValueError(
            f"目标物理集合名不能与 Alias 同名（{alias}）；请使用独立版本名（如 {kb_collection_prefix(alias)}v2）"
        )
    store = QdrantVectorStore(collection=alias)
    try:
        collections = await store.list_collections()
        aliases = await store.get_aliases()
        if target not in collections:
            raise RuntimeError(f"目标物理集合 {target} 不存在，无法切换 Alias")
        if alias in collections and alias not in aliases:
            raise RuntimeError(
                f"检测到物理集合 {alias} 与 Alias 同名（旧部署冲突）；为避免误删数据，拒绝自动删除。"
                f"请先手工将数据迁移/改名为 {target} 并确认后再删除旧集合，然后重试切换。"
            )
        if await _sample_is_fake(store, target):
            raise RuntimeError(
                f"目标物理集合 {target} 为伪向量（fake embedding）构建，拒绝切换 Alias；"
                "请配置真实 Embedding 后重新入库"
            )
        await store.switch_alias(alias, target)
        current = await store.get_alias_target(alias)
        if current != target:
            raise RuntimeError(f"Alias 切换校验失败：期望 {target}，实际 {current}")
        print(f"[ingest] Alias 已切换：{alias} -> {target}")
    finally:
        await store.aclose()


def validate_ingest_counts(total: int, points: int, physical: str) -> None:
    """按本次写入数量校验入库结果：total<=0 拒绝；集合总 count < 本次写入数视为不一致。"""
    if total <= 0:
        raise RuntimeError(f"本次未写入任何 chunk（total={total}），拒绝切换 Alias")
    if points < total:
        raise RuntimeError(
            f"写入一致性校验失败：本次写入 {total} 个 chunk，但集合 {physical} 总 points_count={points} < {total}"
        )


async def _run_prune(alias: str, *, keep: str | None, confirmed: bool) -> list[str]:
    candidates = await find_prunable_collections(alias, keep=keep)
    if not candidates:
        print("[ingest] 没有符合版本命名规则（<prefix>vN）的旧集合需要清理")
        return []
    if not confirmed:
        print(f"[ingest] 将清理旧版本集合：{candidates}（未确认，不执行；追加 --yes 确认）")
        return []
    try:
        removed = await prune_old_collections(alias, keep=keep, confirm=True)
    except RuntimeError as e:
        print(f"[ERROR] {e}")
        raise
    print(f"[ingest] 已清理旧集合：{removed or '(无)'}")
    return removed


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
    parser.add_argument("--collection", default=None,
                        help="显式指定物理集合名（覆盖 <base>_<version>；不得与 Alias 同名）")
    parser.add_argument("--no-switch", action="store_true", help="只构建新集合，不切换 Alias")
    parser.add_argument("--switch", metavar="VERSION", default=None,
                        help="不重新入库，仅把 Alias 切换到指定版本对应的物理集合（如 --switch v1 回滚）")
    parser.add_argument("--status", action="store_true", help="查看 Alias 指向与各集合 points_count")
    parser.add_argument("--prune-old", action="store_true",
                        help="清理旧版本物理集合（仅匹配 <prefix>vN；保留当前目标；不加 --yes 时只预览不删除）")
    parser.add_argument("--yes", "--confirm", dest="yes", action="store_true",
                        help="与 --prune-old 搭配，确认执行删除（脚本/CI 默认不删除）")
    args = parser.parse_args()

    alias = (args.alias or os.getenv("QDRANT_COLLECTION", "milktea_kb_current")).strip()
    version = (args.version or os.getenv("KB_VERSION", "v1") or "v1").strip()

    if args.status:
        await print_status(alias)
        return

    if args.switch:
        if args.collection and args.collection.strip() == alias:
            parser.error(f"--collection 不能与 Alias 同名：{alias}；请使用独立物理集合名")
        target = physical_collection_name(alias, args.switch)
        await switch_alias_to(alias, target)
        if args.prune_old:
            await _run_prune(alias, keep=target, confirmed=args.yes)
        return

    if args.collection is not None:
        explicit = args.collection.strip()
        if not explicit:
            parser.error("--collection 不能为空")
        if explicit == alias:
            parser.error(f"--collection 不能与 Alias 同名：{alias}；请使用独立物理集合名")
        physical = explicit
    else:
        physical = physical_collection_name(alias, version)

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
                  "使用确定性伪向量（仅流程验证，禁止切换 Alias/清理旧集合）")
        total = await ingest_documents(docs, store=store, embedder=embedder)
        points = await store.count(collection_name=physical)
        print(f"[ingest] 完成：本次写入 {total} 个 chunk -> collection={physical}，集合总 points_count={points}")
        validate_ingest_counts(total, points, physical)

        if not embedder.config.enabled:
            msg = ("Embedding 未配置（伪向量模式）：禁止自动切换 Alias；"
                   "请配置真实 Embedding 后重新入库")
            if args.no_switch or args.limit > 0:
                print(f"[WARN] {msg}（当前 --no-switch/--limit 模式本身跳过切换）")
                return
            print(f"[ERROR] {msg}")
            raise RuntimeError(msg)

        if args.limit > 0:
            print("[ingest] --limit 调试模式：跳过 Alias 切换")
            return
        if args.no_switch:
            print(f"[ingest] --no-switch：未切换 Alias；验证后执行 python ingest.py --switch {version}")
            return
        await switch_alias_to(alias, physical)
        print(f"[ingest] 完成蓝绿切换：{alias} -> {physical}；回滚可执行 python ingest.py --switch <旧版本>")
        if args.prune_old:
            await _run_prune(alias, keep=physical, confirmed=args.yes)
    finally:
        await store.aclose()
        await embedder.aclose()


if __name__ == "__main__":
    asyncio.run(main())
