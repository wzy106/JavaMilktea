# 第 29 课：混合检索、查询改写与 Rerank

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 28 课：Embedding、分块与向量数据库](28-第28课-Embedding分块与向量数据库.md) · ➡️ 下一课：[第 30 课：RAG 评估与持续迭代](30-第30课-RAG评估与持续迭代.md)

> 🎬 **项目进度**：向量库已经能按语义找资料了，但真实问题有三种：① 会员问"**满减券和会员日折扣能一起用吗**"——关键词里"会员日""折扣"命中文档标题很重要，纯向量可能排到第二名；② 多轮对话里用户只问"**那退款呢？**"——直接把三个字拿去检索，当然查不到；③ 召回了 20 个块，其中 5 个和问题高度相关、15 个只是擦边——**全塞给 LLM 既贵又干扰**。这一课把检索从"能查到"升级为"查得准、排得对、喂得少"：**查询改写 → BM25 + 向量混合召回 → RRF 融合 → Cross-Encoder Rerank → 阈值拒答 → 引用组装**。
>
> 🎯 **本课目标**：
> 1. 理解稀疏检索 BM25 与稠密向量检索的互补关系
> 2. 用 `jieba + rank-bm25`（或中文二元组兜底）实现 BM25 检索
> 3. 实现 RRF（Reciprocal Rank Fusion）融合排序
> 4. 实现多轮查询改写（指代消解）与 HyDE/多查询思路
> 5. 接入 Rerank 模型（bge-reranker / TEI / SiliconFlow 等）并做阈值拒答
> 6. 组装带编号引用、受 token 预算约束的上下文，提供可降级的完整检索流水线

---

## 1. 为什么是「混合检索」？

| 维度 | 稀疏检索（BM25 / 关键词） | 稠密检索（Embedding 向量） |
| :--- | :--- | :--- |
| 原理 | 词频 × 逆文档频率（精确词项匹配） | 语义向量相似度 |
| 擅长 | 专有名词、编号、型号、精确短语（"KB002"、"满 30 减 5"、"会员日"） | 同义改写、口语、跨语言（"几天能收到" ↔ "配送时效"） |
| 弱项 | 同义词、换个说法就失效 | 对精确词不敏感；数字/编号容易被语义"抹平" |
| 成本 | 极低（内存统计） | 需要 Embedding 调用 + 向量库查询 |
| 可解释 | 命中词可见 | 相似度分数 |

**结论**：两者不是替代关系而是互补。业界 RAG 的默认起点就是 **Hybrid = BM25 ∪ 向量检索**，再用 **RRF** 把两路排名融合；想要更准再把 Top20 交给 **Rerank** 精排取 Top3~5。

```text
用户问题（已改写）
   ├── 向量检索（Qdrant，语义）  Top 20 ─┐
   └── BM25 检索（关键词）       Top 20 ─┤
                                          ▼
                             RRF 融合（去重 + 分数相加）
                                          ▼
                                 候选 Top 20~30
                                          ▼
                          Cross-Encoder Rerank 精排
                                          ▼
                          阈值过滤 / Top 3~5 → 拼 Prompt（带引用号）
```

---

## 2. BM25 与中文分词

### 2.1 BM25 公式（了解直觉即可）

对查询 `Q` 中的词 `q_i`，文档 `D` 的打分：

```text
score(D, Q) = Σ_i IDF(q_i) · [ f(q_i, D) · (k1 + 1) ] / [ f(q_i, D) + k1 · (1 - b + b · |D| / avgdl) ]
```

- `f(q_i, D)`：词在文档中出现次数；出现越多分越高，但有饱和上限（不是线性）；
- `IDF(q_i)`：越"稀有"的词权重越高（"优惠券"比"的"重要）；
- `k1`（默认 1.2~2.0）控制词频饱和；`b`（默认 0.75）控制文档长度惩罚；
- 中文没有空格：必须**先分词**（jieba / jieba.lcut）或使用**二元组 bigram**（零依赖兜底）。

