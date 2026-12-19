import { defineStore } from 'pinia'
import { login as loginApi, logout as logoutApi } from '@/api/auth'
import { getToken, setToken, clearToken, getStoredUser, setStoredUser } from '@/utils/token'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: getToken(),
    user: getStoredUser(),
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    isAdmin: (state) => state.user?.role === 'ADMIN',
    displayName: (state) => state.user?.name || '游客',
  },

  actions: {
    async login(form) {
      const data = await loginApi(form)
      this.token = data.token
      this.user = { memberId: data.memberId, name: data.name, role: data.role }
      setToken(data.token)
      setStoredUser(this.user)
      return data
    },

    async logout() {
      try {
        await logoutApi()
      } catch {
        // 即使后端登出接口失败，也要清理本地登录态
      } finally {
        this.token = ''
        this.user = null
        clearToken()
      }
    },
  },
})
