"""
轻量 TraceId（P1）：与 Java 网关 TraceIdFilter 配合，通过 X-Trace-Id 跨服务关联日志。
- 上游（Java/客户端）传入合法 X-Trace-Id 则沿用，否则生成 32 位 hex；
- 请求处理期间存入 contextvar（异步/线程任务自动继承），日志统一带 [trace=<id>] 前缀；
- 下游 LLM/Embedding 请求可把同一 id 继续传给模型网关。
"""

from __future__ import annotations

import contextvars
import re
import uuid

HEADER = "X-Trace-Id"
_VALID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="-")


def normalize_trace_id(value: str | None) -> str:
    if isinstance(value, str):
        candidate = value.strip()
        if _VALID.fullmatch(candidate):
            return candidate
    return uuid.uuid4().hex


def set_trace_id(value: str | None) -> str:
    trace_id = normalize_trace_id(value)
    _trace_id.set(trace_id)
    return trace_id


def get_trace_id() -> str:
    return _trace_id.get()


def clear_trace_id() -> None:
    _trace_id.set("-")


def log(message: str) -> None:
    """统一日志输出：带上当前请求 traceId。"""
    print(f"[trace={get_trace_id()}] {message}")
