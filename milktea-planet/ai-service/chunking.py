"""
文档分块（chunking）工具：确定性 chunk_id、版本哈希、文本/Markdown 结构感知切块。
"""

from __future__ import annotations

import hashlib
import re
import uuid

CHUNK_NAMESPACE = uuid.UUID("8f14e45f-ceea-4a67-a1b5-1c2d3e4f5a6b")


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text: str, chunk_size: int = 450, overlap: int = 80) -> list[str]:
    """递归/标点感知的轻量切块：优先在句号/问号/分号/换行处切，超长句再硬切。"""
    text = normalize(text)
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            window_start = start + chunk_size // 2
            window = text[window_start:end]
            cut_at = max(window.rfind(p) for p in "。！？；\n")
            if cut_at != -1:
                end = window_start + cut_at + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def chunk_markdown(title: str, content: str, *, chunk_size: int = 450, overlap: int = 80) -> list[dict]:
    """按 Markdown 标题/段落优先切，再对超长段落做 split_text。返回 [{"section", "content"}]。"""
    blocks = re.split(r"(?m)^(#{1,6})\s+(.+)$", content)
    sections: list[tuple[str, str]] = []
    if blocks[0].strip():
        sections.append((title, blocks[0].strip()))
    for i in range(1, len(blocks), 3):
        heading = blocks[i + 1].strip()
        body = blocks[i + 2].strip()
        if body:
            sections.append((f"{title} / {heading}", body))

    result: list[dict] = []
    for section_path, body in sections:
        for piece in split_text(body, chunk_size, overlap):
            result.append({"section": section_path, "content": piece})
    return result


def content_version(text: str) -> str:
    """文档内容版本：内容变化则哈希变化，用于增量更新和缓存失效。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def chunk_id(doc_id: str, doc_version: str, index: int, content: str) -> str:
    """确定性 chunk id：同文档同版本同内容重跑得到同一 UUID，天然幂等。"""
    key = f"{doc_id}:{doc_version}:{index}:{hashlib.md5(content.encode('utf-8')).hexdigest()}"
    return str(uuid.uuid5(CHUNK_NAMESPACE, key))
