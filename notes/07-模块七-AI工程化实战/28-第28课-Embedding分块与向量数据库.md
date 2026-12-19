# 第 28 课：Embedding、分块与向量数据库

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 27 课：接入真实大模型与流式输出](27-第27课-接入真实大模型与流式输出.md) · ➡️ 下一课：[第 29 课：混合检索、查询改写与 Rerank](29-第29课-混合检索查询改写与Rerank.md)

> 🎬 **项目进度**：你的客服现在靠"中文二元组重合"检索知识库。用户问"**几天能收到**"而文档写的是"**配送时效 3 天**"——字面不重合就查不到。这一课给奶茶星球装上真正的**语义检索底座**：把门店文档切块 → Embedding 向量化 → 存入向量数据库 Qdrant，并且支持"文档更新后增量重建"，不再全量重跑。
>
> 🎯 **本课目标**：
> 1. 理解 Embedding、相似度、向量维度和"入库/查询必须同一模型"
> 2. 掌握 5 种分块策略与元数据设计（这是 RAG 质量的隐形上限）
> 3. 用 `httpx` 封装 Embedding 客户端（批量、超时、重试）
> 4. 用 Qdrant HTTP API 完成建集合、批量写入、检索、按文档删除；了解 Pgvector 替代方案
> 5. 写出幂等、可增量的知识入库 Pipeline `ingest.py`

---

## 1. 为什么需要 Embedding？

### 1.1 关键词检索的三个死穴

| 问题 | 例子 | 关键词/二元组检索 | 向量语义检索 |
| :--- | :--- | :--- | :--- |
| 同义表达 | "几天能收到" vs "配送时效/送达时间" | ❌ 很多字对不上 | ✅ 语义相近 |
| 错别字/口语 | "优惠卷能一块用吗" vs "优惠券不可叠加" | 部分命中 | ✅ 高概率命中 |
| 跨语言/缩写 | "VIP discount" vs "会员折扣" | ❌ | ✅ 多语言模型可命中 |

**Embedding（嵌入）**：把一段文本映射成一个固定长度的浮点向量（如 1024 维），语义越相近的文本，向量在空间里的方向越接近。

```text
"优惠券可以叠加使用吗"  ──Embedding──▶ [0.012, -0.083, 0.221, ...]   (1024 维)
"每笔订单限用一张优惠券" ──Embedding──▶ [0.010, -0.079, 0.218, ...]   (1024 维)
"今天天气怎么样"        ──Embedding──▶ [-0.310, 0.402, -0.115, ...]  (1024 维)

前两个向量夹角很小（余弦相似度高）→ 即使字面不同也能召回；
第三个向量方向完全不同 → 不相关，可被阈值过滤。
```

### 1.2 相似度度量

| 度量 | 公式直觉 | 使用要点 |
| :--- | :--- | :--- |
| **余弦相似度 Cosine** | `cos(a,b) = a·b / (‖a‖‖b‖)`，取值 [-1, 1] | 文本最常用；向量归一化后等价于内积；Qdrant 选 `Cosine` 即可 |
| 内积 Dot | `a·b` | 速度快，但受向量长度影响（模型输出已归一化时可用） |
| 欧氏距离 Euclidean | `‖a-b‖` | 图像/特征常用 |

> **归一化提醒**：有的 Embedding 模型输出未归一化。若用 Cosine 距离 Qdrant 内部会自动归一化；如果你自己算内积，入库与查询都要先 `math.sqrt(sum(x*x))` 归一化，且**一致**处理。

### 1.3 常用 Embedding 模型

| 模型 | 常见维度 | 特点 | 接入方式 |
| :--- | :--- | :--- | :--- |
| **bge-m3**（BAAI） | 1024 | 中文/多语言强，支持稠密+稀疏+多向量；开源可自部署 | TEI / Infinity / Ollama / 硅基流动等 OpenAI 兼容或专用接口 |
| bge-large-zh-v1.5 | 1024 | 中文经典 | TEI 等 |
| text-embedding-3-small（OpenAI） | 1536（可缩短） | 便宜、多语言、云端免运维 | OpenAI `/v1/embeddings` |
| text-embedding-3-large | 3072 | 精度更高、成本更高 | OpenAI `/v1/embeddings` |
| 通义 text-embedding-v3 / v4 | 1024/768/512 可配 | 国内合规、DashScope 提供 | DashScope `/compatible-mode/v1/embeddings` |

