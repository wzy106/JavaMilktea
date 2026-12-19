<script setup>
import { nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { askAiStream } from '@/api/ai'
import { renderMarkdown } from '@/utils/markdown'

const question = ref('')
const sending = ref(false)
const chatBoxRef = ref(null)
const messages = ref([
  {
    id: 1,
    role: 'assistant',
    content: '你好～我是奶茶星球智能客服，可以问我会员积分、优惠券、配送范围、退款规则等问题哦。',
    sources: [],
    degraded: false,
    streaming: false,
  },
])

let controller = null
let nextId = 2

// P5：每个标签页一个会话 ID（刷新保留，关闭标签页/新标签页为新的会话）
function getSessionId() {
  const key = 'milktea_ai_session_id'
  let sid = sessionStorage.getItem(key)
  if (!sid) {
    sid = (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`)
      .replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 32)
    sessionStorage.setItem(key, sid)
  }
  return sid
}
const sessionId = getSessionId()

function scrollToBottom() {
  nextTick(() => {
    if (chatBoxRef.value) chatBoxRef.value.scrollTop = chatBoxRef.value.scrollHeight
  })
}

async function send() {
  const q = question.value.trim()
  if (!q || sending.value) return
  if (q.length > 500) {
    ElMessage.warning('问题最多 500 字')
    return
  }

  messages.value.push({ id: nextId++, role: 'user', content: q, sources: [], degraded: false, streaming: false })

  const aiMsg = reactive({
    id: nextId++,
    role: 'assistant',
    content: '',
    sources: [],
    degraded: false,
    hit: true,
    streaming: true,
  })
  messages.value.push(aiMsg)

  question.value = ''
  sending.value = true
  scrollToBottom()

  controller = new AbortController()
  await askAiStream({
    question: q,
    sessionId,
    signal: controller.signal,
    onDelta: (chunk) => {
      aiMsg.content += chunk
      scrollToBottom()
    },
    onDone: (payload, aborted) => {
      if (payload) {
        if (payload.answer) aiMsg.content = payload.answer
        aiMsg.sources = payload.sources || []
        aiMsg.hit = payload.hit !== false
        aiMsg.degraded = !!payload.degraded
      }
      if (aborted) aiMsg.content += '\n\n（已停止生成）'
      aiMsg.streaming = false
      sending.value = false
      scrollToBottom()
    },
    onError: (e) => {
      if (!aiMsg.content) {
        aiMsg.content = '抱歉，智能客服暂时开小差了，请稍后再试，或联系人工客服 400-000-1234。'
      }
      aiMsg.streaming = false
      sending.value = false
      ElMessage.error(e.message || 'AI 服务异常')
    },
  })
  controller = null
}

function stopGenerate() {
  controller?.abort()
}
</script>

<template>
  <div class="chat-page">
    <div ref="chatBoxRef" class="chat-box">
      <div v-for="m in messages" :key="m.id" class="message" :class="m.role">
        <div class="avatar">{{ m.role === 'assistant' ? '🤖' : '🧋' }}</div>
        <div class="bubble">
          <div v-if="m.role === 'assistant'" class="markdown-body" v-html="renderMarkdown(m.content)"></div>
          <div v-else class="plain-text">{{ m.content }}</div>

          <el-alert
            v-if="m.degraded"
            type="warning"
            :closable="false"
            show-icon
            title="当前为降级回答：AI 生成服务暂时不可用，已基于检索资料返回"
            class="degraded-tip"
          />

          <div v-if="m.sources && m.sources.length" class="sources">
            <span class="source-label">参考来源：</span>
            <el-tooltip v-for="(s, i) in m.sources" :key="i" :content="s.snippet" placement="top">
              <el-tag size="small" effect="plain">{{ s.title }}</el-tag>
            </el-tooltip>
          </div>

          <span v-if="m.streaming" class="cursor">▍</span>
        </div>
      </div>
    </div>

    <div class="composer">
      <el-input
        v-model="question"
        type="textarea"
        :rows="2"
        maxlength="500"
        show-word-limit
        resize="none"
        placeholder="输入问题，如：优惠券可以叠加使用吗？（Enter 发送，Shift+Enter 换行）"
        @keydown.enter.exact.prevent="send"
      />
      <el-button v-if="sending" type="danger" plain @click="stopGenerate">停止生成</el-button>
      <el-button v-else type="primary" :disabled="!question.trim()" @click="send">发送</el-button>
    </div>
  </div>
</template>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 140px);
  background: #fff;
  border-radius: 14px;
  padding: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
}
.chat-box { flex: 1; overflow-y: auto; padding: 4px 8px; }
.message { display: flex; gap: 10px; margin-bottom: 18px; }
.message.user { flex-direction: row-reverse; }
.avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #fdf0e0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.bubble {
  max-width: 72%;
  padding: 10px 14px;
  border-radius: 12px;
  background: #f7f7f7;
  line-height: 1.7;
  word-break: break-word;
}
.message.user .bubble { background: #fff1e6; }
.markdown-body :deep(p) { margin: 4px 0; }
.markdown-body :deep(ul),
.markdown-body :deep(ol) { margin: 4px 0; padding-left: 20px; }
.markdown-body :deep(code) { background: #efe9e1; padding: 1px 5px; border-radius: 4px; }
.sources { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.source-label { font-size: 12px; color: #999; }
.degraded-tip { margin-top: 8px; }
.cursor { display: inline-block; animation: blink 1s steps(1) infinite; color: #8d5524; }
@keyframes blink { 50% { opacity: 0; } }
.composer {
  display: flex;
  gap: 10px;
  align-items: flex-end;
  padding-top: 12px;
  border-top: 1px solid #f0e6d8;
}
.composer .el-button { height: 54px; }
</style>
