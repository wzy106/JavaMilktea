"""
奶茶星球 AI 服务（FastAPI）
- POST /api/ai/recommend         AI 饮品推荐（规则/关键词 mock，可替换为 LLM）
- POST /api/rag/chat             RAG 智能客服（非流式）
- POST /api/rag/chat/stream      RAG 智能客服（SSE 流式源）
- GET  /health                   健康检查

未配置 LLM_BASE_URL / LLM_API_KEY 时使用确定性模板回答，零外部依赖可运行。
"""

import asyncio
import json
import os
import re
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from knowledge_base import retrieve_context

app = FastAPI(title="MilkTea Planet AI Service", version="0.6.0")

# ==================== 模拟菜单（推荐用） ====================
MENU = [
    {"name": "波霸奶茶", "category": "奶茶", "price_cents": 1550, "tags": ["经典", "有嚼劲", "甜"]},
    {"name": "满杯柠檬茶", "category": "果茶", "price_cents": 1200, "tags": ["清爽", "酸甜", "解腻"]},
    {"name": "生椰拿铁", "category": "咖啡", "price_cents": 1800, "tags": ["提神", "香浓", "低糖"]},
    {"name": "芋泥波波奶绿", "category": "奶茶", "price_cents": 1700, "tags": ["饱腹", "甜", "经典"]},
]


# ==================== 推荐接口模型 ====================
class RecommendRequest(BaseModel):
    mood: str = Field(default="开心", description="当前心情：开心/疲惫/焦虑/想吃点甜的...")
    preference: str = Field(default="奶茶", description="偏好的品类：奶茶/果茶/咖啡")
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
        RecommendItem(
            name=d["name"],
            reason=f"{reason}（{','.join(d['tags'][:2])}）",
            price_cents=d["price_cents"],
        )
        for d in candidates[:3]
    ]


@app.get("/health")
def health():
    return {"status": "ok", "service": "milktea-ai", "version": "0.6.0"}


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
        print(f"[ERROR] recommend failed: {e}")
        raise HTTPException(status_code=500, detail="AI 推荐服务内部错误")


# ==================== RAG 智能客服模型 ====================
class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="用户问题")
    user_id: Optional[int] = Field(default=None, description="会员 ID（由 Java 网关传入）")
    session_id: Optional[str] = Field(default=None, description="会话 ID，多轮对话扩展用")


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


SYSTEM_ROLE = (
    "你是「奶茶星球」的官方智能客服助手。你的回答必须严格依据【参考资料】，"
    "不得编造资料中没有的信息。如果参考资料无法回答用户问题，请明确说明"
    "“抱歉，我在门店知识库中没有找到相关内容”，并建议用户联系人工客服。"
    "回答要简洁、友好、用中文，金额单位用元。"
)


def build_prompt(question: str, contexts: list[dict]) -> str:
    context_text = "\n\n".join(
        f"[资料{i + 1}] 标题：{doc['title']}\n内容：{doc['content']}"
        for i, doc in enumerate(contexts)
    )
    return f"""【参考资料】
{context_text}

【用户问题】
{question}

【回答要求】
1. 只依据上面的参考资料回答，不要使用资料之外的知识。
2. 如果资料不足以回答，直接说明没有找到相关内容，不要猜测。
3. 回答中可标注来源标题，例如（来源：会员积分规则）。"""


async def generate_answer(question: str, contexts: list[dict]) -> str:
    """配置了 LLM_BASE_URL + LLM_API_KEY 时调用 OpenAI 兼容接口；否则使用确定性模板 mock。"""
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "deepseek-chat")

    if base_url and api_key:
        prompt = build_prompt(question, contexts)
        async with httpx.AsyncClient(timeout=25) as client:
            resp = await client.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": 0.2,
                    "messages": [
                        {"role": "system", "content": SYSTEM_ROLE},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()

    # mock 模式：从每篇资料中取最相关的前两句作答，并附来源
    parts = []
    for doc in contexts:
        sentences = [s for s in re.split(r"(?<=[。；])", doc["content"]) if s.strip()]
        parts.append(f"{doc['title']}：{''.join(sentences[:2])}")
    answer = "\n".join(f"- {p}" for p in parts)
    return f"根据门店知识库，为您解答如下：\n{answer}\n（如需进一步帮助，请联系人工客服）"


@app.post("/api/rag/chat", response_model=ChatResponse)
async def rag_chat(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="问题不能为空")

    try:
        contexts = retrieve_context(question, top_k=2)
    except Exception as e:
        print(f"[ERROR] retrieve failed: {e}")
        raise HTTPException(status_code=500, detail="知识库检索失败")

    if not contexts:
        return ChatResponse(
            answer="抱歉，我在门店知识库中没有找到相关资料。您可以换个说法再问，或联系人工客服（400-000-1234）。",
            sources=[],
            hit=False,
        )

    try:
        answer = await generate_answer(question, contexts)
    except Exception as e:
        print(f"[ERROR] llm generate failed: {e}")
        fallback_parts = [f"{d['title']}：{d['content'][:80]}..." for d in contexts]
        return ChatResponse(
            answer="智能生成服务暂时繁忙，以下是您可能需要的门店规则：\n" + "\n".join(fallback_parts),
            sources=[Source(title=d["title"], snippet=d["content"][:80] + "...") for d in contexts],
            hit=True,
            degraded=True,
        )

    sources = [
        Source(title=d["title"], snippet=d["content"][:80] + ("..." if len(d["content"]) > 80 else ""))
        for d in contexts
    ]
    return ChatResponse(answer=answer, sources=sources, hit=True)


# ==================== RAG 流式接口（SSE 源） ====================
def _sse(payload: dict) -> str:
    """把 dict 编码成一条 SSE 事件：data: {json}\n\n（两个换行表示事件结束）"""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.post("/api/rag/chat/stream")
async def rag_chat_stream(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="问题不能为空")

    contexts = retrieve_context(question, top_k=2)

    async def event_generator():
        if not contexts:
            yield _sse({
                "type": "done",
                "answer": "抱歉，我在门店知识库中没有找到相关资料。您可以联系人工客服：400-000-1234。",
                "sources": [],
                "hit": False,
                "degraded": False,
            })
            yield "data: [DONE]\n\n"
            return

        try:
            full_answer = await generate_answer(question, contexts)
            # 教学版：把完整答案切块 + 短暂 sleep 模拟流式输出。
            # 真实项目：调用 LLM 时传 stream=True，解析 delta.content 后逐块 yield _sse({"type":"delta","content":...})
            step = 6
            for i in range(0, len(full_answer), step):
                chunk = full_answer[i:i + step]
                yield _sse({"type": "delta", "content": chunk})
                await asyncio.sleep(0.03)

            sources = [{"title": d["title"], "snippet": d["content"][:80]} for d in contexts]
            yield _sse({
                "type": "done",
                "answer": full_answer,
                "sources": sources,
                "hit": True,
                "degraded": False,
            })
        except Exception as e:
            print(f"[ERROR] rag stream failed: {e}")
            yield _sse({"type": "error", "message": "智能客服暂时不可用，请稍后再试"})
        finally:
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
