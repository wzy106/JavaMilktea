import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './styles/main.css'

// Element Plus 组件/指令与 ElMessage 等 API 由 unplugin-auto-import + unplugin-vue-components 按需引入
const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
