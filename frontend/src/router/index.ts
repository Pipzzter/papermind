import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { usernameGateRedirect } from './usernameGate'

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
      // Dual-mode landing/dashboard (DECISIONS D7): `open` routes render for
      // BOTH guests and authed users. HomePage switches guest -> landing (S3) /
      // authed -> dashboard (S5); until then the existing hero is the interim view.
      path: '/',
      name: 'home',
      component: () => import('@/pages/HomePage.vue'),
      meta: { open: true, title: 'Home' },
    },
    {
      // Invite join page (DECISIONS D3, CONTRACTS C2/C7). `open` so it renders
      // for BOTH guests (who see a preview then sign in, round-tripping via
      // ?redirect) and authed users (who can accept). Session 1.
      path: '/join/:token',
      name: 'join',
      component: () => import('@/pages/JoinPage.vue'),
      meta: { open: true, title: 'Join a space' },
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
      // v3 (S2): /profile becomes the Account page (path unchanged, DECISIONS D4).
      meta: { title: 'Account' },
    },
    {
      // v3 (S2): public profile at /u/:username (authed; CONTRACTS C7).
      path: '/u/:username',
      name: 'user-profile',
      component: () => import('@/pages/UserProfilePage.vue'),
      meta: { title: 'Profile' },
    },
    // ----- v3 (S4): space page (CONTRACTS C7, DECISIONS D8) -----
    {
      // The canonical "home of a Space": owner-scoped, split-screen materials +
      // preview + activity. Resolves via subjectsApi.getByOwnerSlug (403 → lock
      // card, 404 → not-found). Library cards + chat breadcrumb land here.
      path: '/space/:owner/:subjectSlug',
      name: 'space',
      component: () => import('@/pages/SpacePage.vue'),
      meta: { title: 'Space' },
    },
    // ----- end v3 (S4) -----
    {
      // Choose-your-handle gate (Google/legacy users land here before using the
      // app; see the beforeEach username gate). Authed, not public.
      path: '/choose-username',
      name: 'choose-username',
      component: () => import('@/pages/ChooseUsernamePage.vue'),
      meta: { title: 'Choose a username' },
    },
    {
      path: '/chat',
      name: 'chat',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat' },
    },
    {
      // Owner-scoped space URL: /chat/<owner-handle>/<space-slug>. Slugs are
      // unique per owner, so both segments are needed to resolve a Space.
      path: '/chat/:owner/:subjectSlug',
      name: 'chat-subject',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat' },
    },
    {
      // Both segments optional so the bare /study (no Space selected) still
      // works; the owner-scoped form is /study/<owner-handle>/<space-slug>.
      path: '/study/:owner?/:subjectSlug?',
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
 * - `meta.open` routes (`/`, `/join/:token`) render for BOTH guests and authed
 *   users: the guard skips the guest->login and authed->home bounces for them
 *   (DECISIONS D7). The username gate STILL applies to authed users on open
 *   routes (guests are untouched — the gate requires `isAuthenticated`), so an
 *   invited new user picks a handle first and returns via `?redirect`.
 * - Unauthenticated users are redirected to /login for any non-public,
 *   non-open route (carrying the intended path in ?redirect).
 * - Authenticated users who hit a `meta.public` route (/login, /register) are
 *   bounced to '/'.
 * - Authenticated users without a username are gated to /choose-username before
 *   any non-public route (see usernameGateRedirect); users who already have one
 *   are bounced off /choose-username.
 */
router.beforeEach((to) => {
  const auth = useAuthStore()
  const isPublic = to.meta.public === true
  const isOpen = to.meta.open === true

  // The 404 page renders for everyone (never redirect an unknown URL to
  // /login or /home — show the themed not-found instead).
  if (to.name === 'not-found') return true

  // Open routes bypass BOTH access bounces (but not the username gate below).
  if (!isOpen) {
    if (!auth.isAuthenticated && !isPublic) {
      return { name: 'login', query: { redirect: to.fullPath } }
    }

    if (auth.isAuthenticated && isPublic) {
      return { name: 'home' }
    }
  }

  // Username gate (only once the profile has loaded; see usernameGate.ts).
  // Applies to authed users everywhere except public routes; on open routes it
  // still fires for authed-without-handle users but never for guests.
  const gate = usernameGateRedirect({
    isAuthenticated: auth.isAuthenticated,
    userLoaded: auth.user !== null,
    username: auth.user?.username,
    isPublic,
    routeName: (to.name as string | undefined) ?? undefined,
    fullPath: to.fullPath,
  })
  if (gate) return gate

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
