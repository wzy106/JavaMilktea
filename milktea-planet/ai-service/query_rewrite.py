"""
查询改写：多轮对话时把省略指代的追问改写为独立完整问题，用于检索。
无历史、LLM 未配置或改写失败时安全回退原问题。
"""

from __future__ import annotations

from llm_client import LLMClient, LLMError, get_llm_client
from trace import log

REWRITE_SYSTEM = (
    "你是检索查询改写器。根据对话历史，把用户最新的追问改写成"
    "一个不依赖上下文、语义完整、适合知识库检索的独立问题。"
    "规则：只输出改写后的问题本身，不要回答、不要解释、不要加引号；"
    "如果最新问题是独立完整的，原样输出；保留实体词（如优惠券、积分、会员日、订单号）。"
)


async def rewrite_query(question: str, history: list[dict], *,
                        client: LLMClient | None = None,
                        session_id: str | None = None) -> str:
    """history: 之前轮次 [{"role":"user|assistant","content":"..."}]，不含本轮问题。"""
    question = (question or "").strip()
    if not history or not question:
        return question

    client = client or get_llm_client()
    if not client.config.enabled:
        # 无 LLM 兜底：拼上最近两轮用户问题（粗糙但保留上下文关键词）
        recent_user = [m.get("content", "") for m in history if m.get("role") == "user"][-2:]
        return " ".join(recent_user + [question]).strip() if recent_user else question

    history_text = "\n".join(
        f"{'用户' if m.get('role') == 'user' else '客服'}：{str(m.get('content', ''))[:200]}"
        for m in history[-6:]
        if m.get("role") in ("user", "assistant")
    )
    messages = [
        {"role": "system", "content": REWRITE_SYSTEM},
        {"role": "user", "content": f"【对话历史】\n{history_text}\n\n【最新追问】\n{question}"},
    ]
    try:
        result = await client.chat(messages, session_id=session_id)
        rewritten = result.text.strip().strip('"').strip("'")
        if rewritten and 2 <= len(rewritten) <= 200:
            return rewritten
    except LLMError as e:
        log(f"[WARN] query rewrite failed, fallback to original: {e}")
    except Exception as e:
        log(f"[WARN] query rewrite unexpected error: {e}")
    return question
