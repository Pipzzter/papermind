import { createApp } from 'vue'
import { createPinia } from 'pinia'

// Self-hosted variable fonts (Paper & Ink — DESIGN §3). No font CDN: privacy
// story for universities. Playfair Display = display face (font-display utility);
// Inter = UI face (font-sans); JetBrains Mono = code (font-mono).
import '@fontsource-variable/playfair-display'
import '@fontsource-variable/inter'
import '@fontsource-variable/jetbrains-mono'

import App from './App.vue'
import router from './router'
import './assets/main.css'
import { setUnauthorizedHandler } from './api/client'
import { useAuthStore } from './stores/auth'
import { useToast } from './composables/useToast'

const app = createApp(App)

const pinia = createPinia()
app.use(pinia)
app.use(router)

// Global error boundary for errors NOT contained by a component boundary (async
// callbacks, event handlers). Component render/lifecycle errors are caught by
// App.vue's onErrorCaptured, which shows a full fallback. Here we just log and
// surface a toast so stray failures aren't silent.
app.config.errorHandler = (err, _instance, info) => {
  console.error('Unhandled app error:', err, info)
  useToast().error('Something went wrong. Please try again.')
}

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
// route resolution sees the correct auth state — but never let a hung/unreachable
// backend block the mount forever. Race bootstrap() against a short timeout and
// mount regardless: bootstrap() swallows its own errors (flagging
// `sessionUnreachable`), and the app tolerates an as-yet-unloaded user, so a
// late-resolving bootstrap still updates the UI reactively after mount.
const BOOTSTRAP_TIMEOUT_MS = 8000
const bootstrapTimeout = new Promise<void>((resolve) => {
  setTimeout(resolve, BOOTSTRAP_TIMEOUT_MS)
})
Promise.race([auth.bootstrap(), bootstrapTimeout]).finally(() => {
  app.mount('#app')
})
