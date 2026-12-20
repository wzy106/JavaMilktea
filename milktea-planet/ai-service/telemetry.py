"""
轻量可观测指标（P7）：Prometheus 指标（/metrics 暴露）。
- HTTP 请求量/延迟、降级、缓存命中、护栏拦截、LLM Token/成本（含流式近似估算标记）
"""

from __future__ import annotations

import time

from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

AI_REQUESTS = Counter("ai_requests_total", "AI service requests", ["endpoint", "status"])
AI_REQUEST_LATENCY = Histogram(
    "ai_request_duration_seconds", "AI request latency", ["endpoint"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 30.0),
)
AI_DEGRADED = Counter("ai_degraded_total", "Degraded responses", ["stage"])
AI_GUARDRAIL = Counter("ai_guardrail_blocked_total", "Guardrail blocked requests", ["reason"])
AI_CACHE_LOOKUPS = Counter("ai_cache_lookups_total", "Answer cache lookups", ["result"])
AI_TOKENS = Counter("ai_tokens_total", "LLM tokens", ["model", "type"])
AI_LLM_COST_CENTS = Counter("ai_llm_cost_cents_total", "Estimated LLM cost (cents)", ["model"])
# 流式未返回 usage 时用字符数近似估算，单独打标便于回溯（避免与真实 usage 混淆）
AI_LLM_USAGE_ESTIMATED = Counter(
    "ai_llm_usage_estimated_total", "LLM tokens estimated from text (stream without usage)", ["model", "type"])
# P2 阶段耗时 / 流式首字（用于 Grafana 细化与 SLO）
AI_TTFT_SECONDS = Histogram(
    "ai_ttft_seconds", "Time to first streamed token (seconds)",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0),
)
AI_RETRIEVAL_DURATION = Histogram(
    "ai_retrieval_duration_seconds", "Retrieval pipeline latency (seconds)",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0),
)
AI_LLM_DURATION = Histogram(
    "ai_llm_duration_seconds", "LLM call latency (seconds)",
    buckets=(0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 30.0, 60.0),
)

# 估算单价（分/1K token）。按模型元数据/账单校准：deepseek-v4.1-flash = $0.15 输入 / $0.6 输出 每 1M
MODEL_PRICE_CENTS_PER_1K = {
    "deepseek-v4.1-flash": {"prompt": 0.015, "completion": 0.06},
}


def estimate_tokens(text: str) -> int:
    """粗略 Token 估算：CJK/全角字符 ≈ 1 token/字，其余 ASCII 字符 ≈ 1 token/4 字符。
    仅用于流式无 usage 时的成本趋势观测，不等同于模型分词器精确计数。"""
    if not text:
        return 0
    cjk = sum(1 for ch in text if ord(ch) > 0x2E80)
    other = len(text) - cjk
    return max(1, int(round(cjk * 1.0 + other / 4.0)))


def record_request(endpoint: str, status: str, started_at: float) -> None:
    AI_REQUESTS.labels(endpoint=endpoint, status=status).inc()
    AI_REQUEST_LATENCY.labels(endpoint=endpoint).observe(max(0.0, time.time() - started_at))


def record_llm_usage(model: str, prompt_tokens: int, completion_tokens: int, *,
                     estimated: bool = False) -> None:
    if prompt_tokens:
        AI_TOKENS.labels(model=model, type="prompt").inc(prompt_tokens)
    if completion_tokens:
        AI_TOKENS.labels(model=model, type="completion").inc(completion_tokens)
    if estimated:
        if prompt_tokens:
            AI_LLM_USAGE_ESTIMATED.labels(model=model, type="prompt").inc(prompt_tokens)
        if completion_tokens:
            AI_LLM_USAGE_ESTIMATED.labels(model=model, type="completion").inc(completion_tokens)
    price = MODEL_PRICE_CENTS_PER_1K.get(model)
    if price:
        AI_LLM_COST_CENTS.labels(model=model).inc(
            prompt_tokens / 1000 * price["prompt"] + completion_tokens / 1000 * price["completion"])


def observe_retrieval(seconds: float) -> None:
    AI_RETRIEVAL_DURATION.observe(max(0.0, seconds))


def observe_llm(seconds: float) -> None:
    AI_LLM_DURATION.observe(max(0.0, seconds))


def observe_ttft(seconds: float) -> None:
    AI_TTFT_SECONDS.observe(max(0.0, seconds))


def metrics_response():
    """给 FastAPI 的 /metrics 端点使用"""
    return generate_latest(), CONTENT_TYPE_LATEST
