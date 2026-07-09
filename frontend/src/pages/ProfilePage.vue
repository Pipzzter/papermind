<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { subjectsApi, usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import SubjectMembers from '@/components/profile/SubjectMembers.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import {
  normalizeUsernameInput,
  isValidUsername,
  usernameError,
  USERNAME_HINT,
} from '@/utils/username'

const auth = useAuthStore()
const toast = useToast()

// --- Username (URL handle) ---
const editingUsername = ref(false)
const usernameInput = ref('')
const usernameSaving = ref(false)
const usernameServerError = ref('')
const usernameFieldError = computed(
  () => usernameServerError.value || usernameError(usernameInput.value),
)

function startEditUsername() {
  usernameInput.value = auth.user?.username ?? ''
  usernameServerError.value = ''
  editingUsername.value = true
}

function onUsernameInput(value: string) {
  usernameInput.value = normalizeUsernameInput(value)
  usernameServerError.value = ''
}

function cancelEditUsername() {
  editingUsername.value = false
  usernameServerError.value = ''
}

async function saveUsername() {
  if (usernameSaving.value || !isValidUsername(usernameInput.value)) return
  usernameSaving.value = true
  usernameServerError.value = ''
  try {
    await usersApi.setUsername(usernameInput.value.trim())
    await auth.fetchMe()
    editingUsername.value = false
    toast.success('Username updated.')
  } catch (e) {
    if (e instanceof ApiError) {
      usernameServerError.value =
        e.status === 409
          ? 'That username is taken.'
          : e.status === 422
            ? 'That username is invalid or reserved.'
            : e.message
    } else {
      usernameServerError.value = 'Failed to update username.'
    }
  } finally {
    usernameSaving.value = false
  }
}

// --- Profile (bio + GitHub URL, v3 S2 / CONTRACTS C3) ---
const BIO_MAX = 500
const bio = ref('')
const githubUrl = ref('')
const profileSaving = ref(false)
const profileError = ref('')
const githubFieldError = ref('')

function syncProfileFields() {
  bio.value = auth.user?.bio ?? ''
  githubUrl.value = auth.user?.github_url ?? ''
}

async function saveProfile() {
  if (profileSaving.value) return
  profileSaving.value = true
  profileError.value = ''
  githubFieldError.value = ''
  try {
    await usersApi.updateProfile({
      // Empty string clears the field server-side.
      bio: bio.value.trim(),
      github_url: githubUrl.value.trim(),
    })
    await auth.fetchMe()
    syncProfileFields()
    toast.success('Profile updated.')
  } catch (e) {
    // The server rejects a bad GitHub host/handle with a 422 + friendly message.
    if (e instanceof ApiError && e.status === 422) {
      githubFieldError.value = e.message || 'Enter a GitHub profile URL or username'
    } else {
      profileError.value = e instanceof Error ? e.message : 'Failed to update profile.'
    }
  } finally {
    profileSaving.value = false
  }
}

// --- Subjects (owned) ---
const subjects = ref<Subject[]>([])
const subjectsLoading = ref(true)
const subjectsError = ref('')
const ownedSubjects = computed(() => subjects.value.filter((s) => s.is_owner))
const showNewSubject = ref(false)

// --- Gemini key ---
const geminiKey = ref('')
const keySaving = ref(false)
const keyRemoving = ref(false)
const keyMessage = ref('')
const keyError = ref('')
const showRemoveKeyConfirm = ref(false)

// --- Gemini key reveal (eye toggle, DECISIONS D5) ---
// The stored key is encrypted with a reversible cipher, so its owner can reveal
// it on demand. We fetch lazily on each reveal and drop the plaintext from page
// state on hide (never held longer than needed). `null` = hidden.
const revealedKey = ref<string | null>(null)
const keyRevealing = ref(false)

