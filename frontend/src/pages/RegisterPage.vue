<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'
import AuthShell from '@/components/auth/AuthShell.vue'
import FormField from '@/components/ui/FormField.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const fullName = ref('')
const password = ref('')
const error = ref('')
const submitting = ref(false)

async function onSubmit() {
  if (submitting.value) return
  error.value = ''

  if (password.value.length < 8) {
    error.value = 'Password must be at least 8 characters.'
    return
  }

  submitting.value = true
  try {
    await auth.register(email.value.trim(), password.value, fullName.value)
    router.replace('/')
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
        required
      />

      <button
        type="submit"
        class="btn-primary w-full py-2.5 text-sm"
        :disabled="submitting || !email.trim() || !password"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Creating account…' : 'Create account' }}</span>
      </button>
    </form>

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
