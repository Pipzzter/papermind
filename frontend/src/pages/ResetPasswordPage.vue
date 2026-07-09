<script setup lang="ts">
/**
 * Reset-password page (public). Reads the `token` from the query string (the
 * emailed link is {frontend_base_url}/reset-password?token=...), collects a new
 * password + confirmation (enforcing the same 8..128 policy as registration
 * client-side), and calls authApi.resetPassword.
 *
 * Outcomes:
 *  - 200 → success state + link to /login.
 *  - 400 → invalid/expired token (offer to request a new link).
 *  - 422 → password failed the server policy (surface the detail).
 */
import { ref, computed } from 'vue'
import { useRoute } from 'vue-router'
import { authApi } from '@/api/services'
import { ApiError } from '@/api/client'
import AuthShell from '@/components/auth/AuthShell.vue'
import FormField from '@/components/ui/FormField.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const route = useRoute()

// The token arrives in the query (?token=...). Missing/blank => invalid link.
const token = computed(() => {
  const t = route.query.token
  return typeof t === 'string' ? t : ''
})

const password = ref('')
const confirm = ref('')
const submitting = ref(false)
const error = ref('')
const done = ref(false)
/** True when the token itself is rejected (400) — a fresh link is required. */
const tokenInvalid = ref(false)

const MIN = 8
const MAX = 128

async function onSubmit() {
  if (submitting.value) return
  error.value = ''

  if (!token.value) {
    tokenInvalid.value = true
    return
  }
  if (password.value.length < MIN) {
    error.value = `Password must be at least ${MIN} characters.`
    return
  }
  if (password.value.length > MAX) {
    error.value = `Password must be at most ${MAX} characters.`
    return
  }
  if (password.value !== confirm.value) {
    error.value = 'Passwords do not match.'
    return
  }

  submitting.value = true
  try {
    await authApi.resetPassword(token.value, password.value)
    done.value = true
  } catch (e) {
    if (e instanceof ApiError) {
      if (e.status === 400) {
        tokenInvalid.value = true
      } else if (e.status === 422) {
        // Server rejected the password against its policy.
        error.value = e.message || 'That password is not allowed. Choose a stronger one.'
      } else {
        error.value = e.message || 'Something went wrong. Please try again.'
      }
    } else {
      error.value = 'Something went wrong. Please try again.'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell title="Choose a new password" subtitle="Set a new password for your account.">
    <!-- Success -->
    <div v-if="done" class="text-center">
      <span
        class="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-success/40 bg-success/10 text-success"
      >
        <AppIcon name="check" class="h-7 w-7" />
      </span>
      <h2 class="mt-5 text-base font-semibold text-ink">Password updated</h2>
      <p class="mx-auto mt-2 max-w-sm text-sm text-ink-muted">
        Your password has been reset. You can now sign in with your new password.
      </p>
      <RouterLink to="/login" class="btn-primary mt-6 w-full justify-center py-2.5 text-sm">
        <AppIcon name="arrow-right" class="h-4 w-4" />
        Go to sign in
      </RouterLink>
    </div>

    <!-- Invalid / expired token (missing or 400) -->
    <div v-else-if="tokenInvalid" class="text-center">
      <span
        class="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-danger/40 bg-danger/10 text-danger"
      >
        <AppIcon name="alert" class="h-7 w-7" />
      </span>
      <h2 class="mt-5 text-base font-semibold text-ink">This link is invalid or expired</h2>
      <p class="mx-auto mt-2 max-w-sm text-sm text-ink-muted">
        Password reset links can only be used once and expire after a short time. Request a fresh
        one to continue.
      </p>
      <RouterLink
        to="/forgot-password"
        class="btn-primary mt-6 w-full justify-center py-2.5 text-sm"
      >
        <AppIcon name="mail" class="h-4 w-4" />
        Request a new link
      </RouterLink>
    </div>

    <!-- Reset form -->
    <form v-else class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="reset-password"
        v-model="password"
        label="New password"
        type="password"
        icon="lock"
        placeholder="At least 8 characters"
        autocomplete="new-password"
        hint="Use 8 or more characters."
        required
      />
      <FormField
        id="reset-confirm"
        v-model="confirm"
        label="Confirm password"
        type="password"
        icon="lock"
        placeholder="Re-enter your new password"
        autocomplete="new-password"
        required
      />

      <button
        type="submit"
        class="btn-primary w-full py-2.5 text-sm"
        :disabled="submitting || !password || !confirm"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Updating…' : 'Reset password' }}</span>
      </button>
    </form>

    <template #footer>
      Back to
      <RouterLink
        to="/login"
        class="font-medium text-accent-ink transition-colors hover:text-accent"
      >
        sign in
      </RouterLink>
    </template>
  </AuthShell>
</template>
