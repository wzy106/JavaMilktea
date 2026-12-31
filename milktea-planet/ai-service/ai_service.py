"""
奶茶星球 AI 服务（FastAPI，v0.7 P1–P7 核心）
- POST /api/ai/recommend          AI 饮品推荐（规则；可替换为 LLM）
- POST /api/rag/chat              RAG 智能客服（非流式）：安全护栏 → 会话 → 缓存 → 混合检索/改写/Rerank → LLM → 兜底
- POST /api/rag/chat/stream       RAG 智能客服（SSE 真流式：LLM stream=True）
- GET  /health                    健康检查
- GET  /metrics                   Prometheus 指标

未配置 LLM_BASE_URL / LLM_API_KEY 时使用确定性模板 mock 回答（degraded=true），零外部依赖可运行。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Literal, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from bm25_index import Bm25Index
from cache import AnswerCache, get_kb_version, make_cache_key
from embeddings import EmbeddingClient
from guardrails import (
    MAX_QUESTION_CHARS,
    sanitize_model_output,
    sanitize_stream_delta,
    strip_invalid_citations,
    validate_question,
)
from knowledge_base import retrieve_context
from llm_client import LLMClient, LLMConfig, LLMError, LLMUsage, close_llm_client, get_llm_client
from prompts import PROMPT_VERSION, REFUSAL_TEXT, build_messages
from rate_limit import TokenBucketLimiter
from rerank import Reranker
from retrieval import HybridRetriever, build_local_chunks
from session_store import SessionStore, safe_session_id
from trace import get_trace_id, log, set_trace_id
from telemetry import (
    AI_CACHE_LOOKUPS,
    AI_DEGRADED,
    AI_GUARDRAIL,
    estimate_tokens,
    metrics_response,
    observe_llm,
    observe_retrieval,
    observe_ttft,
    record_llm_usage,
    record_request,
)
from vector_store import QdrantVectorStore

# ==================== 应用级运行时依赖 ====================
class AiRuntime:
    def __init__(self):
        self.embedder = EmbeddingClient()
        self.vector_store = QdrantVectorStore(dimension=self.embedder.config.dimension)
        self.bm25 = Bm25Index()
        self.bm25.build(build_local_chunks())
        self.reranker = Reranker()
        self.retriever = HybridRetriever(
            embedder=self.embedder,
            vector_store=self.vector_store,
            bm25=self.bm25,
            reranker=self.reranker,
        )
        self.sessions = SessionStore()
        self.cache = AnswerCache()
        self.limiter = TokenBucketLimiter()
        self._kb_alias_cache: tuple[float, str] | None = None

    async def active_kb_version(self) -> str:
        """当前生效的知识库版本：优先取 Qdrant Alias 指向的物理集合名（如 milktea_kb_v2），
        使蓝绿切换后缓存自动失效且无需重启；Alias 不存在/查询失败时回退 KB_VERSION 环境变量。
        结果短时缓存（KB_VERSION_CACHE_TTL_SECONDS，默认 30s）避免每次请求都查 Qdrant。"""
        ttl = float(os.getenv("KB_VERSION_CACHE_TTL_SECONDS", "30"))
        now = time.time()
        if self._kb_alias_cache and (now - self._kb_alias_cache[0]) < ttl:
            return self._kb_alias_cache[1]
        version = get_kb_version()
        try:
            target = await asyncio.wait_for(self.vector_store.get_alias_target(), timeout=1.0)
            if target:
                version = target
        except Exception:
            pass
        self._kb_alias_cache = (now, version)
        return version

    async def aclose(self) -> None:
        closers = [
            ("close", self.sessions),
            ("close", self.cache),
            ("close", self.limiter),
            ("aclose", self.reranker),
            ("aclose", self.vector_store),
            ("aclose", self.embedder),
        ]
        for method, obj in closers:
            fn = getattr(obj, method, None)
            if fn is not None:
                try:
                    await fn()
                except Exception:
                    pass


_runtime: AiRuntime | None = None


def get_runtime() -> AiRuntime:
    global _runtime
    if _runtime is None:
        _runtime = AiRuntime()
    return _runtime


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _runtime
    get_llm_client()
    await asyncio.to_thread(get_runtime)   # 构建 BM25 索引（首次 jieba 初始化稍慢）
    try:
        yield
    finally:
        if _runtime is not None:
            await _runtime.aclose()
            _runtime = None
        await close_llm_client()


app = FastAPI(title="MilkTea Planet AI Service", version="0.7.0", lifespan=lifespan)


@app.middleware("http")
async def trace_middleware(request, call_next):
    """沿用/生成 X-Trace-Id，写入 contextvar 并回写响应头；/api/* 请求记录一行带 trace 的访问日志。"""
    trace_id = set_trace_id(request.headers.get("X-Trace-Id"))
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Trace-Id"] = trace_id
    if request.url.path.startswith("/api/"):
        elapsed_ms = (time.perf_counter() - started) * 1000
        log(f"{request.method} {request.url.path} -> {response.status_code} ({elapsed_ms:.0f}ms)")
    return response

# ==================== 模拟菜单（推荐用） ====================
MENU = [
    {"name": "波霸奶茶", "category": "奶茶", "price_cents": 1550, "tags": ["经典", "有嚼劲", "甜"]},
    {"name": "满杯柠檬茶", "category": "果茶", "price_cents": 1200, "tags": ["清爽", "酸甜", "解腻"]},
    {"name": "生椰拿铁", "category": "咖啡", "price_cents": 1800, "tags": ["提神", "香浓", "低糖"]},
    {"name": "芋泥波波奶绿", "category": "奶茶", "price_cents": 1700, "tags": ["饱腹", "甜", "经典"]},
]


async def _validation_error_handler(request: Request, exc: RequestValidationError):
    if request.url.path == "/api/ai/recommend":
        # 推荐接口参数错误统一按 400 返回（与后端参数校验约定一致）
        return JSONResponse(status_code=400, content=jsonable_encoder({"detail": exc.errors()}))
    return await request_validation_exception_handler(request, exc)


app.add_exception_handler(RequestValidationError, _validation_error_handler)


class RecommendRequest(BaseModel):
    mood: str = Field(default="开心", description="当前心情：开心/疲惫/焦虑/想吃点甜的...")
    preference: Literal["奶茶", "果茶", "咖啡"] = Field(default="奶茶", description="偏好的品类：奶茶/果茶/咖啡")
    max_price_cents: Optional[int] = Field(default=None, ge=100, le=100000, description="能接受的最高单价（分）")
    member_id: Optional[int] = Field(default=None, description="会员 ID（由 Java 网关传入）")


class RecommendItem(BaseModel):
    name: str
    reason: str
    price_cents: int


class RecommendResponse(BaseModel):
    code: int = 200
    message: str = "success"
    degraded: bool = False
    recommendations: list[RecommendItem] = []


def recommend_by_rules(req: RecommendRequest) -> list[RecommendItem]:
    candidates = [d for d in MENU if d["category"] == req.preference] or MENU
    if req.max_price_cents is not None:
        candidates = [d for d in candidates if d["price_cents"] <= req.max_price_cents]

    mood_reason = {
        "疲惫": "提神醒脑，缓解疲惫",
        "焦虑": "甜甜的让你放松一下",
        "开心": "好心情配好喝的，绝配",
        "解腻": "清爽解腻",
    }
    reason = mood_reason.get(req.mood, f"符合你「{req.mood}」的心情")
    return [
        RecommendItem(name=d["name"], reason=f"{reason}（{','.join(d['tags'][:2])}）",
                      price_cents=d["price_cents"])
        for d in candidates[:3]
    ]


# ==================== RAG 模型 ====================
class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="用户问题")
    user_id: Optional[int] = Field(default=None, description="会员 ID（由 Java 网关传入）")
    session_id: Optional[str] = Field(default=None, max_length=64, description="会话 ID（可空，服务端生成）")


class Source(BaseModel):
    title: str
    snippet: str


class ChatResponse(BaseModel):
    code: int = 200
    message: str = "success"
    answer: str
    sources: list[Source] = []
    hit: bool = True
    degraded: bool = False
    degraded_stage: Optional[str] = None
    prompt_version: str = PROMPT_VERSION
    session_id: Optional[str] = None
    cached: bool = False
    kb_version: Optional[str] = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "milktea-ai",
        "version": "0.7.0",
        "llm_enabled": LLMConfig.from_env().enabled,
        "kb_version": get_kb_version(),
    }


@app.get("/metrics")
def metrics():
    content, media_type = metrics_response()
    return Response(content=content, media_type=media_type)


@app.post("/api/ai/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    try:
        items = recommend_by_rules(req)
        if not items:
            raise HTTPException(status_code=404, detail="没有符合条件（偏好/预算）的饮品")
        return RecommendResponse(recommendations=items)
    except HTTPException:
        raise
    except Exception as e:
        log(f"[ERROR] recommend failed: {e}")
        raise HTTPException(status_code=500, detail="AI 推荐服务内部错误")


# ==================== RAG 内部逻辑 ====================
def _validate_question(question: str) -> str:
    ok, normalized, reason = validate_question(question)
    if not ok:
        if "注入" in reason:
            label = "injection"
        elif str(MAX_QUESTION_CHARS) in reason or "500" in reason:
            label = "too_long"
        elif "为空" in reason:
            label = "empty"
        else:
            label = "validation"
        AI_GUARDRAIL.labels(reason=label).inc()
        raise HTTPException(status_code=400, detail=reason)
    return normalized


def _llm_session_id(member_key, session_id: str) -> str:
    return f"milktea-planet-{member_key}-{session_id}"


async def _check_rate_limit(member_key) -> None:
    if os.getenv("AI_RATE_LIMIT_ENABLED", "true").lower() not in ("1", "true", "yes", "on"):
        return
    limiter = get_runtime().limiter
    user_cap = int(os.getenv("AI_RATE_USER_PER_MINUTE", "20"))
    if not await limiter.allow(f"ratelimit:ai:user:{member_key}",
                               capacity=user_cap, refill_per_sec=max(user_cap / 60.0, 0.01)):
        raise HTTPException(status_code=429, detail="提问太频繁啦，请稍后再试～")
    gcap = int(os.getenv("AI_RATE_GLOBAL_CAPACITY", "40"))
    grefill = float(os.getenv("AI_RATE_GLOBAL_PER_SECOND", "20"))
    if not await limiter.allow("ratelimit:ai:global", capacity=gcap, refill_per_sec=grefill):
        raise HTTPException(status_code=503, detail="AI 客服当前请求过多，请稍后再试")


def _mock_answer(contexts: list[dict]) -> str:
    parts = []
    for i, doc in enumerate(contexts, start=1):
        sentences = [s for s in re.split(r"(?<=[。；])", doc.get("content", "")) if s.strip()]
        parts.append(f"[{i}] {doc.get('title', '未知来源')}：{''.join(sentences[:2])}")
    return "根据门店知识库，为您解答如下：\n" + "\n".join(f"- {p}" for p in parts) + "\n（如需进一步帮助，请联系人工客服）"


def _sources_from_contexts(contexts: list[dict]) -> list[dict]:
    return [
        {"title": d.get("title", "未知来源"),
         "snippet": d.get("content", "")[:80] + ("..." if len(d.get("content", "")) > 80 else "")}
        for d in contexts
    ]


async def _retrieve_contexts(question: str, history: list[dict], llm_sid: str):
    """混合检索 → 无结果时回退 v0.6 关键词检索；返回 (contexts, degraded, stage, route)。"""
    rt = get_runtime()
    degraded = False
    stage: Optional[str] = None
    route = "hybrid"
    contexts: list[dict] = []
    try:
        rr = await rt.retriever.retrieve(question, history=history, visibility="public", session_id=llm_sid)
        contexts, degraded, stage, route = rr.contexts, rr.degraded, rr.degraded_stage, rr.route
    except Exception as e:
        log(f"[WARN] hybrid retrieval failed, fallback legacy keyword: {e}")
        degraded, stage, route = True, "retrieval", "legacy"

    if contexts:
        if stage == "empty":
            stage = None
        return contexts, degraded, stage, route

    # 无结果或检索异常：回退旧的关键词检索（保证没有向量库/Embedding 时也可用）
    try:
        legacy = retrieve_context(question, top_k=2)
    except Exception as e:
        log(f"[WARN] legacy retrieval failed: {e}")
        legacy = []
    if legacy:
        contexts = [{"title": d["title"], "content": d["content"], "doc_id": d["id"], "section": d["title"]}
                    for d in legacy]
        degraded = True
        stage = stage or "legacy"
        route = "legacy"
        return contexts, degraded, stage, route

    if route != "hybrid" and route != "legacy":
        pass
    if stage == "empty":
        stage = None
    # 如果没有底层错误，只是无命中，则 degraded=False
    return [], degraded and stage is not None, stage, "empty"


async def generate_answer(question: str, contexts: list[dict], *, history: list[dict] | None = None,
                          session_id: str | None = None) -> tuple[str, bool, Optional[str]]:
    """非流式回答：真实 LLM 优先，未配置或失败自动降级 mock 模板；返回 (answer, degraded, stage)。"""
    client = get_llm_client()
    if client.config.enabled:
        try:
            llm_started = time.perf_counter()
            try:
                result = await client.chat(build_messages(question, contexts, history=history or []),
                                           session_id=session_id)
            finally:
                observe_llm(time.perf_counter() - llm_started)
            record_llm_usage(client.config.model, result.usage.prompt_tokens, result.usage.completion_tokens)
            if result.finish_reason is not None and result.finish_reason != "stop":
                # 截断/内容过滤等异常结束不能当作成功回答（也不允许被缓存）
                log(f"[WARN] LLM 输出被截断/异常结束（finish_reason={result.finish_reason}），降级模板回答")
            elif result.text:
                log(f"[LLM] model={client.config.model} usage={result.usage.total_tokens} "
                      f"finish={result.finish_reason}")
                answer = strip_invalid_citations(sanitize_model_output(result.text), contexts)
                if answer:
                    return answer, False, None
            if result.finish_reason is None or result.finish_reason == "stop":
                log("[WARN] LLM 返回空内容，降级模板回答")
        except LLMError as e:
            log(f"[WARN] LLM 调用失败，降级模板回答：status={e.status} msg={e}")
        except Exception as e:
            log(f"[ERROR] LLM 未知异常，降级模板回答：{e}")

    return _mock_answer(contexts), True, "llm"


def _build_cache_key(rt: AiRuntime, question: str, kb_version: str) -> str:
    llm_model = get_llm_client().config.model if get_llm_client().config.enabled else "mock"
    return make_cache_key(
        question, prompt_version=PROMPT_VERSION, kb_version=kb_version,
        embedding_model=rt.embedder.config.model, llm_model=llm_model, scope="public",
    )


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ==================== 非流式接口 ====================
@app.post("/api/rag/chat", response_model=ChatResponse)
async def rag_chat(req: ChatRequest):
    endpoint = "/api/rag/chat"
    started = time.time()
    try:
        q = _validate_question(req.question)
        member_key = req.user_id if req.user_id is not None else "anon"
        session_id = safe_session_id(req.session_id)
        llm_sid = _llm_session_id(member_key, session_id)
        await _check_rate_limit(member_key)

        rt = get_runtime()
        kb_version = await rt.active_kb_version()
        history = await rt.sessions.history(member_key, session_id)

        cache_key = None
        if not history:
            cache_key = _build_cache_key(rt, q, kb_version)
            cached = await rt.cache.get(cache_key)
            if cached:
                AI_CACHE_LOOKUPS.labels(result="hit").inc()
                await rt.sessions.append(member_key, session_id, "user", q)
                await rt.sessions.append(member_key, session_id, "assistant", cached.get("answer", ""))
                record_request(endpoint, "ok", started)
                return ChatResponse(answer=cached.get("answer", ""), sources=cached.get("sources", []),
                                    hit=True, degraded=False, degraded_stage=None,
                                    prompt_version=PROMPT_VERSION, session_id=session_id,
                                    cached=True, kb_version=kb_version)
            AI_CACHE_LOOKUPS.labels(result="miss").inc()

        retrieval_started = time.perf_counter()
        contexts, r_degraded, r_stage, route = await _retrieve_contexts(q, history, llm_sid)
        observe_retrieval(time.perf_counter() - retrieval_started)
        if not contexts:
            await rt.sessions.append(member_key, session_id, "user", q)
            await rt.sessions.append(member_key, session_id, "assistant", REFUSAL_TEXT)
            record_request(endpoint, "ok", started)
            return ChatResponse(answer=REFUSAL_TEXT, sources=[], hit=False,
                                degraded=r_degraded, degraded_stage=r_stage,
                                prompt_version=PROMPT_VERSION, session_id=session_id,
                                cached=False, kb_version=kb_version)

        answer, l_degraded, l_stage = await generate_answer(q, contexts, history=history, session_id=llm_sid)
        degraded = bool(r_degraded or l_degraded)
        stage = l_stage or r_stage
        if degraded:
            AI_DEGRADED.labels(stage=stage or "unknown").inc()

        sources = _sources_from_contexts(contexts)
        await rt.sessions.append(member_key, session_id, "user", q)
        await rt.sessions.append(member_key, session_id, "assistant", answer)
        if cache_key and not degraded and answer:
            await rt.cache.set(cache_key, {"answer": answer, "sources": sources})

        record_request(endpoint, "ok", started)
        return ChatResponse(answer=answer, sources=sources, hit=True,
                            degraded=degraded, degraded_stage=stage,
                            prompt_version=PROMPT_VERSION, session_id=session_id,
                            cached=False, kb_version=kb_version)
    except HTTPException:
        record_request(endpoint, "error", started)
        raise
    except Exception as e:
        log(f"[ERROR] rag chat failed: {e}")
        record_request(endpoint, "error", started)
        raise HTTPException(status_code=500, detail="AI 客服处理失败，请稍后再试")


# ==================== 流式接口（SSE） ====================
@app.post("/api/rag/chat/stream")
async def rag_chat_stream(req: ChatRequest):
    endpoint = "/api/rag/chat/stream"
    started = time.time()

    q = _validate_question(req.question)
    member_key = req.user_id if req.user_id is not None else "anon"
    session_id = safe_session_id(req.session_id)
    llm_sid = _llm_session_id(member_key, session_id)
    await _check_rate_limit(member_key)

    rt = get_runtime()
    kb_version = await rt.active_kb_version()
    history = await rt.sessions.history(member_key, session_id)

    cache_key = None
    cached = None
    if not history:
        cache_key = _build_cache_key(rt, q, kb_version)
        cached = await rt.cache.get(cache_key)

    async def event_generator() -> AsyncIterator[str]:
        completed = False
        try:
            # 缓存命中：无需 LLM/检索，模拟流式输出（成本 0、毫秒级）
            if cached:
                AI_CACHE_LOOKUPS.labels(result="hit").inc()
                answer = cached.get("answer", "")
                for i in range(0, len(answer), 12):
                    yield _sse({"type": "delta", "content": answer[i:i + 12]})
                    await asyncio.sleep(0.01)
                await rt.sessions.append(member_key, session_id, "user", q)
                await rt.sessions.append(member_key, session_id, "assistant", answer)
                yield _sse({
                    "type": "done", "answer": answer, "sources": cached.get("sources", []),
                    "hit": True, "degraded": False, "degraded_stage": None,
                    "prompt_version": PROMPT_VERSION, "session_id": session_id,
                    "cached": True, "kb_version": kb_version,
                })
                completed = True
            else:
                if cache_key:
                    AI_CACHE_LOOKUPS.labels(result="miss").inc()

                retrieval_started = time.perf_counter()
                contexts, r_degraded, r_stage, route = await _retrieve_contexts(q, history, llm_sid)
                observe_retrieval(time.perf_counter() - retrieval_started)
                if not contexts:
                    yield _sse({
                        "type": "done", "answer": REFUSAL_TEXT, "sources": [], "hit": False,
                        "degraded": r_degraded, "degraded_stage": r_stage,
                        "prompt_version": PROMPT_VERSION, "session_id": session_id,
                        "cached": False, "kb_version": kb_version,
                    })
                    await rt.sessions.append(member_key, session_id, "user", q)
                    await rt.sessions.append(member_key, session_id, "assistant", REFUSAL_TEXT)
                    completed = True
                else:
                    answer_parts: list[str] = []
                    llm_parts: list[str] = []
                    llm_degraded = False
                    llm_stage: Optional[str] = None
                    client = get_llm_client()
                    if client.config.enabled:
                        prompt_messages = build_messages(q, contexts, history=history)
                        stream_usage = LLMUsage()
                        stream_started_llm = time.perf_counter()
                        first_chunk_seen = False
                        try:
                            async for chunk in client.stream_chat(
                                    prompt_messages, session_id=llm_sid, usage_out=stream_usage):
                                if not first_chunk_seen:
                                    first_chunk_seen = True
                                    observe_ttft(time.perf_counter() - stream_started_llm)
                                clean = sanitize_stream_delta(chunk)
                                if not clean:
                                    continue
                                llm_parts.append(clean)
                                answer_parts.append(clean)
                                yield _sse({"type": "delta", "content": clean})
                            if not answer_parts:
                                raise LLMError("LLM 返回空流", retryable=False)
                        except LLMError as e:
                            llm_degraded, llm_stage = True, "llm"
                            log(f"[WARN] 流式 LLM 失败/中断：{e}")
                            if not answer_parts:
                                fallback = _mock_answer(contexts)
                                for i in range(0, len(fallback), 12):
                                    part = fallback[i:i + 12]
                                    answer_parts.append(part)
                                    yield _sse({"type": "delta", "content": part})
                                    await asyncio.sleep(0.02)
                        finally:
                            observe_llm(time.perf_counter() - stream_started_llm)
                        # 流式 Token 计量：网关返回 usage 则用真实值；否则按字符近似估算并打 estimated 标记
                        if stream_usage.total_tokens > 0:
                            record_llm_usage(client.config.model,
                                             stream_usage.prompt_tokens, stream_usage.completion_tokens)
                            log(f"[LLM] stream model={client.config.model} "
                                  f"usage={stream_usage.total_tokens}（来自网关 usage）")
                        elif llm_parts:
                            prompt_tokens = estimate_tokens(
                                "".join(str(m.get("content", "")) for m in prompt_messages))
                            completion_tokens = estimate_tokens("".join(llm_parts))
                            record_llm_usage(client.config.model, prompt_tokens, completion_tokens, estimated=True)
                            log(f"[LLM] stream model={client.config.model} "
                                  f"usage≈estimated prompt={prompt_tokens} completion={completion_tokens}")
                    else:
                        llm_degraded, llm_stage = True, "llm"
                        fallback = _mock_answer(contexts)
                        for i in range(0, len(fallback), 12):
                            part = fallback[i:i + 12]
                            answer_parts.append(part)
                            yield _sse({"type": "delta", "content": part})
                            await asyncio.sleep(0.02)

                    degraded = bool(r_degraded or llm_degraded)
                    stage = llm_stage or r_stage
                    if degraded:
                        AI_DEGRADED.labels(stage=stage or "unknown").inc()

                    # 与流式 delta 保持一致：不再额外 strip 首尾空白（delta 已逐块清理）
                    final_answer = strip_invalid_citations(
                        sanitize_model_output("".join(answer_parts), strip=False), contexts)
                    sources = _sources_from_contexts(contexts)
                    await rt.sessions.append(member_key, session_id, "user", q)
                    await rt.sessions.append(member_key, session_id, "assistant", final_answer)
                    if cache_key and not degraded and final_answer:
                        await rt.cache.set(cache_key, {"answer": final_answer, "sources": sources})

                    yield _sse({
                        "type": "done", "answer": final_answer, "sources": sources, "hit": True,
                        "degraded": degraded, "degraded_stage": stage,
                        "prompt_version": PROMPT_VERSION, "session_id": session_id,
                        "cached": False, "kb_version": kb_version,
                    })
                    completed = True
        except asyncio.CancelledError:
            record_request(endpoint, "cancelled", started)
            raise
        except Exception as e:
            log(f"[ERROR] rag stream failed: {e}")
            yield _sse({"type": "error", "message": "智能客服暂时不可用，请稍后再试"})
        # 所有非取消分支（缓存命中/拒答/正常完成/异常 error）统一发送结束标记
        yield "data: [DONE]\n\n"
        record_request(endpoint, "ok" if completed else "error", started)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