**铁律**：

1. **入库和查询必须用同一个模型、同一版本、同一维度**——换了模型要全量重建索引，不能混用；
2. 维度写进集合配置（Qdrant `size`），不一致会直接写入失败；
3. 记录模型名到索引元数据（`embedding_model`），方便排查和灰度切换。

---

## 2. 文档分块（Chunking）：RAG 质量的隐形上限

LLM 的上下文窗口有限、Embedding 对长文本会"把多个主题挤成一个向量"导致检索模糊。所以要先把文档切成 300~800 字的块。

### 2.1 分块策略对比

| 策略 | 做法 | 优点 | 缺点 | 适用 |
| :--- | :--- | :--- | :--- | :--- |
| 固定长度 | 每 N 字切一刀，块间重叠 10%~15% | 简单、可控 | 可能把一句话/一个规则切两半 | 通用兜底 |
| 递归/结构感知 | 按 标题 → 段落 → 句子 递归切 | 语义完整 | 实现稍复杂 | FAQ / Markdown / 手册（推荐） |
| 按分隔符 | 按 `。！？；` / 空行切后再合并 | 句子完整 | 超长段落需二次切 | 客服文档 |
| 语义分块 | 相邻句子 embedding 相似度骤降处切 | 主题最纯 | 成本高、慢 | 长文、合同、技术文档 |
| **父子块 Parent-Child** | 小块用于检索，返回给 LLM 时换成它所属的大块 | 检索精准 + 上下文完整 | 存储与映射复杂 | 生产进阶推荐 |

**块大小经验**：中文 FAQ/规则类 300~600 字、重叠 50~100 字；最好用你的评估集（第 30 课）去比较 300 / 500 / 800 哪个 Hit Rate 高。

### 2.2 元数据设计（payload）

每个 chunk 除了文本和向量，还必须保存**可过滤、可展示、可溯源**的元数据：

| 字段 | 说明 | 用途 |
| :--- | :--- | :--- |
| `chunk_id` | 确定性 UUID（uuid5） | 幂等 upsert、评估对齐、引用 |
| `doc_id` | 文档唯一 ID（如 `KB001`） | 按文档删除 / 评估命中判断 |
| `title` | 文档标题 | 来源展示 |
| `content` | 块文本 | 拼 Prompt |
| `section` | 标题路径 / 段落序号 | 引用更精细 |
| `tags` | 标签列表 | 过滤或特征 |
| `doc_version` | 文档版本（如 `v2` 或内容哈希前 8 位） | 增量更新、避免旧块残留 |
| `embedding_model` | 生成向量所用模型 | 防混用、灰度迁移 |
| `updated_at` | 更新时间 | 过期清理、审计 |
| `visibility` | 可见范围（`public` / `member` / `internal`） | 多租户/权限过滤（重要） |

### 2.3 切块代码 `ai-service/chunking.py`

```python
# ai-service/chunking.py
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
            # 在 [start + chunk_size//2, end] 范围内找最后的句子边界
            window = text[start + chunk_size // 2:end]
            cut_at = max(window.rfind(p) for p in "。！？；\n")
            if cut_at != -1:
                end = start + chunk_size // 2 + cut_at + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def chunk_markdown(title: str, content: str, *, chunk_size: int = 450, overlap: int = 80) -> list[dict]:
    """按 Markdown 标题/段落优先切，再对超长段落做 split_text。"""
    blocks = re.split(r"(?m)^(#{1,6})\s+(.+)$", content)
    # blocks: [前导文本, '##', '标题', 正文, '###', '子标题', 正文, ...]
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
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def chunk_id(doc_id: str, doc_version: str, index: int, content: str) -> str:
    """确定性 chunk id：同一文档同一版本同一内容重跑会得到同一个 UUID，天然幂等。"""
    key = f"{doc_id}:{doc_version}:{index}:{hashlib.md5(content.encode('utf-8')).hexdigest()}"
    return str(uuid.uuid5(CHUNK_NAMESPACE, key))
```

