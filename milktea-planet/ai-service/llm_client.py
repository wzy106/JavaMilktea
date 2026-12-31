"""
真实大模型客户端（OpenAI 兼容协议 /chat/completions）

特性：
- 全局复用 httpx.AsyncClient 连接池；分层超时（连接 3s / 整体可配）
- 非流式 chat() 返回文本 + usage；流式 stream_chat() 逐块 yield 文本增量
- 只对 429/5xx/网络超时重试（指数退避 + 抖动）；400/401/404 不重试
- 流式一旦开始输出就不再重试（避免重复输出）
- 未配置 LLM_BASE_URL / LLM_API_KEY 时 enabled=False，由上层走 mock 降级
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from trace import get_trace_id

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """LLM 调用失败；status 为 HTTP 状态码（网络异常时为 None）。"""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass
class LLMConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = "deepseek-chat"
    temperature: float = 0.2
    max_tokens: int = 800
    timeout_seconds: float = 30.0
    max_retries: int = 2
    user_agent: str = "milktea-planet-ai/0.7.0"
    # 例如 OpenCode Go 要求：x-opencode-session（每个对话稳定的会话 ID）；其他网关留空则不发送
    session_header: str = ""
    # 部分网关不接受 stream_options；OpenCode Go 可设为 false
    stream_include_usage: bool = True

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            base_url=os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
            api_key=os.getenv("LLM_API_KEY", "").strip(),
            model=os.getenv("LLM_MODEL", "deepseek-chat").strip(),
            temperature=float(os.getenv("LLM_TEMPERATURE", "0.2")),
            max_tokens=int(os.getenv("LLM_MAX_TOKENS", "800")),
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
            max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
            user_agent=os.getenv("LLM_USER_AGENT", "milktea-planet-ai/0.7.0").strip() or "milktea-planet-ai/0.7.0",
            session_header=os.getenv("LLM_SESSION_HEADER", "").strip(),
            stream_include_usage=os.getenv("LLM_STREAM_INCLUDE_USAGE", "true").strip().lower() in ("1", "true", "yes", "on"),
        )

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


@dataclass
class LLMUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass
class LLMResult:
    text: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    finish_reason: str | None = None


class LLMClient:
    def __init__(self, config: LLMConfig | None = None,
                 http_client: httpx.AsyncClient | None = None):
        self.config = config or LLMConfig.from_env()
        self._owns_client = http_client is None
        self._default_session_id = f"milktea-{uuid.uuid4().hex}"
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(self.config.timeout_seconds, connect=3.0, pool=5.0),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    # ---------------- 内部工具 ----------------
    def _headers(self, session_id: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "User-Agent": self.config.user_agent,
        }
        if self.config.session_header:
            # 每个对话保持稳定；调用方传入（如 会员ID + 会话ID），未传时用客户端级默认值
            headers[self.config.session_header] = session_id or self._default_session_id
        trace_id = get_trace_id()
        if trace_id and trace_id != "-":
            headers["X-Trace-Id"] = trace_id
        return headers

    def _request_body(self, messages: list[dict], *, stream: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "stream": stream,
        }
        if stream and self.config.stream_include_usage:
            # 部分平台支持在最后一个 chunk 返回 usage；不支持会被忽略
            body["stream_options"] = {"include_usage": True}
        return body

    def _redact_secret(self, text: str) -> str:
        """异常信息中不泄露 API Key。"""
        text = str(text)
        key = self.config.api_key
        if key:
            text = text.replace(key, "***")
        return text

    @staticmethod
    def _chunk_error_message(err: Any) -> str:
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code") or err.get("type")
            if msg:
                return str(msg)
            try:
                return json.dumps(err, ensure_ascii=False)
            except Exception:
                return str(err)
        return str(err)

    async def _error_from_response(self, resp: httpx.Response) -> LLMError:
        try:
            await resp.aread()
        except Exception:
            pass
        text = ""
        try:
            text = resp.text
        except Exception:
            pass
        detail = text[:300]
        try:
            data = json.loads(text)
            err = data.get("error") if isinstance(data, dict) else None
            if isinstance(err, dict) and err.get("message"):
                detail = str(err["message"])[:300]
        except Exception:
            pass
        detail = self._redact_secret(detail)
        status = resp.status_code
        return LLMError(
            f"LLM 返回 HTTP {status}: {detail}",
            status=status,
            retryable=status in RETRYABLE_STATUS,
        )

    @staticmethod
    def _backoff(attempt: int) -> float:
        # 0.5s, 1s, 2s... + 0~0.3s 抖动，避免惊群
        return min(4.0, 0.5 * (2 ** attempt)) + random.uniform(0, 0.3)

    # ---------------- 非流式 ----------------
    async def chat(self, messages: list[dict], *, session_id: str | None = None) -> LLMResult:
        if not self.config.enabled:
            raise LLMError("LLM 未配置（LLM_BASE_URL / LLM_API_KEY 为空）", retryable=False)

        url = f"{self.config.base_url}/chat/completions"
        last_error: LLMError | None = None

        for attempt in range(self.config.max_retries + 1):
            try:
                resp = await self._client.post(
                    url,
                    headers=self._headers(session_id),
                    json=self._request_body(messages, stream=False),
                )
                if resp.status_code != 200:
                    err = await self._error_from_response(resp)
                    last_error = err
                    if err.retryable and attempt < self.config.max_retries:
                        await asyncio.sleep(self._backoff(attempt))
                        continue
                    raise err

                try:
                    data = resp.json()
                    choice = data["choices"][0]
                    text = (choice.get("message") or {}).get("content") or ""
                    usage = data.get("usage") or {}
                    return LLMResult(
                        text=text.strip(),
                        usage=LLMUsage(
                            prompt_tokens=int(usage.get("prompt_tokens", 0)),
                            completion_tokens=int(usage.get("completion_tokens", 0)),
                        ),
                        finish_reason=choice.get("finish_reason"),
                    )
                except Exception as e:
                    raise LLMError(f"LLM 响应解析失败: {e}", status=200, retryable=False) from e
            except LLMError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_error = LLMError(f"LLM 网络/超时错误: {e}", retryable=True)
                if attempt < self.config.max_retries:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                raise last_error from e

        raise last_error or LLMError("LLM 调用失败")

    # ---------------- 流式 ----------------
    async def stream_chat(self, messages: list[dict], *, session_id: str | None = None,
                          usage_out: LLMUsage | None = None) -> AsyncIterator[str]:
        """逐块 yield 文本增量。异常：LLMError；取消：asyncio.CancelledError 向上传播。

        usage_out：可选输出参数；若网关在流末尾返回 usage chunk（stream_options.include_usage），
        会把 prompt/completion tokens 写入该对象（OpenCode Go 不支持流式 usage 时保持为 0）。
        """
        if not self.config.enabled:
            raise LLMError("LLM 未配置", retryable=False)

        url = f"{self.config.base_url}/chat/completions"
        headers = self._headers(session_id)
        body = self._request_body(messages, stream=True)

        for attempt in range(self.config.max_retries + 1):
            yielded = False
            saw_done = False
            finish_reason: str | None = None
            try:
                async with self._client.stream("POST", url, headers=headers, json=body) as resp:
                    if resp.status_code != 200:
                        err = await self._error_from_response(resp)
                        if err.retryable and attempt < self.config.max_retries:
                            await asyncio.sleep(self._backoff(attempt))
                            continue
                        raise err

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            saw_done = True
                            break
                        try:
                            chunk = json.loads(payload)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(chunk, dict):
                            continue
                        err_obj = chunk.get("error")
                        if err_obj:
                            msg = self._redact_secret(self._chunk_error_message(err_obj))[:300]
                            raise LLMError(f"LLM 流式响应返回错误: {msg}", retryable=False)
                        usage = chunk.get("usage")
                        if isinstance(usage, dict) and usage_out is not None:
                            usage_out.prompt_tokens = int(
                                usage.get("prompt_tokens") or usage_out.prompt_tokens or 0)
                            usage_out.completion_tokens = int(
                                usage.get("completion_tokens") or usage_out.completion_tokens or 0)
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0] or {}
                        fr = choice.get("finish_reason")
                        if fr:
                            finish_reason = str(fr)
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yielded = True
                            yield content

                    # 流结束（收到 [DONE] 或对端 EOF）：统一校验
                    if finish_reason is not None and finish_reason != "stop":
                        raise LLMError(
                            f"LLM 流式输出被截断/异常结束（finish_reason={finish_reason}）",
                            retryable=False,
                        )
                    if not saw_done:
                        raise LLMError("LLM 流式响应异常结束：缺少 [DONE] 标记", retryable=False)
                    return
            except LLMError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as e:
                # 已经输出过 token 不能再重试，否则同一段回答会重复
                if yielded:
                    raise LLMError(f"LLM 流式中断（已输出部分内容，不再重试）: {e}", retryable=False) from e
                if attempt < self.config.max_retries:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                raise LLMError(f"LLM 流式网络/超时错误: {e}", retryable=True) from e

        raise LLMError("LLM 流式调用失败")


# 应用级单例（FastAPI lifespan 中创建与关闭）
_llm_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client


async def close_llm_client() -> None:
    global _llm_client
    if _llm_client is not None:
        await _llm_client.aclose()
        _llm_client = None
