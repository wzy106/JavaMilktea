<script setup>
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

async function handleLogout() {
  const ok = await ElMessageBox.confirm('确定要退出登录吗？', '提示', {
    confirmButtonText: '退出',
    cancelButtonText: '取消',
    type: 'warning',
  }).then(() => true).catch(() => false)
  if (!ok) return

  await auth.logout()
  ElMessage.success('已退出登录')
  router.replace('/login')
}
</script>

<template>
  <el-container class="layout">
    <el-header class="header">
      <div class="brand">🧋 奶茶星球</div>
      <el-menu mode="horizontal" router :default-active="$route.path" class="nav" :ellipsis="false">
        <el-menu-item index="/drinks">点单</el-menu-item>
        <el-menu-item index="/orders">我的订单</el-menu-item>
        <el-menu-item index="/ai-chat">AI 客服</el-menu-item>
      </el-menu>
      <div class="user-box">
        <span class="welcome">
          {{ auth.displayName }}
          <el-tag v-if="auth.isAdmin" size="small" type="danger" class="role-tag">管理员</el-tag>
        </span>
        <el-button link type="primary" @click="handleLogout">退出登录</el-button>
      </div>
    </el-header>
    <el-main class="main">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout { min-height: 100vh; background: #faf7f2; }
.header { display: flex; align-items: center; gap: 24px; background: #fff; border-bottom: 1px solid #f0e6d8; }
.brand { font-size: 20px; font-weight: 700; color: #8d5524; white-space: nowrap; }
.nav { flex: 1; border-bottom: none; }
.user-box { display: flex; align-items: center; gap: 12px; white-space: nowrap; }
.role-tag { margin-left: 6px; }
.main { max-width: 1080px; width: 100%; margin: 0 auto; }
</style>