**为什么要确定性 ID？** 重新运行入库脚本时，同内容覆盖同一 `point_id`，不会产生重复数据；修改了文档内容后 `doc_version` 变化，旧 chunk 会通过"按 doc_id 删除旧版本"清理掉。

```python
# 一个完整的知识文档变成了什么
doc = {"id": "KB002", "title": "优惠券使用规则", "content": "...（长文）...", "tags": ["优惠券"]}
doc_version = content_version(doc["content"])           # 12 位哈希
chunks = chunk_markdown(doc["title"], doc["content"])  # 按标题/段落切
# 每块 → {"chunk_id": uuid5, "doc_id": "KB002", "title": "...", "section": "...", "content": "...", ...}
```

---

## 3. Embedding 客户端 `ai-service/embeddings.py`

```python
# ai-service/embeddings.py
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import random
from dataclasses import dataclass

import httpx


class EmbeddingError(RuntimeError):
    pass


@dataclass
class EmbeddingConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = "BAAI/bge-m3"
    dimension: int = 1024
    batch_size: int = 16
    timeout_seconds: float = 20.0

    @classmethod
    def from_env(cls) -> "EmbeddingConfig":
        return cls(
            base_url=os.getenv("EMBEDDING_BASE_URL", "").strip().rstrip("/"),
            api_key=os.getenv("EMBEDDING_API_KEY", "").strip(),
            model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3").strip(),
            dimension=int(os.getenv("EMBEDDING_DIMENSION", "1024")),
            batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "16")),
            timeout_seconds=float(os.getenv("EMBEDDING_TIMEOUT_SECONDS", "20")),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


def _fake_embedding(text: str, dim: int) -> list[float]:
    """离线/单元测试用：确定性伪向量（正常化），千万别用于生产检索质量评估。"""
    raw = hashlib.sha256(text.encode("utf-8")).digest()
    vals = [((raw[i % len(raw)] / 255.0) * 2 - 1) for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in vals)) or 1.0
    return [v / norm for v in vals]


class EmbeddingClient:
    def __init__(self, config: EmbeddingConfig | None = None):
        self.config = config or EmbeddingConfig.from_env()
        self._client = httpx.AsyncClient(timeout=self.config.timeout_seconds)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """批量向量化；不启用真实模型时返回伪向量（测试/离线模式）。"""
        if not texts:
            return []
        if not self.config.enabled:
            return [_fake_embedding(t, self.config.dimension) for t in texts]

        url = f"{self.config.base_url}/embeddings"
        headers = {"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"}
        all_vectors: list[list[float]] = []

        for i in range(0, len(texts), self.config.batch_size):
            batch = texts[i:i + self.config.batch_size]
            payload = {"model": self.config.model, "input": batch, "encoding_format": "float"}
            # 少数平台要求 dimensions；不需要时忽略即可，可按平台扩展
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    resp = await self._client.post(url, headers=headers, json=payload)
                    if resp.status_code != 200:
                        raise EmbeddingError(f"Embedding HTTP {resp.status_code}: {resp.text[:200]}")
                    data = resp.json()["data"]
                    # 注意：返回顺序可能不保证，按 index 排序更稳
                    data.sort(key=lambda d: d.get("index", 0))
                    vectors = [d["embedding"] for d in data]
                    if len(vectors) != len(batch):
                        raise EmbeddingError(f"Embedding 数量不符: 期望 {len(batch)} 得到 {len(vectors)}")
                    all_vectors.extend(vectors)
                    last_err = None
                    break
                except (httpx.TimeoutException, httpx.TransportError, EmbeddingError) as e:
                    last_err = e
                    if attempt < 2:
                        await asyncio.sleep(0.5 * (2 ** attempt) + random.uniform(0, 0.2))
            if last_err:
                raise last_err

        return all_vectors
```

**要点**：