### 2.2 代码：`ai-service/bm25_index.py`

```python
# ai-service/bm25_index.py
from __future__ import annotations

import re
from dataclasses import dataclass

try:
    import jieba
    _HAS_JIEBA = True
except ImportError:          # 没装 jieba 时用二元组兜底，保证零依赖可跑
    _HAS_JIEBA = False

try:
    from rank_bm25 import BM25Okapi
except ImportError:
    BM25Okapi = None

STOPWORDS = {
    "的", "了", "吗", "呢", "啊", "呀", "吧", "和", "与", "是", "在", "有", "我", "你", "他", "她", "它",
    "这", "那", "可以", "请问", "怎么", "如何", "多少", "什么", "一下", "是不是", "能否",
    "a", "an", "the", "is", "are", "to", "of", "and", "or", "in", "on", "for",
}


def tokenize(text: str) -> list[str]:
    text = text.lower()
    if _HAS_JIEBA:
        words = [w.strip() for w in jieba.lcut(text)]
        return [w for w in words if w and w not in STOPWORDS and (w.isalnum() or re.search(r"[\u4e00-\u9fff]", w))]

    # 无 jieba：中文二元组 + 英文数字单词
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
    """内存 BM25 索引：适合几千~几万块知识库；更大规模请用向量库自带全文/ES/OpenSearch。"""

    def __init__(self):
        self.docs: list[dict] = []               # 每个元素：{"chunk_id":..., "text":..., "doc_id":..., "payload":...}
        self._bm25 = None

    def build(self, docs: list[dict]) -> None:
        self.docs = docs
        if BM25Okapi is None:
            raise RuntimeError("请先安装 rank-bm25：pip install rank-bm25")
        corpus = [tokenize(d["text"]) for d in docs]
        self._bm25 = BM25Okapi(corpus)

    def search(self, query: str, top_k: int = 20) -> list[Bm25Hit]:
        if not self._bm25 or not self.docs:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        scores = self._bm25.get_scores(q_tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        hits: list[Bm25Hit] = []
        for i in ranked:
            if scores[i] <= 0:
                break
            d = self.docs[i]
            hits.append(Bm25Hit(d["chunk_id"], float(scores[i]), d["doc_id"], d["payload"]))
            if len(hits) >= top_k:
                break
        return hits
```

安装依赖：`pip install jieba rank-bm25`（写入 `requirements-ai.txt`）。

> **索引怎么和向量库保持一致？** 简单做法：入库时把 chunk 的 JSON 元数据存到本地文件 `data/chunks.json` 并在服务启动时加载建 BM25；生产环境可以用 Elasticsearch/OpenSearch 的 BM25 能力（混合检索一体）。或者启动时从 Qdrant `scroll` 拉出所有 `payload` 重建内存 BM25（几万块以内够用）。

---

## 3. RRF 融合：把两路排名合成一个

**RRF（Reciprocal Rank Fusion）** 的思想：不看两路原始分数（不可比），只看**各自的排名**：

```text
RRF_score(doc) = Σ_over_lists  1 / (k + rank_i(doc))      （k 常取 60）
```

- 在向量榜第 1 名（得分 1/61≈0.0164）且在 BM25 榜第 3 名（1/63≈0.0159）→ 合计 0.0323，排名靠前；
- 只在单路出现 → 分数偏低；两路排名都靠后则更低；
- 优点：无需归一化、鲁棒、实现 10 行。`k` 越大，头部差距越平缓。

