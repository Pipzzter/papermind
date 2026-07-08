import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/pages/LoginPage.vue'),
      meta: { public: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/pages/RegisterPage.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      name: 'home',
      component: () => import('@/pages/HomePage.vue'),
    },
    {
      path: '/library',
      name: 'library',
      component: () => import('@/pages/LibraryPage.vue'),
    },
    {
      path: '/profile',
      name: 'profile',
      component: () => import('@/pages/ProfilePage.vue'),
    },
    {
      path: '/chat',
      name: 'chat',
      component: () => import('@/pages/ChatPage.vue'),
    },
    {
      path: '/chat/:subjectSlug',
      name: 'chat-subject',
      component: () => import('@/pages/ChatPage.vue'),
    },
    {
      path: '/study/:subjectSlug?',
      name: 'study',
      component: () => import('@/pages/StudyPage.vue'),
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

  if (!auth.isAuthenticated && !isPublic) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (auth.isAuthenticated && isPublic) {
    return { name: 'home' }
  }

  return true
})

export default router