- Embedding **通常比聊天便宜但量大**（入库一次成千上万块），批量 + 重试很关键；云端有 RPM/TPM 限制时把 `BATCH_SIZE` 调小并加并发上限（`asyncio.Semaphore(4)`）；
- `encoding_format: "float"` 是一般 OpenAI 兼容默认；若平台返回 base64 需自行解码（文档为准）；
- 对返回的 `data` 按 `index` 排序——有的服务不保证顺序；
- Embedding 的**输入长度上限**（如 512/8192 token）要小于分块上限，超长会被截断或报错。

---

## 4. 向量数据库选型与 Qdrant 实战

### 4.1 选型表

| 向量库 | 部署 | 优势 | 适用 |
| :--- | :--- | :--- | :--- |
| **Qdrant** | 单容器/集群 | Rust 高性能、payload 过滤强、REST/gRPC 清晰、易上手 | 中小团队首选（本课采用） |
| **Pgvector** | PostgreSQL 扩展 | 与业务表同库事务、SQL 统一、省运维 | 已有 PG、数据量 ≤ 千万级 |
| **Milvus** | 分布式组件多 | 十亿级、GPU 索引、企业级 | 大规模检索平台 |
| Elasticsearch / OpenSearch | 已有 ELK | 全文 + 向量混合一体 | 已有全文检索体系 |
| Redis Stack（RediSearch） | 已有 Redis | 低延迟、缓存+向量一体 | 小规模、低延迟 |
| FAISS / Chroma | 嵌入式/轻量 | 零依赖原型 | 学习、PoC、单机 |

### 4.2 在 Compose 中加入 Qdrant

```yaml
# docker-compose.yml 的 services 下追加
  qdrant:
    image: qdrant/qdrant:v1.12.4
    container_name: milktea-qdrant
    ports:
      - "6333:6333"     # HTTP API / Dashboard: http://localhost:6333/dashboard
      - "6334:6334"     # gRPC
    volumes:
      - qdrant-data:/qdrant/storage
    healthcheck:
      test: ["CMD-SHELL", "bash -c ':> /dev/tcp/127.0.0.1/6333' || exit 1"]
      interval: 10s
      timeout: 3s
      retries: 5
    restart: unless-stopped
# volumes 下追加：
#   qdrant-data:
```

Python 环境中 Qdrant 地址：`QDRANT_URL=http://localhost:6333`（本地）/`http://qdrant:6333`（Compose 内）。

### 4.3 Qdrant 核心概念与 HTTP API

| 概念 | 说明 |
| :--- | :--- |
| Collection（集合） | 类似表，创建时指定向量维度 `size` 和距离 `Cosine` |
| Point（点） | 一条记录 = `id` + `vector` + `payload`（元数据） |
| Payload Index | 给 `doc_id`、`visibility` 等字段建索引，过滤才高效 |
| Search | 传查询向量 + `limit` + `filter` + `with_payload` 返回相似点与分数 |
| Alias（别名） | 逻辑集合名指向物理集合，配合蓝绿切换（第 32 课） |

```bash
# 手动体验（Container 启动后）
curl http://localhost:6333/collections
curl http://localhost:6333/dashboard   # 浏览器看数据
```

### 4.4 封装 `ai-service/vector_store.py`

