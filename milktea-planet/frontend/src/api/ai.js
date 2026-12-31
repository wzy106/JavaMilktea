import http from './http'
import { getToken, clearToken } from '@/utils/token'

export const recommend = (data) => http.post('/ai/recommend', data)
export const askAi = (data) => http.post('/ai/chat', data, { timeout: 60000 })
export const submitFeedback = (data) => http.post('/ai/feedback', data)

function makeStreamError(message, status) {
  const err = new Error(message)
  if (status) err.status = status
  return err
}

/**
 * 流式调用 AI 客服：SSE over fetch（可自定义 Authorization Header + AbortController）
 * @param {Object} options
 * @param {string} options.question
 * @param {string} [options.sessionId]
 * @param {AbortSignal} [options.signal]
 * @param {(chunk: string) => void} [options.onDelta]
 * @param {(payload: object|null, aborted: boolean) => void} [options.onDone]
 * @param {(error: Error) => void} [options.onError]
 */
export async function askAiStream({ question, sessionId, signal, onDelta, onDone, onError }) {
  const base = import.meta.env.VITE_API_BASE_URL || '/api'
  const token = getToken()

  try {
    // 参数名与 Java 网关 / Python 服务保持一致：sessionId（Java 同时兼容旧名 session_id）
    const query = `question=${encodeURIComponent(question)}${sessionId ? `&sessionId=${encodeURIComponent(sessionId)}` : ''}`
    const resp = await fetch(`${base}/ai/chat/stream?${query}`, {
        method: 'GET',
        headers: {
          Accept: 'text/event-stream',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        signal,
      }
    )

    if (!resp.ok) {
      let message = `请求失败（HTTP ${resp.status}）`
      try {
        const body = await resp.json()
        message = body.message || message
      } catch {
        /* 响应不是 JSON */
      }
      if (resp.status === 401) {
        clearToken()
        const current = window.location.pathname + window.location.search
        if (!current.startsWith('/login')) {
          window.location.href = `/login?redirect=${encodeURIComponent(current)}`
        }
      }
      throw makeStreamError(message, resp.status)
    }
    if (!resp.body) throw new Error('当前浏览器不支持流式读取')

    const reader = resp.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''
    let finished = false

    const handleEvent = (rawPayload) => {
      if (finished || rawPayload === '[DONE]') return
      let payload
      try {
        payload = JSON.parse(rawPayload)
      } catch {
        payload = { type: 'delta', content: rawPayload }
      }
      if (payload.type === 'delta') {
        onDelta?.(payload.content || '')
      } else if (payload.type === 'done') {
        finished = true
        onDone?.(payload, false)
      } else if (payload.type === 'error') {
        finished = true
        // 流内错误（非 4xx）：交给上层决定是否回退非流式
        onError?.(makeStreamError(payload.message || 'AI 服务异常', 502))
      }
    }

    // 解析一个 SSE 事件块；复用同一逻辑处理正常分块与 EOF 尾部残余
    const processBlock = (block) => {
      if (!block || !block.trim()) return
      const dataLines = block
        .split(/\r?\n/)
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).replace(/^ /, ''))
      if (dataLines.length) handleEvent(dataLines.join('\n'))
    }

    while (!finished) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() || ''
      for (const block of blocks) {
        processBlock(block)
        if (finished) break
      }
    }

    if (!finished) {
      // 流结束：flush 解码器尾部字节，并解析末尾可能没有空行分隔的最后一个事件
      buffer += decoder.decode()
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = ''
      for (const block of blocks) {
        processBlock(block)
        if (finished) break
      }
    }

    if (finished) {
      await reader.cancel().catch(() => {})
    } else {
      // 未收到 done（含仅有 [DONE] 标记）视为流异常结束，交给上层回退非流式
      onError?.(makeStreamError('流式响应未正常结束', 502))
    }
  } catch (e) {
    if (e.name === 'AbortError') {
      onDone?.(null, true)
    } else {
      onError?.(e)
    }
  }
}