```python
# ai-service/fusion.py
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, replace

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


def rrf_fuse(
    vector_hits: list,       # 元素至少有 .chunk_id / .payload，命中按排名顺序
    bm25_hits: list,
    k: int = 60,
    *,
    text_resolver,           # 可选：chunk_id -> 文本内容（从 chunk 元数据/缓存取）
) -> list[Candidate]:
    merged: dict[str, Candidate] = {}

    def ensure(chunk_id: str, payload: dict) -> Candidate:
        if chunk_id not in merged:
            merged[chunk_id] = Candidate(
                chunk_id=chunk_id,
                payload=payload,
                text=text_resolver(chunk_id, payload),
            )
        return merged[chunk_id]

    for rank, hit in enumerate(vector_hits, start=1):
        c = ensure(hit.chunk_id, hit.payload)
        c.vector_rank = rank
        c.vector_score = hit.score
        c.rrf_score += 1.0 / (k + rank)

    for rank, hit in enumerate(bm25_hits, start=1):
        c = ensure(hit.chunk_id, hit.payload)
        c.bm25_rank = rank
        c.bm25_score = hit.score
        c.rrf_score += 1.0 / (k + rank)

    return sorted(merged.values(), key=lambda c: c.rrf_score, reverse=True)
```

---

## 4. 查询改写与多轮指代消解

### 4.1 为什么"那退款呢？"永远查不到

多轮对话历史：

```text
用户：订单取消后钱多久能退回来？
助手：已支付订单在制作前可取消，款项原路退回，预计 1~3 个工作日到账……
用户：那优惠券会退吗？      ← 这里直接检索"那优惠券会退吗"
```

"优惠券会退吗" 缺少上下文（哪张券？什么订单？取消后？），语义检索会召回泛泛的优惠券规则，而不是"整单取消后优惠券返还"。**先把追问改写成完整独立问题**再检索：

```text
改写后：订单取消后，已使用的优惠券会退回账户吗？
```

### 4.2 改写实现 `ai-service/query_rewrite.py`

```python
# ai-service/query_rewrite.py
from __future__ import annotations

from llm_client import LLMClient, LLMError, get_llm_client

REWRITE_SYSTEM = (
    "你是检索查询改写器。根据对话历史，把用户最新的追问改写成"
    "一个不依赖上下文、语义完整、适合知识库检索的独立问题。"
    "规则：只输出改写后的问题本身，不要回答、不要解释、不要加引号；"
    "如果最新问题是独立完整的，原样输出；保留实体词（如优惠券、积分、会员日、订单号）。"
)


async def rewrite_query(question: str, history: list[dict], *, client: LLMClient | None = None) -> str:
    """history: [{"role": "user"|"assistant", "content": "..."}]，按时间正序，最后 N 轮。"""
    question = question.strip()
    if not history:
        return question

    client = client or get_llm_client()
    if not client.config.enabled:
        # 无 LLM 时的兜底：拼上最近两轮用户问题关键词（效果一般但总比丢失上下文强）
        recent_user = [m["content"] for m in history if m.get("role") == "user"][-2:]
        return " ".join(recent_user + [question]) if recent_user else question

    history_text = "\n".join(
        f"{'用户' if m['role'] == 'user' else '客服'}：{m['content'][:200]}"
        for m in history[-6:]
    )
    messages = [
        {"role": "system", "content": REWRITE_SYSTEM},
        {"role": "user", "content": f"【对话历史】\n{history_text}\n\n【最新追问】\n{question}"},
    ]
    try:
        result = await client.chat(messages)
        rewritten = result.text.strip().strip('"').strip("'")
        # 保护：改写结果过长或为空时回退原问题
        if rewritten and 2 <= len(rewritten) <= 200:
            return rewritten
    except LLMError as e:
        print(f"[WARN] query rewrite failed, fallback to original: {e}")
    return question


# 进阶二选一（按评估效果决定是否开启）：
# 1) HyDE：让 LLM 先"假设性写一段答案"，用答案做向量检索（适合口语化查询，成本多一次调用）
# 2) Multi-Query：让 LLM 生成 3 个不同表述的查询，各自检索后合并去重（召回更高、延迟增加）
async def hyde_rewrite(question: str, *, client: LLMClient | None = None) -> str:
    client = client or get_llm_client()
    if not client.config.enabled:
        return question
    messages = [
        {"role": "system", "content": "请用专业客服口吻写一段约80字的假设性回答，用于检索验证；只输出这段回答。"},
        {"role": "user", "content": question},
    ]
    try:
        return (await client.chat(messages)).text.strip() or question
    except LLMError:
        return question
```