```python
# ai-service/vector_store.py
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    payload: dict[str, Any]


class VectorStoreError(RuntimeError):
    pass


class QdrantVectorStore:
    def __init__(self, url: str | None = None, collection: str | None = None,
                 api_key: str | None = None, dimension: int | None = None):
        self.url = (url or os.getenv("QDRANT_URL", "http://localhost:6333")).rstrip("/")
        self.collection = collection or os.getenv("QDRANT_COLLECTION", "milktea_kb")
        self.dimension = dimension or int(os.getenv("EMBEDDING_DIMENSION", "1024"))
        headers = {"Content-Type": "application/json"}
        if api_key := (api_key or os.getenv("QDRANT_API_KEY", "").strip()):
            headers["api-key"] = api_key
        self._client = httpx.AsyncClient(base_url=self.url, headers=headers, timeout=10.0)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def ensure_collection(self) -> None:
        resp = await self._client.get(f"/collections/{self.collection}")
        if resp.status_code == 200:
            size = resp.json()["result"]["config"]["params"]["vectors"]["size"]
            if size != self.dimension:
                raise VectorStoreError(f"集合 {self.collection} 维度 {size} != 期望 {self.dimension}，请重建或换集合名")
            return
        if resp.status_code != 404:
            raise VectorStoreError(f"检查集合失败: {resp.status_code} {resp.text[:200]}")

        create = await self._client.put(
            f"/collections/{self.collection}",
            json={
                "vectors": {"size": self.dimension, "distance": "Cosine"},
                # HNSW 参数：m 越大召回越好内存越多；生产按评估调
                "hnsw_config": {"m": 16, "ef_construct": 100},
            },
        )
        if create.status_code not in (200, 201):
            raise VectorStoreError(f"建集合失败: {create.status_code} {create.text[:200]}")
        # payload 索引（可选但生产推荐；过滤字段建立索引）
        for field in ("doc_id", "visibility", "doc_version"):
            await self._client.put(
                f"/collections/{self.collection}/index?wait=true",
                json={"field_name": field, "field_schema": "keyword"},
            )

    async def upsert(self, points: list[dict]) -> None:
        """points: [{"id": uuid, "vector": [...], "payload": {...}}]"""
        if not points:
            return
        resp = await self._client.put(
            f"/collections/{self.collection}/points?wait=true",
            json={"points": points},
        )
        if resp.status_code not in (200, 201):
            raise VectorStoreError(f"写入向量失败: {resp.status_code} {resp.text[:200]}")

    async def delete_by_doc(self, doc_id: str) -> None:
        """按文档删除旧 chunk（增量重建前清理）"""
        resp = await self._client.post(
            f"/collections/{self.collection}/points/delete?wait=true",
            json={"filter": {"must": [{"key": "doc_id", "match": {"value": doc_id}}]}},
        )
        if resp.status_code not in (200, 201):
            raise VectorStoreError(f"删除文档向量失败: {resp.status_code} {resp.text[:200]}")

    async def search(self, vector: list[float], top_k: int = 8, *,
                     visibility: str | None = None, doc_id: str | None = None) -> list[VectorHit]:
        must: list[dict] = []
        if visibility:
            must.append({"key": "visibility", "match": {"value": visibility}})
        if doc_id:
            must.append({"key": "doc_id", "match": {"value": doc_id}})
        body: dict[str, Any] = {"vector": vector, "limit": top_k, "with_payload": True}
        if must:
            body["filter"] = {"must": must}
        resp = await self._client.post(f"/collections/{self.collection}/points/search", json=body)
        if resp.status_code != 200:
            raise VectorStoreError(f"向量检索失败: {resp.status_code} {resp.text[:200]}")
        result = resp.json().get("result", [])
        return [VectorHit(str(p["id"]), float(p["score"]), p.get("payload") or {}) for p in result]

    async def health(self) -> bool:
        try:
            r = await self._client.get("/readyz", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False
```

> **`/readyz` 说明**：Qdrant 1.x 提供 `/readyz` 与 `/healthz`；若镜像版本不同返回 404，可改用 `GET /collections` 判断。

