import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import './assets/main.css'
import { setUnauthorizedHandler } from './api/client'
import { useAuthStore } from './stores/auth'

const app = createApp(App)

const pinia = createPinia()
app.use(pinia)
app.use(router)

// Auth store must exist before we register handlers / bootstrap.
const auth = useAuthStore(pinia)

// When any API call returns 401, the client clears the token; here we sync the
// store and send the user to /login (preserving where they were heading).
setUnauthorizedHandler(() => {
  auth.logout()
  if (router.currentRoute.value.name !== 'login') {
    // Swallow benign navigation-duplication rejections (e.g. if the guard is
    // already redirecting during initial load).
    router
      .push({
        name: 'login',
        query: { redirect: router.currentRoute.value.fullPath },
      })
      .catch(() => {})
  }
})

// Restore the session (validate persisted token) before mounting so the first
// route resolution sees the correct auth state.
auth.bootstrap().finally(() => {
  app.mount('#app')
})
