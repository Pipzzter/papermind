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
import type { User } from '@/types'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const user = ref<User | null>(null)

  const isAuthenticated = computed(() => !!token.value)
  const hasGeminiKey = computed(() => user.value?.has_gemini_key ?? false)

  function applyToken(newToken: string) {
    token.value = newToken
    setToken(newToken)
  }

  /** Clear all auth state locally (does not call the server). */
  function logout() {
    token.value = null
    user.value = null
    clearToken()
  }

  async function fetchMe(): Promise<void> {
    user.value = await usersApi.me()
  }

  async function login(email: string, password: string): Promise<void> {
    const res = await authApi.login(email, password)
    applyToken(res.access_token)
    await fetchMe()
  }

  async function register(
    email: string,
    password: string,
    fullName?: string,
  ): Promise<void> {
    const res = await authApi.register({
      email,
      password,
      full_name: fullName?.trim() ? fullName.trim() : undefined,
    })
    applyToken(res.access_token)
    await fetchMe()
  }

  /**
   * Called once on app start. If a token is present, load the user. A 401 (or
   * any auth failure) means the token is stale -> log out.
   */
  async function bootstrap(): Promise<void> {
    if (!token.value) return
    try {
      await fetchMe()
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        logout()
      } else {
        // Network/other error: keep the token but leave user null; the next
        // protected request will re-validate. Don't trap the user offline.
        console.error('Failed to restore session:', e)
      }
    }
  }

  return {
    token,
    user,
    isAuthenticated,
    hasGeminiKey,
    login,
    register,
    logout,
    fetchMe,
    bootstrap,
  }
})