> **改写要不要每次都调？** 有历史时调用，单轮新会话跳过（省一次 LLM 调用，降低首字延迟）。把历史截断到最后 6 条、每条 200 字以内，防止改写 prompt 自己超长。

---

## 5. Rerank：让精排模型做最终裁判

### 5.1 两种检索范式：Bi-Encoder vs Cross-Encoder

| 模型类型 | 例子 | 工作方式 | 速度 | 精度 |
| :--- | :--- | :--- | :--- | :--- |
| **Bi-Encoder**（Embedding） | bge-m3、text-embedding-3 | 问题与文档**分别**编码成向量，再算相似度 | 快（可预计算文档向量） | 中（长文本语义压缩有损失） |
| **Cross-Encoder**（Rerank） | bge-reranker-v2-m3、Cohere Rerank | 把 `[问题, 文档]` **拼在一起**送进模型打分 | 慢（对每个候选都要算一次） | 高 |

因此标准架构是：**Bi-Encoder 粗召回 Top20~50 → Cross-Encoder 精排 Top3~5**。

### 5.2 Rerank 客户端 `ai-service/rerank.py`

```python
# ai-service/rerank.py
from __future__ import annotations

import os
from dataclasses import dataclass
import httpx


class RerankError(RuntimeError):
    pass


@dataclass
class RerankConfig:
    url: str = ""                 # 完整 rerank 接口 URL，如 https://api.siliconflow.cn/v1/rerank 或 TEI http://host:8080/rerank
    api_key: str = ""
    model: str = "BAAI/bge-reranker-v2-m3"
    timeout_seconds: float = 8.0

    @classmethod
    def from_env(cls) -> "RerankConfig":
        return cls(
            url=os.getenv("RERANK_URL", "").strip(),
            api_key=os.getenv("RERANK_API_KEY", "").strip(),
            model=os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3").strip(),
            timeout_seconds=float(os.getenv("RERANK_TIMEOUT_SECONDS", "8")),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.url)


class Reranker:
    """
    兼容两类常见返回格式：
    - OpenAI/Jina/SiliconFlow 类：{"results":[{"index":0,"relevance_score":0.93}, ...]}
    - HuggingFace TEI：          [{"index":0,"score":0.93}, ...]
    """

    def __init__(self, config: RerankConfig | None = None):
        self.config = config or RerankConfig.from_env()
        self._client = httpx.AsyncClient(timeout=self.config.timeout_seconds)

    async def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
        """返回 [(原下标, 分数)]，按分数降序。配置不可用/失败统一抛 RerankError，由上层跳过重排。"""
        if not self.config.enabled or not documents:
            raise RerankError("Rerank 未配置")
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        payload = {"model": self.config.model, "query": query, "documents": documents, "top_n": top_n}
        resp = await self._client.post(self.config.url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise RerankError(f"Rerank HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        items = data.get("results") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise RerankError("Rerank 响应格式不认识")
        out: list[tuple[int, float]] = []
        for item in items:
            score = item.get("relevance_score", item.get("score"))
            if item.get("index") is not None and score is not None:
                out.append((int(item["index"]), float(score)))
        out.sort(key=lambda x: x[1], reverse=True)
        return out[:top_n]

    async def aclose(self) -> None:
        await self._client.aclose()
```

**Rerank 接入平台示例**：

