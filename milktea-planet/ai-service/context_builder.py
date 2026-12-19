"""
上下文组装：去重、按预算截断、保持与引用编号 [1][2]... 一一对应。
"""

from __future__ import annotations

DEFAULT_MAX_ITEMS = 2        # 当前知识库单块较短；长知识库可调到 3~5 并配合评估
DEFAULT_MAX_CHARS = 2400     # ≈ 1000~1800 中/token（按模型与评估调整）


def assemble_contexts(hits, *, max_items: int = DEFAULT_MAX_ITEMS,
                      max_chars: int = DEFAULT_MAX_CHARS) -> list[dict]:
    """
    hits: Candidate 列表（已按最终得分/RRF 排序），payload 含 title/content/section/doc_id。
    返回 [{"title","content","doc_id","section","score"}]，顺序即引用编号 [1][2]...
    """
    contexts: list[dict] = []
    seen: set[str] = set()
    used = 0
    for h in hits:
        payload = h.payload or {}
        content = (payload.get("content") or h.text or "").strip()
        if not content:
            continue
        key = f"{payload.get('doc_id', '')}|{payload.get('section', '')}|{content[:60]}"
        if key in seen:
            continue
        seen.add(key)

        remain = max_chars - used
        if remain <= 0 and contexts:
            break
        if len(content) > remain:
            if contexts:
                break
            content = content[:max_chars]

        contexts.append({
            "title": payload.get("title", "未知来源"),
            "content": content,
            "doc_id": payload.get("doc_id"),
            "section": payload.get("section"),
            "score": float(getattr(h, "rerank_score", None) if getattr(h, "rerank_score", None) is not None else getattr(h, "rrf_score", 0.0)),
        })
        used += len(content)
        if len(contexts) >= max_items:
            break
    return contexts
