import axios from 'axios'
import { getToken, clearToken } from '@/utils/token'

const STATUS_MESSAGE = {
  400: '请求参数有误',
  401: '未登录或登录已过期',
  403: '没有权限执行该操作',
  404: '资源不存在',
  409: '操作冲突，请刷新后重试',
  429: '操作太频繁，请稍后再试',
  500: '服务器开小差了，请稍后再试',
  503: '服务暂时不可用，请稍后再试',
}

// 后端 AI 非流式链路：RestTemplate 35s / LLM 最长 30s+，前端需给足等待时间
const AI_CHAT_TIMEOUT = 60000

const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
})

http.interceptors.request.use(
  (config) => {
    const token = getToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    // 仅对 AI 对话放宽超时，其余接口保持 15s 默认值
    if (/\/ai\/chat(\?|$)/.test(config.url || '')) {
      config.timeout = AI_CHAT_TIMEOUT
    }
    return config
  },
  (error) => Promise.reject(error)
)

http.interceptors.response.use(
  (response) => {
    const res = response.data
    if (res && typeof res === 'object' && typeof res.code === 'number') {
      if (res.code === 200) {
        return res.data
      }
      const msg = res.message || '请求失败'
      ElMessage.error(msg)
      return Promise.reject(Object.assign(new Error(msg), { code: res.code, handled: true }))
    }
    return res
  },
  (error) => {
    if (error.code === 'ERR_CANCELED' || error.name === 'CanceledError') {
      return Promise.reject(error)
    }

    const status = error.response?.status
    const body = error.response?.data
    let message = body?.message || STATUS_MESSAGE[status]
    if (!message && error.code === 'ECONNABORTED') message = '请求超时，请检查网络后重试'
    if (!message && !error.response) message = '无法连接服务器，请确认后端已启动'
    if (!message) message = '请求失败，请稍后重试'

    if (status === 401) {
      clearToken()
      const current = window.location.pathname + window.location.search
      if (!current.startsWith('/login')) {
        window.location.href = `/login?redirect=${encodeURIComponent(current)}`
      }
      ElMessage.warning(message)
    } else if (status === 403) {
      ElMessage.error(message)
    } else if (status === 429) {
      ElMessage.warning(message)
    } else {
      ElMessage.error(message)
    }

    error.handled = true
    error.userMessage = message
    return Promise.reject(error)
  }
)

export default http