### 4.5 Pgvector 替代写法（如果你已有 PostgreSQL）

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS kb_chunks (
    chunk_id     UUID PRIMARY KEY,
    doc_id       VARCHAR(64) NOT NULL,
    title        VARCHAR(200) NOT NULL,
    section      VARCHAR(200),
    content      TEXT NOT NULL,
    doc_version  VARCHAR(32) NOT NULL,
    visibility   VARCHAR(20) NOT NULL DEFAULT 'public',
    embedding    vector(1024) NOT NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_kb_doc ON kb_chunks(doc_id);
-- HNSW + 余弦距离
CREATE INDEX IF NOT EXISTS idx_kb_emb ON kb_chunks
    USING hnsw (embedding vector_cosine_ops);
```

```sql
-- 检索（:embedding 传 '[...]' 形式的向量字面量参数）
SELECT chunk_id, doc_id, title, content,
       1 - (embedding <=> :embedding) AS score
FROM kb_chunks
WHERE visibility = 'public'
ORDER BY embedding <=> :embedding
LIMIT 8;
```

> **何时选 Pgvector**：业务已经在 PostgreSQL、数据量不大、希望向量和业务数据同库事务/备份；硬伤是超大规模检索性能不如专用向量库。Qdrant 用起来更"向量原生"（payload 过滤、alias、dashboard），本课主线用 Qdrant。

---

## 5. 知识入库 Pipeline `ai-service/ingest.py`

流程：`加载文档 → 清洗/归一化 → 版本号 → 切块 → 批量 Embedding → 按 doc 删除旧块 → upsert 新块 → 校验数量`。

```python
# ai-service/ingest.py
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from chunking import chunk_markdown, content_version, chunk_id
from embeddings import EmbeddingClient
from vector_store import QdrantVectorStore
from knowledge_base import KNOWLEDGE_BASE  # 生产可换为读取 docs/*.md


async def ingest_documents(docs: list[dict], *, store: QdrantVectorStore, embedder: EmbeddingClient) -> int:
    await store.ensure_collection()
    total = 0
    for doc in docs:
        doc_id = doc["id"]
        version = content_version(doc["content"])
        chunks = chunk_markdown(doc["title"], doc["content"])
        if not chunks:
            continue

        texts = [f"{c['section']}\n{c['content']}" for c in chunks]   # 拼上标题路径再向量化：语义更完整
        vectors = await embedder.embed(texts)                         # 批量向量化

        now = datetime.now(timezone.utc).isoformat()
        points = []
        for idx, (chunk, text, vec) in enumerate(zip(chunks, texts, vectors)):
            points.append({
                "id": chunk_id(doc_id, version, idx, text),
                "vector": vec,
                "payload": {
                    "chunk_id": chunk_id(doc_id, version, idx, text),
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

        # 关键顺序：先删旧文档块，再写新块（简单可靠；大规模生产建议双集合并切换别名，见第 32 课）
        await store.delete_by_doc(doc_id)
        await store.upsert(points)
        total += len(points)
        print(f"[ingest] {doc_id}《{doc['title']}》v={version} chunks={len(points)} model={embedder.config.model}")
    return total


async def main() -> None:
    embedder = EmbeddingClient()
    store = QdrantVectorStore(dimension=embedder.config.dimension)
    try:
        n = await ingest_documents(KNOWLEDGE_BASE, store=store, embedder=embedder)
        print(f"[ingest] 完成，共写入 {n} 个 chunk -> collection={store.collection}")
    finally:
        await store.aclose()
        await embedder.aclose()


if __name__ == "__main__":
    asyncio.run(main())
```

### 5.1 运行与环境变量

```bash
# .env（不要提交）
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_API_KEY=sk-你的Key
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIMENSION=1024
QDRANT_URL=http://localhost:6333        # 容器内则 http://qdrant:6333
QDRANT_COLLECTION=milktea_kb_v1

# 本地跑（先启动 qdrant）
cd ai-service
.venv/Scripts/python.exe -m pip install qdrant-client  # 本课手写 httpx 不强制，仅可选
.venv/Scripts/python.exe ingest.py
```

**入库后自检**（向量库里真的有了吗）：

```bash
curl -s http://localhost:6333/collections/milktea_kb_v1 | python -m json.tool
# 看 points_count 是否 > 0；再试一次检索（用查询向量，简略）：
curl -s -X POST http://localhost:6333/collections/milktea_kb_v1/points/scroll \
  -H "Content-Type: application/json" -d '{"limit":1,"with_payload":true}' | python -m json.tool
```

### 5.2 增量更新与幂等

| 场景 | 做法 |
| :--- | :--- |
| 文档内容未变，重跑 | `doc_version` 与 `chunk_id` 相同 → 删除再 upsert 结果一致（幂等） |
| 文档内容变化 | 新 `doc_version`、新 `chunk_id` → 按 `doc_id` 删除旧块再写新块 |
| 新增文档 | 只对新增 `doc_id` 执行 ingest |
| 删除文档 | `delete_by_doc(doc_id)`（或做软删除/状态位） |
| 换 Embedding 模型 | **新集合** `milktea_kb_v2` 全量重建 + 校验后切流量（alias 蓝绿，见第 32 课）|
| 大文档批量 | 控制并发（Semaphore）、分批写入（每批 64~256 点）、记录失败可重试 |

> **不要做的两件事**：① 在同一个集合里混用两个 Embedding 模型的向量；② 只 upsert 不删旧块——改了规则后旧规则块仍然会被检索到，回答自相矛盾。

---

## 6. 踩坑速查

| 现象 | 原因 | 解决 |
| :--- | :--- | :--- |
| 集合已存在但维度不匹配 | `EMBEDDING_DIMENSION` 与集合 size 不同 / 换了模型 | 统一维度；重建集合或换新集合名 |
| Embedding 401/404 | `base_url` 少了 `/v1` 或多了 `/embeddings` | 代码统一拼 `/embeddings`，环境变量只写到 `/v1` |
| 检索结果相关性差 | 分块太大/没有标题上下文/模型与查询语言不匹配 | chunk 450 左右、拼标题路径再向量化；用第 30 课评估集对比 |
| 更新知识后仍回答旧内容 | 旧 chunk 没删 / 缓存没失效 / 索引没重建 | 按 doc_id 删除 + 版本号 + 第 32 课缓存 key 带 KB 版本 |
| 大量重复数据 | 每次用随机 UUID 写入 | 确定性 chunk_id（uuid5）幂等覆盖 |
| `points_count` 正常但检索为空 | 过滤条件字段没有建立索引 / `visibility` 写错 | 建 payload index；检查 filter 值与 payload 字段一致 |
| 入库很慢或限流 | 一次请求太多文本 / 网络串行 | 批量 Embedding `batch_size=16~32` + 并发上限 + 退避重试 |
| Docker 内连不上 `localhost:6333` | 容器内 localhost 是容器自己 | Compose 内用 `http://qdrant:6333` |
| 向量数据占满磁盘 | 没挂卷/未清理旧集合 | 挂 `qdrant-data` 卷；蓝绿切换后删除旧集合 |

---

## 7. 本课小结与思考

- Embedding 解决"语义相似"，把文本映射为向量；入库和查询必须同一模型/维度，余弦相似度是文本默认度量；
- 分块决定检索质量上限：结构感知 + 合适大小/重叠 + 元数据（doc_id/title/version/visibility）；确定性 chunk_id 保证幂等；
- Qdrant：Collection 维度/距离 → Point(id/vector/payload) → payload index → search + filter；Pgvector 是已有 PostgreSQL 场景的好选择；
- 入库 Pipeline 顺序：清洗 → 版本 → 切块 → 批量 Embedding → 按 doc_id 删除旧块 → upsert → 校验；换模型用新集合蓝绿切换；
- 有了向量库，下一步是**混合检索 + Rerank**（第 29 课）和**评估**（第 30 课）——不然你只知道"能用"，不知道"有多好"。

**课后练习**：

1. 启动 Qdrant，把 `knowledge_base.py` 的 6 篇文档入库，`scroll` 查看 `points_count` 应 > 6（说明真的切了块）。
2. 搭建一个 `FakeEmbedder`（用 `_fake_embedding`），让入库和检索**不依赖外网**也能跑通单元测试；再用真实 BGE-M3 跑一次对比。
3. 修改 `KB002` 的规则内容后重跑 `ingest.py`，验证旧版本块被删除、回答不再引用旧规则。
4. 把 `visibility=internal` 的文档入库，检索时传 `visibility="public"` 验证查不到，传 `internal` 才能查到（权限隔离雏形）。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md) · ⬅️ [上一课：第 27 课](27-第27课-接入真实大模型与流式输出.md) · ➡️ [下一课：第 29 课：混合检索、查询改写与 Rerank](29-第29课-混合检索查询改写与Rerank.md)
