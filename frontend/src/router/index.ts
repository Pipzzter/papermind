import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/pages/LoginPage.vue'),
      meta: { public: true, title: 'Sign in' },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/pages/RegisterPage.vue'),
      meta: { public: true, title: 'Create account' },
    },
    {
      path: '/forgot-password',
      name: 'forgot-password',
      component: () => import('@/pages/ForgotPasswordPage.vue'),
      meta: { public: true, title: 'Forgot password' },
    },
    {
      path: '/reset-password',
      name: 'reset-password',
      component: () => import('@/pages/ResetPasswordPage.vue'),
      meta: { public: true, title: 'Reset password' },
    },
    {
      path: '/',
      name: 'home',
      component: () => import('@/pages/HomePage.vue'),
      meta: { title: 'Home' },
    },
    {
      path: '/library',
      name: 'library',
      component: () => import('@/pages/LibraryPage.vue'),
      meta: { title: 'Library' },
    },
    {
      path: '/profile',
      name: 'profile',
      component: () => import('@/pages/ProfilePage.vue'),
      meta: { title: 'Profile' },
    },
    {
      path: '/chat',
      name: 'chat',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat' },
    },
    {
      path: '/chat/:subjectSlug',
      name: 'chat-subject',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat' },
    },
    {
      path: '/study/:subjectSlug?',
      name: 'study',
      component: () => import('@/pages/StudyPage.vue'),
      meta: { title: 'Study' },
    },
    {
      // Catch-all 404 for unknown URLs (previously rendered blank). The guard
      // special-cases this route so it renders for both authed + guest users
      // instead of bouncing. Keep this LAST.
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/pages/NotFoundPage.vue'),
      meta: { title: 'Not found' },
    },
  ],
})

/**
 * Global auth guard.
 * - Unauthenticated users are redirected to /login for any non-public route
 *   (carrying the intended path in ?redirect so we can return after login).
 * - Authenticated users who hit /login or /register are bounced to '/'.
 */
router.beforeEach((to) => {
  const auth = useAuthStore()
  const isPublic = to.meta.public === true

  // The 404 page renders for everyone (never redirect an unknown URL to
  // /login or /home — show the themed not-found instead).
  if (to.name === 'not-found') return true

  if (!auth.isAuthenticated && !isPublic) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (auth.isAuthenticated && isPublic) {
    return { name: 'home' }
  }

  return true
})

/**
 * Per-route document title. Each route sets `meta.title`; we suffix the app
 * name, avoiding a doubled "PaperMind" when a title is missing (the root/brand
 * case just shows "PaperMind").
 */
router.afterEach((to) => {
  const title = to.meta.title as string | undefined
  document.title = title ? `${title} · PaperMind` : 'PaperMind'
})

export default router
