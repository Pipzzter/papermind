import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { setCrumbs } from '@/composables/useHeaderContext'
import { usernameGateRedirect } from './usernameGate'

/**
 * Route meta (refactor-v4 · ORCHESTRATOR C1).
 *
 * `shell` picks the frame DefaultLayout renders:
 *   'page' -> header + centred `max-w-7xl` padded main (the default)
 *   'full' -> header + zero-padding `h-[calc(100dvh-var(--app-header-h))]` main
 *   'bare' -> no header at all (auth pages own their full-screen shell)
 * A `public: true` route with no `shell` is treated as 'bare'.
 */
declare module 'vue-router' {
  interface RouteMeta {
    /** Guests-only route (login/register/…): authed users get bounced home. */
    public?: boolean
    /** Renders for BOTH guests and authed users (`/`, `/join/:token`). */
    open?: boolean
    /** Document title prefix. */
    title?: string
    /** Shell variant — see above. */
    shell?: 'page' | 'full' | 'bare'
  }
}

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
      // Dual-mode landing/home (DECISIONS D7): `open` routes render for BOTH
      // guests and authed users. HomePage switches guest -> landing funnel /
      // authed -> the profile home (avatar + details + "my spaces" rows).
      path: '/',
      name: 'home',
      component: () => import('@/pages/HomePage.vue'),
      meta: { open: true, title: 'Home', shell: 'page' },
    },
    {
      // Invite join page (DECISIONS D3, CONTRACTS C2/C7). `open` so it renders
      // for BOTH guests (who see a preview then sign in, round-tripping via
      // ?redirect) and authed users (who can accept).
      path: '/join/:token',
      name: 'join',
      component: () => import('@/pages/JoinPage.vue'),
      meta: { open: true, title: 'Join a space', shell: 'page' },
    },
    {
      // v4: the library is DISCOVERY only — public spaces the caller is not in.
      path: '/library',
      name: 'library',
      component: () => import('@/pages/LibraryPage.vue'),
      meta: { title: 'Discover', shell: 'page' },
    },
    {
      // v4: the account page moved from /profile to /settings; `/` is now the
      // profile home and links here via its "Profile settings" button.
      path: '/settings',
      name: 'settings',
      component: () => import('@/pages/ProfileSettingsPage.vue'),
      meta: { title: 'Settings', shell: 'page' },
    },
    {
      // Legacy account URL.
      path: '/profile',
      redirect: '/settings',
    },
    {
      // Public profile at /u/:username (authed; CONTRACTS C7).
      path: '/u/:username',
      name: 'user-profile',
      component: () => import('@/pages/UserProfilePage.vue'),
      meta: { title: 'Profile', shell: 'page' },
    },
    {
      // The Space workbench: materials on the left, viewer / Learn / activity on
      // the right. Learn lives HERE now (?tab=learn) — /study is gone.
      path: '/space/:owner/:subjectSlug',
      name: 'space',
      component: () => import('@/pages/SpacePage.vue'),
      meta: { title: 'Space', shell: 'full' },
    },
    {
      // Choose-your-handle gate (Google/legacy users land here before using the
      // app; see the beforeEach username gate). Authed, not public.
      path: '/choose-username',
      name: 'choose-username',
      component: () => import('@/pages/ChooseUsernamePage.vue'),
      meta: { title: 'Choose a username', shell: 'bare' },
    },
    {
      path: '/chat',
      name: 'chat',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat', shell: 'full' },
    },
    {
      // Owner-scoped space URL: /chat/<owner-handle>/<space-slug>. Slugs are
      // unique per owner, so both segments are needed to resolve a Space.
      path: '/chat/:owner/:subjectSlug',
      name: 'chat-subject',
      component: () => import('@/pages/ChatPage.vue'),
      meta: { title: 'Chat', shell: 'full' },
    },
    {
      // v4: Learn was absorbed by the Space workbench. Old study URLs land on
      // the space with its Learn tab open.
      path: '/study/:owner/:subjectSlug',
      redirect: (to) => ({ name: 'space', params: to.params, query: { tab: 'learn' } }),
    },
    {
      // …and the bare /study (no space selected) has no home any more.
      path: '/study',
      redirect: '/',
    },
    {
      // Catch-all 404 for unknown URLs (previously rendered blank). The guard
      // special-cases this route so it renders for both authed + guest users
      // instead of bouncing. Keep this LAST.
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/pages/NotFoundPage.vue'),
      meta: { title: 'Not found', shell: 'page' },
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
 *
 * Also resets the header breadcrumb (ORCHESTRATOR C2) — a page that wants one
 * re-publishes it on mount, so no page has to clean up after itself.
 */
router.afterEach((to) => {
  const title = to.meta.title
  document.title = title ? `${title} · PaperMind` : 'PaperMind'
  setCrumbs([])
})

export default router
