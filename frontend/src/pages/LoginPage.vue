<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import AuthShell from '@/components/auth/AuthShell.vue'
import FormField from '@/components/ui/FormField.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import GoogleSignInButton from '@/components/auth/GoogleSignInButton.vue'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const toast = useToast()

const email = ref('')
const password = ref('')
const error = ref('')
const submitting = ref(false)

// Only show the "or" divider + Google button when Google sign-in is configured.
const googleEnabled = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim().length > 0

function redirectTarget(): string {
  const r = route.query.redirect
  return typeof r === 'string' && r.startsWith('/') ? r : '/'
}

async function onSubmit() {
  if (submitting.value) return
  error.value = ''
  submitting.value = true
  try {
    await auth.login(email.value.trim(), password.value)
    router.replace(redirectTarget())
  } catch (e) {
    error.value =
      e instanceof ApiError
        ? e.status === 401
          ? 'Invalid email or password.'
          : e.message
        : 'Something went wrong. Please try again.'
  } finally {
    submitting.value = false
  }
}

/** Exchange the Google credential for a session, then run the same redirect. */
async function onGoogleCredential(credential: string) {
  error.value = ''
  try {
    await auth.loginWithGoogle(credential)
    router.replace(redirectTarget())
  } catch (e) {
    const msg =
      e instanceof ApiError
        ? e.status === 401
          ? 'Google sign-in failed. Please try again.'
          : e.message
        : 'Something went wrong signing in with Google.'
    toast.error(msg)
  }
}

function onGoogleError(message: string) {
  toast.error(message)
}
</script>

<template>
  <AuthShell title="Welcome back" subtitle="Sign in to continue to PaperMind.">
    <form class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="login-email"
        v-model="email"
        label="Email"
        type="email"
        icon="mail"
        placeholder="you@example.com"
        autocomplete="email"
        required
      />
      <div>
        <FormField
          id="login-password"
          v-model="password"
          label="Password"
          type="password"
          icon="lock"
          placeholder="Your password"
          autocomplete="current-password"
          required
        />
        <div class="mt-1.5 text-right">
          <RouterLink
            to="/forgot-password"
            class="text-xs font-medium text-accent-soft transition-colors hover:text-accent-ink"
          >
            Forgot password?
          </RouterLink>
        </div>
      </div>

      <button
        type="submit"
        class="btn-primary w-full py-2.5 text-sm"
        :disabled="submitting || !email.trim() || !password"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Signing in…' : 'Sign in' }}</span>
      </button>
    </form>

    <!-- Google sign-in (only when VITE_GOOGLE_CLIENT_ID is configured). -->
    <template v-if="googleEnabled">
      <div class="my-5 flex items-center gap-3 text-xs text-ink-muted" aria-hidden="true">
        <span class="h-px flex-1 bg-line"></span>
        or
        <span class="h-px flex-1 bg-line"></span>
      </div>
      <GoogleSignInButton @credential="onGoogleCredential" @error="onGoogleError" />
    </template>

    <template #footer>
      Don't have an account?
      <RouterLink
        to="/register"
        class="font-medium text-accent-soft transition-colors hover:text-accent-ink"
      >
        Create one
      </RouterLink>
    </template>
  </AuthShell>
</template>
