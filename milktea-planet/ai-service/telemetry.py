"""
轻量可观测指标（P7）：Prometheus 指标（/metrics 暴露）。
- HTTP 请求量/延迟、降级、缓存命中、护栏拦截、LLM Token/成本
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

# 估算单价（分/1K token）。按模型元数据/账单校准：deepseek-v4.1-flash = $0.15 输入 / $0.6 输出 每 1M
MODEL_PRICE_CENTS_PER_1K = {
    "deepseek-v4.1-flash": {"prompt": 0.015, "completion": 0.06},
}


def record_request(endpoint: str, status: str, started_at: float) -> None:
    AI_REQUESTS.labels(endpoint=endpoint, status=status).inc()
    AI_REQUEST_LATENCY.labels(endpoint=endpoint).observe(max(0.0, time.time() - started_at))


def record_llm_usage(model: str, prompt_tokens: int, completion_tokens: int) -> None:
    if prompt_tokens:
        AI_TOKENS.labels(model=model, type="prompt").inc(prompt_tokens)
    if completion_tokens:
        AI_TOKENS.labels(model=model, type="completion").inc(completion_tokens)
    price = MODEL_PRICE_CENTS_PER_1K.get(model)
    if price:
        AI_LLM_COST_CENTS.labels(model=model).inc(
            prompt_tokens / 1000 * price["prompt"] + completion_tokens / 1000 * price["completion"])


def metrics_response():
    """给 FastAPI 的 /metrics 端点使用"""
    return generate_latest(), CONTENT_TYPE_LATEST