| 平台 | `RERANK_URL` | `RERANK_MODEL` |
| :--- | :--- | :--- |
| 硅基流动 SiliconFlow | `https://api.siliconflow.cn/v1/rerank` | `BAAI/bge-reranker-v2-m3` |
| HuggingFace TEI（本地） | `http://tei-reranker:8080/rerank` | 不需要（模型随服务启动） |
| Cohere | `https://api.cohere.com/v2/rerank` | `rerank-v3.5`（字段名/请求体可能略有不同，按文档调整） |
| Jina | `https://api.jina.ai/v1/rerank` | `jina-reranker-v2-base-multilingual` |

**阈值怎么定？** 不要照抄别人的数字：Cross-Encoder 的分数分布随模型/语言/文档长度变化。用你的评估集（第 30 课）画一下"命中资料 vs 不相关资料"的分数分布，选一个能挡住"完全不相关"、又不过度误杀的值；由于"无命中"也应当拒答，**不需要盲目保留 Top3**——如果全部低于阈值，直接返回空（拒答）。

---

## 6. 把整条流水线拼起来 `ai-service/retrieval.py`

```python
# ai-service/retrieval.py
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field

from bm25_index import Bm25Index
from embeddings import EmbeddingClient
from fusion import Candidate, rrf_fuse
from query_rewrite import rewrite_query
from rerank import Reranker, RerankError
from vector_store import QdrantVectorStore

# 这些参数都应可配置 + 用第 30 课评估集调优
VECTOR_TOP_K = 20
BM25_TOP_K = 20
RRF_TOP_K = 20
RERANK_TOP_N = 4
RERANK_MIN_SCORE = float(os.getenv("RERANK_MIN_SCORE", "0.25"))   # 示例值，需按模型/评估集校准


@dataclass
class RetrievalResult:
    hits: list[Candidate] = field(default_factory=list)
    rewritten_query: str = ""
    degraded: bool = False          # 是否走了降级检索（如跳过 rerank/向量）
    route: str = "hybrid"           # hybrid / vector_only / bm25_only / legacy_mock


class HybridRetriever:
    def __init__(self, *, embedder: EmbeddingClient, vector_store: QdrantVectorStore,
                 bm25: Bm25Index, reranker: Reranker | None = None,
                 text_by_chunk: dict[str, str] | None = None):
        self.embedder = embedder
        self.vector_store = vector_store
        self.bm25 = bm25
        self.reranker = reranker or Reranker()
        # chunk_id -> 文本：从入库产物/chunks.json 加载；没提供则用 payload['content']
        self.text_by_chunk = text_by_chunk or {}

    def _text(self, chunk_id: str, payload: dict) -> str:
        return self.text_by_chunk.get(chunk_id) or payload.get("content", "")

    async def retrieve(self, question: str, history: list[dict] | None = None, *,
                       visibility: str = "public",
                       top_n: int = RERANK_TOP_N) -> RetrievalResult:
        rewritten = await rewrite_query(question, history or [])
        degraded = False

        # 1) 并行：向量检索 + BM25（互不依赖，节省延迟）
        async def vector_task():
            vec = (await self.embedder.embed([rewritten]))[0]
            return await self.vector_store.search(vec, top_k=VECTOR_TOP_K, visibility=visibility)

        async def bm25_task():
            return self.bm25.search(rewritten, top_k=BM25_TOP_K)

        try:
            vector_hits, bm25_hits = await asyncio.gather(vector_task(), bm25_task())
            route = "hybrid"
        except Exception as e:
            print(f"[WARN] 向量检索失败，降级为 BM25：{e}")
            degraded = True
            route = "bm25_only" if self.bm25.docs else "none"
            bm25_hits = self.bm25.search(rewritten, top_k=BM25_TOP_K)
            vector_hits = []

        if not vector_hits and not bm25_hits:
            return RetrievalResult(hits=[], rewritten_query=rewritten, degraded=degraded, route=route)

        # 2) RRF 融合
        candidates = rrf_fuse(vector_hits, bm25_hits, k=60, text_resolver=self._text)[:RRF_TOP_K]

        # 3) Rerank 精排（失败则保留 RRF 顺序，不算全局降级但标记）
        if self.reranker.config.enabled and candidates:
            try:
                scores = await self.reranker.rerank(rewritten, [c.text for c in candidates], top_n=len(candidates))
                score_by_idx = dict(scores)
                for idx, c in enumerate(candidates):
                    c.rerank_score = score_by_idx.get(idx)
                candidates.sort(key=lambda c: (c.rerank_score is not None, c.rerank_score or float("-inf")), reverse=True)
                # 阈值拒答：只保留有 rerank 分数且达标的
                candidates = [c for c in candidates if c.rerank_score is not None and c.rerank_score >= RERANK_MIN_SCORE]
            except RerankError as e:
                print(f"[WARN] Rerank 失败，保留 RRF 顺序：{e}")
                degraded = True

        return RetrievalResult(hits=candidates[:top_n], rewritten_query=rewritten,
                               degraded=degraded, route=route)
```

