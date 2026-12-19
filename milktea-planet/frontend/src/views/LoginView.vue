<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { register } from '@/api/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const mode = ref('login')
const loading = ref(false)
const formRef = ref()
const form = reactive({ phone: '', name: '', password: '' })

const rules = {
  phone: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' },
  ],
  name: [
    { required: true, message: '请输入昵称', trigger: 'blur' },
    { min: 2, max: 20, message: '昵称长度需在 2~20 个字符之间', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, max: 32, message: '密码长度需在 6~32 位之间', trigger: 'blur' },
  ],
}

function switchMode(next) {
  mode.value = next
  formRef.value?.clearValidate()
}

async function onSubmit() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  loading.value = true
  try {
    if (mode.value === 'register') {
      await register({ phone: form.phone.trim(), name: form.name.trim(), password: form.password })
      ElMessage.success('注册成功，请登录')
      mode.value = 'login'
      form.name = ''
      form.password = ''
      formRef.value?.clearValidate()
      return
    }

    await auth.login({ phone: form.phone.trim(), password: form.password })
    ElMessage.success('登录成功，欢迎回来～')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/drinks'
    router.replace(redirect)
  } catch (e) {
    // 业务错误/网络错误已由 Axios 拦截器统一提示，这里只需要恢复 loading
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card" shadow="always">
      <template #header>
        <div class="card-title">🧋 奶茶星球 · {{ mode === 'login' ? '登录' : '注册' }}</div>
      </template>

      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="onSubmit">
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" maxlength="11" placeholder="请输入 11 位手机号" />
        </el-form-item>

        <el-form-item v-if="mode === 'register'" label="昵称" prop="name">
          <el-input v-model="form.name" maxlength="20" placeholder="2~20 个字符" />
        </el-form-item>

        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="6~32 位密码"
            @keyup.enter="onSubmit"
          />
        </el-form-item>

        <el-button type="primary" class="submit-btn" :loading="loading" native-type="submit">
          {{ mode === 'login' ? '登录' : '注册' }}
        </el-button>

        <div class="switch-line">
          <template v-if="mode === 'login'">
            还没有账号？<el-link type="primary" @click="switchMode('register')">去注册</el-link>
          </template>
          <template v-else>
            已有账号？<el-link type="primary" @click="switchMode('login')">去登录</el-link>
          </template>
        </div>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #fdf6ec, #fce4ec);
}
.login-card { width: 380px; border-radius: 16px; }
.card-title { font-size: 18px; font-weight: 600; text-align: center; color: #8d5524; }
.submit-btn { width: 100%; margin-top: 8px; }
.switch-line { margin-top: 12px; text-align: center; font-size: 13px; color: #666; }
</style>
