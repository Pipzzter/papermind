/**
 * Auth store
 *
 * Holds the access token + current user. The token is persisted in
 * localStorage (via the api client's helpers so there's one storage key).
 * On app start, bootstrap() calls fetchMe if a token exists and logs out on a
 * 401 (handled by the client clearing the token + this store reacting).
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { authApi, usersApi } from '@/api/services'
import { getToken, setToken, clearToken, ApiError } from '@/api/client'
import { isAiProvider } from '@/utils/aiProviders'
import type { AiProvider, User } from '@/types'

/**
 * Decode a JWT's `exp` (seconds since epoch) without verifying the signature —
 * we only use it to proactively drop an obviously-expired token client-side so
 * the route guard doesn't let the user in only to bounce on the first 401.
 * Returns null when the token is malformed or has no numeric `exp`.
 */
function jwtExpMs(token: string): number | null {
  try {
    const payload = token.split('.')[1]
    if (!payload) return null
    // base64url -> base64, then decode + JSON parse.
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/'))
    const data = JSON.parse(json) as { exp?: number }
    return typeof data.exp === 'number' ? data.exp * 1000 : null
  } catch {
    return null
  }
}

/** True when the token carries an `exp` in the past. Unknown/absent exp => not expired. */
function isTokenExpired(token: string): boolean {
  const expMs = jwtExpMs(token)
  return expMs !== null && expMs <= Date.now()
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const user = ref<User | null>(null)
  /**
   * True when we hold a token but couldn't reach the server to load the user on
   * bootstrap (network/5xx, NOT a 401). The header uses this to show a "retry"
   * affordance instead of a bogus "?" avatar.
   */
  const sessionUnreachable = ref(false)

  const isAuthenticated = computed(() => !!token.value)

  // --- v4: multi-provider AI keys ------------------------------------------
  // All of these are DERIVED from `user`; nothing here writes optimistically —
  // every mutation goes save -> fetchMe() -> flags follow (the same pattern the
  // username/profile edits use), so the UI can never claim a key exists that
  // the server didn't accept.
  const hasGeminiKey = computed(() => user.value?.has_gemini_key ?? false)
  const hasOpenAiKey = computed(() => user.value?.has_openai_key ?? false)
  /** True when at least one provider key is stored (gates every AI surface). */
  const hasAnyAiKey = computed(() => hasGeminiKey.value || hasOpenAiKey.value)
  /** The account-wide default provider; null until the user stores a key. */
  const aiProvider = computed<AiProvider | null>(() => {
    const p = user.value?.ai_provider
    return isAiProvider(p) ? p : null
  })
  /**
   * Providers the user can actually pick from, narrowed to the ones this build
   * knows how to render. Falls back to deriving the list from the per-provider
   * key flags when the server omits `available_providers` (older backend), so
   * the picker never disappears just because a field is missing.
   */
  const availableProviders = computed<AiProvider[]>(() => {
    const raw = user.value?.available_providers
    if (Array.isArray(raw) && raw.length > 0) return raw.filter(isAiProvider)
    const derived: AiProvider[] = []
    if (hasGeminiKey.value) derived.push('gemini')
    if (hasOpenAiKey.value) derived.push('openai')
    return derived
  })

  /** Whether the signed-in user is an administrator (gates global publish, etc.). */
  const isAdmin = computed(() => user.value?.is_admin ?? false)

  function applyToken(newToken: string) {
    token.value = newToken
    setToken(newToken)
  }

  /** Clear all auth state locally (does not call the server). */
  function logout() {
    token.value = null
    user.value = null
    sessionUnreachable.value = false
    clearToken()
  }

  async function fetchMe(): Promise<void> {
    user.value = await usersApi.me()
    sessionUnreachable.value = false
  }

  /**
   * Change the account-wide default AI provider, then reload the profile so
   * `aiProvider` / `availableProviders` reflect what the server actually
   * stored. Errors propagate for the caller to surface.
   */
  async function setAiProvider(provider: AiProvider): Promise<void> {
    await usersApi.setAiProvider(provider)
    await fetchMe()
  }

  async function login(email: string, password: string): Promise<void> {
    const res = await authApi.login(email, password)
    applyToken(res.access_token)
    await fetchMe()
  }

  /**
   * Sign in with a Google ID-token credential (from the GIS button). Mirrors
   * `login`: applies the returned app token and loads the user. On the backend
   * this creates/links the account (see CONTRACTS C2) — callers treat success
   * the same as a password login and run the same redirect.
   */
  async function loginWithGoogle(credential: string): Promise<void> {
    const res = await authApi.google(credential)
    applyToken(res.access_token)
    await fetchMe()
  }

  async function register(
    email: string,
    password: string,
    fullName?: string,
    username?: string,
  ): Promise<void> {
    const res = await authApi.register({
      email,
      password,
      full_name: fullName?.trim() ? fullName.trim() : undefined,
      username: username?.trim() ? username.trim() : undefined,
    })
    applyToken(res.access_token)
    await fetchMe()
  }

  /** Retry loading the user after a "server unreachable" bootstrap failure. */
  async function retrySession(): Promise<void> {
    sessionUnreachable.value = false
    await bootstrap()
  }

  /**
   * Called once on app start. If a token is present, load the user.
   * - An expired token (checked client-side via its `exp`) is dropped up front
   *   so the route guard never passes on a dead token.
   * - A 401 (or any auth failure) means the token is stale -> log out.
   * - A network/5xx failure keeps the token but flags the session as
   *   "unreachable" so the UI can show a retry state instead of a bogus "?".
   */
  async function bootstrap(): Promise<void> {
    if (!token.value) return
    if (isTokenExpired(token.value)) {
      logout()
      return
    }
    try {
      await fetchMe()
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        logout()
      } else {
        // Network/other error: keep the token but flag unreachable; the next
        // protected request will re-validate. Don't trap the user offline.
        sessionUnreachable.value = true
        console.error('Failed to restore session:', e)
      }
    }
  }

  return {
    token,
    user,
    sessionUnreachable,
    isAuthenticated,
    hasGeminiKey,
    hasOpenAiKey,
    hasAnyAiKey,
    aiProvider,
    availableProviders,
    setAiProvider,
    isAdmin,
    login,
    loginWithGoogle,
    register,
    logout,
    fetchMe,
    bootstrap,
    retrySession,
  }
})
