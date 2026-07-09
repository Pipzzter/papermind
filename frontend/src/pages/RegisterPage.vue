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
const fullName = ref('')
const password = ref('')
const confirmPassword = ref('')
const error = ref('')
const passwordError = ref('')
const confirmError = ref('')
const submitting = ref(false)

const PASSWORD_MIN = 8
const PASSWORD_MAX = 128

// Only show the "or" divider + Google button when Google sign-in is configured.
const googleEnabled = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim().length > 0

/** Honour a ?redirect= target (same as LoginPage) instead of always going home. */
function redirectTarget(): string {
  const r = route.query.redirect
  return typeof r === 'string' && r.startsWith('/') ? r : '/'
}

async function onSubmit() {
  if (submitting.value) return
  error.value = ''
  passwordError.value = ''
  confirmError.value = ''

  if (password.value.length < PASSWORD_MIN) {
    passwordError.value = `Password must be at least ${PASSWORD_MIN} characters.`
    return
  }
  if (password.value.length > PASSWORD_MAX) {
    passwordError.value = `Password must be at most ${PASSWORD_MAX} characters.`
    return
  }
  if (confirmPassword.value !== password.value) {
    confirmError.value = 'Passwords do not match.'
    return
  }

  submitting.value = true
  try {
    await auth.register(email.value.trim(), password.value, fullName.value)
    router.replace(redirectTarget())
  } catch (e) {
    error.value =
      e instanceof ApiError
        ? e.status === 409
          ? 'An account with this email already exists.'
          : e.message
        : 'Something went wrong. Please try again.'
  } finally {
    submitting.value = false
  }
}

/** Sign up / in with Google, then honour the same redirect as registration. */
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
  <AuthShell title="Create your account" subtitle="Start studying smarter with PaperMind.">
    <form class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="register-email"
        v-model="email"
        label="Email"
        type="email"
        icon="mail"
        placeholder="you@example.com"
        autocomplete="email"
        required
      />
      <FormField
        id="register-name"
        v-model="fullName"
        label="Full name"
        type="text"
        icon="user"
        placeholder="Ada Lovelace (optional)"
        autocomplete="name"
      />
      <FormField
        id="register-password"
        v-model="password"
        label="Password"
        type="password"
        icon="lock"
        placeholder="At least 8 characters"
        autocomplete="new-password"
        hint="Use 8 or more characters."
        :error="passwordError"
        required
      />
      <FormField
        id="register-confirm"
        v-model="confirmPassword"
        label="Confirm password"
        type="password"
        icon="lock"
        placeholder="Re-enter your password"
        autocomplete="new-password"
        :error="confirmError"
        required
      />

      <button
        type="submit"
        class="btn-primary w-full py-2.5 text-sm"
        :disabled="submitting || !email.trim() || !password || !confirmPassword"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Creating account…' : 'Create account' }}</span>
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
      Already have an account?
      <RouterLink
        to="/login"
        class="font-medium text-accent-soft transition-colors hover:text-accent-ink"
      >
        Sign in
      </RouterLink>
    </template>
  </AuthShell>
</template>
