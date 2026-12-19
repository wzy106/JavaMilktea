import { createRouter, createWebHistory } from 'vue-router'
import { getToken } from '@/utils/token'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { guestOnly: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/MemberLayout.vue'),
    redirect: '/drinks',
    children: [
      {
        path: 'drinks',
        name: 'drinks',
        component: () => import('@/views/DrinkListView.vue'),
        meta: { requiresAuth: true, title: '点单' },
      },
      {
        path: 'orders',
        name: 'orders',
        component: () => import('@/views/OrderListView.vue'),
        meta: { requiresAuth: true, title: '我的订单' },
      },
      {
        path: 'ai-chat',
        name: 'aiChat',
        component: () => import('@/views/AiChatView.vue'),
        meta: { requiresAuth: true, title: 'AI 客服' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/drinks' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach((to) => {
  const loggedIn = !!getToken()

  if (to.meta.requiresAuth && !loggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.meta.guestOnly && loggedIn) {
    return { name: 'drinks' }
  }
  return true
})

router.afterEach((to) => {
  document.title = `${to.meta.title || '首页'} · 奶茶星球`
})

export default router