### 6.1 上下文组装：带引用、控长度、去重

```python
# ai-service/context_builder.py
from __future__ import annotations

MAX_CONTEXT_CHARS = 2400     # 经验值 ≈ 1200~1800 token（中文）；按模型窗口与评估调


def build_context(hits, max_chars: int = MAX_CONTEXT_CHARS) -> tuple[str, list[dict]]:
    """
    返回 (context_text, sources)。
    context_text 中用 [1][2] 标号，Prompt 要求模型引用这些编号；
    sources 按同样顺序与前端来源展示对齐。
    """
    seen_sections: set[str] = set()
    parts: list[str] = []
    sources: list[dict] = []
    used = 0
    for h in hits:
        payload = h.payload
        sec_key = f"{payload.get('doc_id')}|{payload.get('section')}"
        if sec_key in seen_sections:          # 同一小节多个块只保留分数最高的一块
            continue
        seen_sections.add(sec_key)
        text = (h.text or payload.get("content", "")).strip()
        block = f"[{len(sources) + 1}]《{payload.get('title', '未知来源')}》\n{text}\n"
        if used + len(block) > max_chars and sources:
            break
        parts.append(block)
        used += len(block)
        sources.append({
            "index": len(sources) + 1,
            "title": payload.get("title", "未知来源"),
            "doc_id": payload.get("doc_id"),
            "section": payload.get("section"),
            "snippet": text[:100] + ("..." if len(text) > 100 else ""),
        })
    return "\n".join(parts), sources
```

对应 Prompt：

```text
【参考资料】
[1]《优惠券使用规则》
每笔订单限用一张优惠券，优惠券不可叠加使用……
[2]《会员等级与会员折扣》
每月 18 日为会员日，会员可额外享受会员日 9 折……

【用户问题】
优惠券可以和会员日折扣一起用吗？

【回答要求】
1. 只依据参考资料作答；资料不足则明确拒答。
2. 引用时标注来源编号，如 [1]；不要编造编号。
3. 回答简洁，金额用元。
```

> **为什么不用全文都塞进去？** 长上下文有"中间遗忘 / 噪声稀释"问题，且按 token 收费。`MAX_CONTEXT_CHARS` + Top3~5 通常是最佳甜点，用评估集验证（减少块数可能反而提升准确率）。

---

## 7. 与主服务的接线（v0.7 版）

```text
POST /api/rag/chat 或 /chat/stream
  │
  ├─ 加载会话历史（第 31 课）
  ├─ retrieve_with_history(question, history)
  │     = HybridRetriever.retrieve → query rewrite → hybrid → RRF → rerank → 阈值过滤
  ├─ results.hits 为空 → 拒答（hit=false，不调用 LLM！）
  ├─ build_context(hits) → context_text + sources
  ├─ build_messages(question, context_text) → LLM 流式生成
  └─ 输出 delta*/done(answer, sources, hit=true, degraded=results.degraded)
```

