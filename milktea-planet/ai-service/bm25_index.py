"""
内存 BM25 检索（纯 Python 实现，不依赖 numpy / rank-bm25）。
中文分词优先用 jieba；未安装时退化为中文二元组 + 英文/数字词。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

try:
    import jieba

    _HAS_JIEBA = True
except ImportError:          # 无 jieba 时用二元组兜底，保证零额外依赖也能跑
    _HAS_JIEBA = False

STOPWORDS = {
    "的", "了", "吗", "呢", "啊", "呀", "吧", "和", "与", "是", "在", "有", "我", "你", "他", "她", "它",
    "这", "那", "可以", "请问", "怎么", "如何", "多少", "什么", "一下", "是不是", "能否", "能", "会", "要",
    "a", "an", "the", "is", "are", "to", "of", "and", "or", "in", "on", "for",
}


def tokenize(text: str) -> list[str]:
    text = (text or "").lower()
    if _HAS_JIEBA:
        words = [w.strip() for w in jieba.lcut(text)]
        return [
            w for w in words
            if w and w not in STOPWORDS
            and not re.fullmatch(r"[\W_]+", w)          # 去掉纯标点/空白
            and (w.isalnum() or re.search(r"[\u4e00-\u9fff]", w))
        ]

    tokens = re.findall(r"[a-z0-9]+", text)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            if run not in STOPWORDS:
                tokens.append(run)
        else:
            for i in range(len(run) - 1):
                bg = run[i:i + 2]
                if bg not in STOPWORDS:
                    tokens.append(bg)
    return tokens


@dataclass
class Bm25Hit:
    chunk_id: str
    score: float
    doc_id: str
    payload: dict


class Bm25Index:
    """适合几千~几万块知识库（内存索引）；更大规模可换 Elasticsearch/OpenSearch 的 BM25。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs: list[dict] = []
        self._tf: list[Counter] = []
        self._doc_len: list[int] = []
        self._idf: dict[str, float] = {}
        self._avgdl: float = 0.0

    def build(self, docs: list[dict]) -> None:
        """
        docs: [{"chunk_id": str, "doc_id": str, "text": str, "payload": dict}]
        """
        self.docs = docs
        n = len(docs)
        tokenized: list[list[str]] = [tokenize(d["text"]) for d in docs]
        self._tf = [Counter(tokens) for tokens in tokenized]
        self._doc_len = [len(tokens) for tokens in tokenized]
        self._avgdl = (sum(self._doc_len) / n) if n else 0.0

        df: Counter = Counter()
        for tokens in tokenized:
            df.update(set(tokens))
        # BM25+ 风格 idf，避免小语料下负值
        self._idf = {
            term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def search(self, query: str, top_k: int = 20) -> list[Bm25Hit]:
        if not self.docs:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        n = len(self.docs)
        avgdl = self._avgdl or 1.0
        k1, b = self.k1, self.b
        scored: list[tuple[float, int]] = []
        for i in range(n):
            tf = self._tf[i]
            dl = self._doc_len[i] or 1
            score = 0.0
            for term in q_tokens:
                f = tf.get(term, 0)
                if not f:
                    continue
                idf = self._idf.get(term, 0.0)
                denom = f + k1 * (1.0 - b + b * dl / avgdl)
                score += idf * (f * (k1 + 1.0)) / denom
            if score > 0:
                scored.append((score, i))

        scored.sort(key=lambda x: x[0], reverse=True)
        hits: list[Bm25Hit] = []
        for score, i in scored[:top_k]:
            d = self.docs[i]
            hits.append(Bm25Hit(d["chunk_id"], float(score), d["doc_id"], d["payload"]))
        return hits
