<script setup lang="ts">
/**
 * ChooseUsernamePage — the "pick your handle" gate.
 *
 * Users without a username (Google/legacy accounts) are routed here by the
 * router's username gate before they can use any non-public route. On success we
 * refresh the profile (so the gate stops firing) and return to the intended
 * target (?redirect), defaulting home.
 */
import { ref, computed, watch, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import AuthShell from '@/components/auth/AuthShell.vue'
import FormField from '@/components/ui/FormField.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import {
  normalizeUsernameInput,
  isValidUsername,
  usernameError,
  USERNAME_HINT,
} from '@/utils/username'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const username = ref('')
const submitting = ref(false)
const serverError = ref('')
const availabilityError = ref('')

/** Honour a safe ?redirect target (same rule as login/register). */
function redirectTarget(): string {
  const r = route.query.redirect
  return typeof r === 'string' && r.startsWith('/') ? r : '/'
}

function onInput(value: string) {
  username.value = normalizeUsernameInput(value)
  serverError.value = ''
  availabilityError.value = ''
}

const formatError = computed(() => usernameError(username.value))
// Field-level message: client format error, then the live "taken" hint.
const fieldError = computed(() => formatError.value || availabilityError.value)
const canSubmit = computed(
  () => isValidUsername(username.value) && !availabilityError.value && !submitting.value,
)

// Debounced live availability check — best-effort UX; submit stays authoritative.
let checkTimer: ReturnType<typeof setTimeout> | null = null
watch(username, (v) => {
  availabilityError.value = ''
  if (checkTimer) clearTimeout(checkTimer)
  if (!isValidUsername(v)) return
  checkTimer = setTimeout(async () => {
    try {
      const res = await usersApi.usernameAvailable(v)
      if (username.value === v && res.valid && !res.available) {
        availabilityError.value = 'That username is taken.'
      }
    } catch {
      /* ignore live-check failures; submit re-validates */
    }
  }, 400)
})

onUnmounted(() => {
  if (checkTimer) clearTimeout(checkTimer)
})

async function onSubmit() {
  if (!canSubmit.value) return
  submitting.value = true
  serverError.value = ''
  try {
    await usersApi.setUsername(username.value.trim())
    await auth.fetchMe()
    router.replace(redirectTarget())
  } catch (e) {
    if (e instanceof ApiError) {
      serverError.value =
        e.status === 409
          ? 'That username is taken.'
          : e.status === 422
            ? 'That username is invalid or reserved.'
            : e.message
    } else {
      serverError.value = 'Something went wrong. Please try again.'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell
    title="Choose your username"
    subtitle="Your handle powers your public profile and space URLs (like /u/you). You can change it later."
  >
    <form class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="serverError" :message="serverError" />

      <FormField
        id="choose-username"
        :model-value="username"
        label="Username"
        icon="user"
        placeholder="e.g. ada-lovelace"
        :hint="USERNAME_HINT"
        :error="fieldError"
        autocomplete="username"
        required
        @update:model-value="onInput"
      />

      <button type="submit" class="btn-primary w-full py-2.5 text-sm" :disabled="!canSubmit">
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Saving…' : 'Continue' }}</span>
      </button>
    </form>
  </AuthShell>
</template>
