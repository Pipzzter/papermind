<script setup lang="ts">
/**
 * Forgot-password page (public). Collects an email and calls
 * authApi.forgotPassword, which ALWAYS returns 200 with a generic message —
 * whether or not the email is registered (anti-enumeration). So we show one
 * generic success state regardless of the outcome and never reveal existence.
 */
import { ref } from 'vue'
import { authApi } from '@/api/services'
import AuthShell from '@/components/auth/AuthShell.vue'
import FormField from '@/components/ui/FormField.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const email = ref('')
const submitting = ref(false)
const sent = ref(false)
const error = ref('')

async function onSubmit() {
  if (submitting.value) return
  const value = email.value.trim()
  if (!value) {
    error.value = 'Please enter your email address.'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    await authApi.forgotPassword(value)
    // Always succeed generically — the backend does not disclose existence.
    sent.value = true
  } catch (e) {
    // Only genuine transport/server errors reach here (e.g. rate-limited).
    error.value = e instanceof Error ? e.message : 'Something went wrong. Please try again.'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell
    title="Reset your password"
    subtitle="Enter your email and we'll send you a reset link."
  >
    <!-- Generic success (shown whether or not the email exists) -->
    <div v-if="sent" class="text-center">
      <span
        class="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-success/40 bg-success/10 text-success"
      >
        <AppIcon name="mail" class="h-7 w-7" />
      </span>
      <h2 class="mt-5 text-base font-semibold text-ink">Check your email</h2>
      <p class="mx-auto mt-2 max-w-sm text-sm text-ink-muted">
        If an account exists for
        <span class="font-medium text-ink-soft">{{ email.trim() }}</span>, we've sent a link to
        reset your password. The link expires soon, so use it promptly.
      </p>
    </div>

    <form v-else class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="forgot-email"
        v-model="email"
        label="Email"
        type="email"
        icon="mail"
        placeholder="you@example.com"
        autocomplete="email"
        required
      />

      <button
        type="submit"
        class="btn-primary w-full py-2.5 text-sm"
        :disabled="submitting || !email.trim()"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Sending…' : 'Send reset link' }}</span>
      </button>
    </form>

    <template #footer>
      Remembered it?
      <RouterLink
        to="/login"
        class="font-medium text-accent-soft transition-colors hover:text-accent-ink"
      >
        Back to sign in
      </RouterLink>
    </template>
  </AuthShell>
</template>