**注意**：`degraded` 现在有两层含义：检索降级（Rerank/向量失败）或 LLM 降级（模板回答）。建议在响应里细分 `degraded_stage`（`rerank` / `vectors` / `llm` / null），前端可展示不同提示——这是第 32 课工程化的内容。

---

## 8. 踩坑速查

| 现象 | 原因 | 解决 |
| :--- | :--- | :--- |
| 关键词问题（"满 30 减 5"）查不到 | 只用了向量或 BM25 没分词 | 混合检索；确保数字/专有名词进入 BM25 词项 |
| 向量命中但 BM25 为空 | 查询只有口语、"的/吗"太多 | 停用词表 + 改写；BM25 空结果不影响融合 |
| RRF 结果不稳定 | `k` 太小导致头部太极端 / 两路分数未去重 | 固定 `k=60`；融合以 chunk_id 去重；用评估集调 `VECTOR_TOP_K/BM25_TOP_K` |
| 多轮追问答非所问 | 没做查询改写 | 接入 `rewrite_query`，检索用 `rewritten_query` 而不是原问题 |
| 改写把问题改歪了 | Prompt 不严 / 模型温度高 | 改写用低 temperature（0.1~0.2）；结果过长/为空回退原问题；用评估集抽查 |
| Rerank 延迟很高 | 候选太多（50~100 个）+ 模型慢 | 候选控制 15~25；Rerank 设 2~5s 超时，失败直接保留 RRF |
| Rerank 把好结果过滤掉了 | 阈值照抄/分数尺度不同 | 用评估集看分数分布；阈值配置化；先放宽（宁可多给一块）再收紧 |
| 回答里的引用号对不上来源 | 上下文组装顺序变了但 sources 没同步 / 模型瞎编编号 | `build_context` 同源生成编号与 sources；Prompt 要求只引用给定编号；前端按编号展示 |
| 同一个小节召回多个块导致重复 | 没有按 section 去重 | `seen_sections` 去重；父子块时检索子块、返回父块 |
| 入库后 BM25 搜不到新文档 | BM25 内存索引没重建 | 入库成功后重建/刷新 BM25 索引；或定时刷新 |
| 中文 tokenize 后单字太多 | 没装 jieba 或停用词表太小 | 安装 jieba；扩展停用词；把分词结果打到日志抽检 |
| 向量库挂了整条链 500 | 没有降级 | 向量失败降级 BM25；Rerank 失败降级 RRF；两者都空再走旧关键词/mock 检索并标记 `degraded` |

---

## 9. 本课小结与思考

- 混合检索 = 向量（语义）+ BM25（精确词）互补；RRF 只看排名做融合，简单鲁棒；
- 多轮对话必须**先改写查询**再检索（拿掉"那…呢"之类的上下文依赖）；
- Cross-Encoder Rerank 对 Top20 精排，**阈值拒答**是减少幻觉的关键；阈值用评估集校准；
- 上下文组装要带编号、按 section 去重、受 token 预算约束；没有命中就不要调用 LLM；
- 每一层都要有降级路径：向量挂→BM25；Rerank 挂→RRF 顺序；全挂→旧库兜底。

**课后练习**：

1. 用 5 个问题分别测试：纯向量 Top3、纯 BM25 Top3、混合 RRF Top3、加 Rerank Top3；人工记录哪个更相关。
2. 构造多轮对话："订单取消后退款多久到账？" → "那优惠券呢？" 对比改写前后的检索结果。
3. 故意把 `RERANK_URL` 配错，确认接口仍能返回回答且 `degraded=true`（而不是 500）。
4. 让 `build_context` 的 `max_chars` 从 4000 降到 1200，用第 30 课的评估集观察回答准确率和延迟的变化。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md) · ⬅️ [上一课：第 28 课](28-第28课-Embedding分块与向量数据库.md) · ➡️ [下一课：第 30 课：RAG 评估与持续迭代](30-第30课-RAG评估与持续迭代.md)