async function toggleReveal() {
  if (keyRevealing.value) return
  // Hide: forget the plaintext.
  if (revealedKey.value !== null) {
    revealedKey.value = null
    return
  }
  // Reveal: refetch the plaintext fresh each time.
  keyRevealing.value = true
  keyError.value = ''
  try {
    const res = await usersApi.getGeminiKey()
    if (res.api_key) {
      revealedKey.value = res.api_key
    } else {
      keyError.value = 'This key can no longer be revealed. Please re-enter it.'
    }
  } catch (e) {
    keyError.value = e instanceof Error ? e.message : 'Failed to reveal key.'
  } finally {
    keyRevealing.value = false
  }
}

async function loadSubjects() {
  subjectsLoading.value = true
  subjectsError.value = ''
  try {
    const res = await subjectsApi.list()
    subjects.value = res.subjects
  } catch (e) {
    console.error('Failed to load subjects:', e)
    subjectsError.value =
      e instanceof Error ? e.message : 'Could not load your spaces. Please try again.'
  } finally {
    subjectsLoading.value = false
  }
}

onMounted(async () => {
  // Seed profile fields from whatever is already loaded, then refresh.
  syncProfileFields()
  // Refresh user (in case the key state changed elsewhere) + subjects.
  try {
    await auth.fetchMe()
    syncProfileFields()
  } catch (e) {
    console.error('Failed to refresh profile:', e)
  }
  await loadSubjects()
})

async function saveKey() {
  const key = geminiKey.value.trim()
  if (!key || keySaving.value) return
  keySaving.value = true
  keyMessage.value = ''
  keyError.value = ''
  try {
    await usersApi.setGeminiKey(key)
    await auth.fetchMe()
    geminiKey.value = ''
    revealedKey.value = null
    keyMessage.value = 'Gemini API key saved.'
  } catch (e) {
    keyError.value = e instanceof Error ? e.message : 'Failed to save key.'
  } finally {
    keySaving.value = false
  }
}

async function removeKey() {
  if (keyRemoving.value) return
  keyRemoving.value = true
  keyMessage.value = ''
  keyError.value = ''
  try {
    await usersApi.removeGeminiKey()
    await auth.fetchMe()
    revealedKey.value = null
    showRemoveKeyConfirm.value = false
    keyMessage.value = 'Gemini API key removed.'
  } catch (e) {
    keyError.value = e instanceof Error ? e.message : 'Failed to remove key.'
  } finally {
    keyRemoving.value = false
  }
}

function onSubjectCreated(subject: Subject) {
  subjects.value.push(subject)
  showNewSubject.value = false
}

function onSubjectUpdated(updated: Subject) {
  const idx = subjects.value.findIndex((s) => s.id === updated.id)
  if (idx !== -1) subjects.value.splice(idx, 1, updated)
}

function onSubjectDeleted(subjectId: number) {
  subjects.value = subjects.value.filter((s) => s.id !== subjectId)
}
</script>

<template>
  <div class="mx-auto max-w-3xl animate-fade-in">
    <header class="mb-8">
      <span class="eyebrow mb-3">
        <AppIcon name="settings" class="h-3.5 w-3.5" />
        Settings
      </span>
      <h1 class="font-display text-3xl font-bold tracking-tight text-ink">Account</h1>
      <p class="mt-2 text-ink-muted">Manage your account, public profile, API key, and shared spaces.</p>
    </header>

    <div class="space-y-6">
      <!-- ===================== Account ===================== -->
      <section class="card p-6">
        <h2 class="flex items-center gap-2 text-lg font-semibold text-ink">
          <AppIcon name="user" class="h-5 w-5 text-accent-soft" />
          Account
        </h2>
        <div class="mt-5 flex items-center gap-4">
          <UserAvatar :user="auth.user" size="lg" />
          <div class="min-w-0">
            <div v-if="auth.user?.full_name" class="truncate text-base font-semibold text-ink">
              {{ auth.user.full_name }}
            </div>
            <div class="truncate text-sm text-ink-muted">{{ auth.user?.email }}</div>
          </div>
        </div>

        <!-- Username (URL handle) -->
        <div class="mt-5 border-t border-line pt-5">
          <div class="flex items-center justify-between gap-3">
            <div class="min-w-0">
              <p class="text-sm font-medium text-ink-soft">Username</p>
              <p class="mt-0.5 truncate text-sm text-ink-muted">
                <span v-if="auth.user?.username">@{{ auth.user.username }}</span>
                <span v-else class="italic">Not set — pick a handle for your space URLs.</span>
              </p>
            </div>
            <button
              v-if="!editingUsername"
              type="button"
              class="btn-ghost shrink-0 px-3 py-1.5 text-sm"
              @click="startEditUsername"
            >
              <AppIcon name="edit" class="h-4 w-4" />
              {{ auth.user?.username ? 'Change' : 'Set username' }}
            </button>
          </div>

          <form v-if="editingUsername" class="mt-3 space-y-2.5" @submit.prevent="saveUsername">
            <FormField
              id="profile-username"
              :model-value="usernameInput"
              label="Username"
              icon="user"
              placeholder="ada-lovelace"
              :hint="USERNAME_HINT"
              :error="usernameFieldError"
              autocomplete="username"
              @update:model-value="onUsernameInput"
            />
            <div class="flex items-center gap-2">
              <button
                type="submit"
                class="btn-primary px-4 py-2 text-sm"
                :disabled="usernameSaving || !isValidUsername(usernameInput)"
              >
                <AppIcon v-if="usernameSaving" name="spinner" class="h-4 w-4 animate-spin" />
                <span>{{ usernameSaving ? 'Saving…' : 'Save' }}</span>
              </button>
              <button type="button" class="btn-ghost px-4 py-2 text-sm" @click="cancelEditUsername">
                Cancel
              </button>
            </div>
          </form>
        </div>
      </section>

      <!-- ===================== Public profile ===================== -->
      <section class="card p-6">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h2 class="flex items-center gap-2 text-lg font-semibold text-ink">
              <AppIcon name="globe" class="h-5 w-5 text-accent-soft" />
              Public profile
            </h2>
            <p class="mt-1.5 text-sm text-ink-muted">
              Shown on your public profile at
              <span class="font-mono text-ink-soft">/u/{{ auth.user?.username || '…' }}</span
              >. Never shows your email.
            </p>
          </div>
          <RouterLink
            v-if="auth.user?.username"
            :to="`/u/${auth.user.username}`"
            class="btn-ghost shrink-0 px-3 py-1.5 text-sm"
          >
            View public profile
            <AppIcon name="arrow-right" class="h-4 w-4" />
          </RouterLink>
          <span
            v-else
            class="shrink-0 text-xs text-ink-muted"
            title="Set a username above to get a public profile URL"
          >
            Set a username first
          </span>
        </div>

        <AlertBanner v-if="profileError" :message="profileError" class="mt-4" />

        <form class="mt-4 space-y-4" @submit.prevent="saveProfile">
          <!-- Bio (textarea + 500-char counter) -->
          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <label for="profile-bio" class="block text-sm font-medium text-ink-soft">
                Bio
              </label>
              <span class="text-xs tabular-nums text-ink-muted">{{ bio.length }}/{{ BIO_MAX }}</span>
            </div>
            <textarea
              id="profile-bio"
              v-model="bio"
              :maxlength="BIO_MAX"
              rows="3"
              placeholder="A short line about you — what you study, what you share…"
              class="w-full resize-y rounded-xl2 border border-line bg-surface-soft px-3.5 py-2.5 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none"
            />
          </div>

          <!-- GitHub URL -->
          <FormField
            id="profile-github"
            :model-value="githubUrl"
            label="GitHub"
            icon="external"
            placeholder="your-handle or https://github.com/your-handle"
            hint="Shown on your public profile. A username or a github.com URL."
            :error="githubFieldError"
            autocomplete="url"
            @update:model-value="(v: string) => { githubUrl = v; githubFieldError = '' }"
          />

          <div>
            <button type="submit" class="btn-primary px-4 py-2 text-sm" :disabled="profileSaving">
              <AppIcon v-if="profileSaving" name="spinner" class="h-4 w-4 animate-spin" />
              <span>{{ profileSaving ? 'Saving…' : 'Save profile' }}</span>
            </button>
          </div>
        </form>
      </section>

      <!-- ===================== Gemini key ===================== -->
      <section class="card p-6">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h2 class="flex items-center gap-2 text-lg font-semibold text-ink">
              <AppIcon name="key" class="h-5 w-5 text-accent-soft" />
              Gemini API key
            </h2>
            <p class="mt-1.5 text-sm text-ink-muted">
              Chatting and uploading PDFs <strong class="text-ink-soft">require</strong> your own
              Google Gemini API key. It is encrypted at rest and can be revealed to you here at
              any time.
            </p>
          </div>
          <span
            class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium"
            :class="
              auth.hasGeminiKey
                ? 'border-success/40 bg-success/10 text-success'
                : 'border-line bg-surface text-ink-muted'
            "
          >
            <AppIcon :name="auth.hasGeminiKey ? 'check' : 'alert'" class="h-3.5 w-3.5" />
            {{ auth.hasGeminiKey ? 'Key set' : 'No key' }}
          </span>
        </div>

        <AlertBanner v-if="keyError" :message="keyError" class="mt-4" />
        <AlertBanner v-if="keyMessage" variant="success" :message="keyMessage" class="mt-4" />

        <!-- Current key with a show/hide eye toggle (only when a key is stored).
             Reveal fetches the plaintext lazily; hide drops it from view. -->
        <div v-if="auth.hasGeminiKey" class="mt-4">
          <label for="gemini-key-reveal" class="mb-1.5 block text-sm font-medium text-ink-soft">
            Current key
          </label>
          <div class="relative">
            <AppIcon
              name="key"
              class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
            />
            <input
              id="gemini-key-reveal"
              type="text"
              readonly
              :value="revealedKey !== null ? revealedKey : '••••••••••••••••'"
              :aria-label="revealedKey !== null ? 'Your Gemini API key' : 'Gemini API key (hidden)'"
              class="w-full rounded-xl2 border border-line bg-surface-soft py-2.5 pl-9 pr-11 font-mono text-sm text-ink shadow-soft focus:border-accent focus:outline-none"
            />
            <button
              type="button"
              class="absolute right-2.5 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-md text-ink-muted transition-colors hover:text-ink disabled:opacity-50"
              :aria-label="revealedKey !== null ? 'Hide API key' : 'Reveal API key'"
              :aria-pressed="revealedKey !== null"
              :disabled="keyRevealing"
              @click="toggleReveal"
            >
              <AppIcon
                :name="keyRevealing ? 'spinner' : revealedKey !== null ? 'eye-off' : 'eye'"
                class="h-4 w-4"
                :class="keyRevealing ? 'animate-spin' : ''"
              />
            </button>
          </div>
        </div>

        <form class="mt-4 flex flex-col gap-2.5 sm:flex-row sm:items-center" @submit.prevent="saveKey">
          <div class="relative flex-1">
            <AppIcon
              name="key"
              class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
            />
            <label for="gemini-key-input" class="sr-only">Gemini API key</label>
            <input
              id="gemini-key-input"
              v-model="geminiKey"
              type="password"
              autocomplete="off"
              :placeholder="auth.hasGeminiKey ? 'Enter a new key to replace…' : 'Paste your Gemini API key'"
              class="w-full rounded-xl2 border border-line bg-surface-soft py-2.5 pl-9 pr-3.5 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none"
            />
          </div>
          <button
            type="submit"
            class="btn-primary px-4 py-2.5 text-sm"
            :disabled="keySaving || !geminiKey.trim()"
          >
            <AppIcon v-if="keySaving" name="spinner" class="h-4 w-4 animate-spin" />
            <span>{{ keySaving ? 'Saving…' : 'Save key' }}</span>
          </button>
        </form>

        <button
          v-if="auth.hasGeminiKey"
          type="button"
          class="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-danger transition-opacity hover:opacity-80 disabled:opacity-50"
          :disabled="keyRemoving"
          @click="showRemoveKeyConfirm = true"
        >
          <AppIcon :name="keyRemoving ? 'spinner' : 'trash'" class="h-4 w-4" :class="keyRemoving ? 'animate-spin' : ''" />
          Remove key
        </button>
      </section>

      <!-- ===================== My subjects & sharing ===================== -->
      <section class="card p-6">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h2 class="flex items-center gap-2 text-lg font-semibold text-ink">
              <AppIcon name="users" class="h-5 w-5 text-accent-soft" />
              My spaces &amp; sharing
            </h2>
            <p class="mt-1.5 text-sm text-ink-muted">
              Spaces you own. Add members by email to share access.
            </p>
          </div>
          <button type="button" class="btn-primary shrink-0 px-3.5 py-2 text-sm" @click="showNewSubject = true">
            <AppIcon name="plus" class="h-4 w-4" />
            <span class="hidden sm:inline">New space</span>
          </button>
        </div>

        <div class="mt-5">
          <div v-if="subjectsLoading" class="space-y-2">
            <div v-for="n in 3" :key="n" class="h-14 animate-pulse rounded-xl2 border border-line bg-surface/60" />
          </div>

          <!-- Load failure: visible error + retry (was console.error-only). -->
          <div
            v-else-if="subjectsError"
            class="flex flex-col items-center rounded-xl2 border border-danger/40 bg-danger/10 px-6 py-8 text-center"
          >
            <AppIcon name="alert" class="h-6 w-6 text-danger" />
            <p class="mt-2 text-sm font-medium text-danger">Couldn't load your spaces</p>
            <p class="mt-1 max-w-sm text-xs text-ink-muted">{{ subjectsError }}</p>
            <button type="button" class="btn-ghost mt-4 px-4 py-2 text-sm" @click="loadSubjects">
              <AppIcon name="spinner" class="h-4 w-4" />
              Try again
            </button>
          </div>

          <div
            v-else-if="ownedSubjects.length === 0"
            class="flex flex-col items-center rounded-xl2 border border-dashed border-line px-6 py-10 text-center"
          >
            <span class="grid h-12 w-12 place-items-center rounded-xl border border-line bg-surface-strong text-ink-muted">
              <AppIcon name="book" class="h-6 w-6" />
            </span>
            <p class="mt-3 text-sm font-medium text-ink">You don't own any spaces yet</p>
            <p class="mt-1 max-w-sm text-sm text-ink-muted">
              Create a space to upload materials and share it with classmates.
            </p>
          </div>

          <div v-else class="space-y-2.5">
            <SubjectMembers
              v-for="subject in ownedSubjects"
              :key="subject.id"
              :subject="subject"
              @updated="onSubjectUpdated"
              @deleted="onSubjectDeleted"
            />
          </div>
        </div>
      </section>
    </div>

    <ConfirmModal
      v-if="showRemoveKeyConfirm"
      title="Remove Gemini API key?"
      message="Chat, uploads, and study generation will stop working until you add a key again. You can re-enter it any time."
      confirm-label="Remove key"
      danger
      :loading="keyRemoving"
      :error="keyError"
      @confirm="removeKey"
      @cancel="showRemoveKeyConfirm = false"
    />

    <NewSubjectModal
      v-if="showNewSubject"
      @close="showNewSubject = false"
      @created="onSubjectCreated"
    />
  </div>
</template>
