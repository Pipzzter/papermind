<script setup lang="ts">
/**
 * ProfileSettingsPage — the account page, at `/settings` (refactor v4, plan 04).
 *
 * Renamed from `ProfilePage.vue`: `/profile` now redirects here and `/` is the
 * profile HOME (identity + my spaces). The page itself is unchanged apart from
 * wording — it is reached from Home's "Profile settings" button, and its
 * owner-side member/invite manager is titled "Sharing & members" so it doesn't
 * read as a second copy of Home's space list.
 */
import { ref, onMounted, computed } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { subjectsApi, usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { AiProvider, Subject } from '@/types'
import { AI_PROVIDERS, AI_PROVIDER_META, providerLabel } from '@/utils/aiProviders'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import SubjectMembers from '@/components/profile/SubjectMembers.vue'
import ProviderKeyCard from '@/components/profile/ProviderKeyCard.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'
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

// --- AI providers (v4) ---
// Per-provider key management lives in <ProviderKeyCard> (one per AI_PROVIDERS
// entry) so this page only owns the account-wide DEFAULT choice.
const providerSaving = ref<AiProvider | null>(null)
const providerError = ref('')

/** The default only means something once at least one key is stored. */
const canChooseDefault = computed(() => auth.availableProviders.length > 0)
/** Falls back to the sole available provider so a radio is always selected. */
const defaultProvider = computed<AiProvider | null>(
  () => auth.aiProvider ?? auth.availableProviders[0] ?? null,
)

async function chooseDefaultProvider(provider: AiProvider) {
  if (providerSaving.value || provider === defaultProvider.value) return
  providerSaving.value = provider
  providerError.value = ''
  try {
    await auth.setAiProvider(provider)
    toast.success(`${providerLabel(provider)} is now your default model.`)
  } catch (e) {
    providerError.value =
      e instanceof Error ? e.message : 'Failed to change the default model.'
  } finally {
    providerSaving.value = null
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
      <RouterLink
        to="/"
        class="eyebrow mb-3 rounded transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
      >
        <AppIcon name="arrow-left" class="h-3.5 w-3.5" />
        Back to home
      </RouterLink>
      <!-- Same h1 scale as Home's identity card and Discover (plan 08 §3). -->
      <h1 class="font-display text-2xl font-bold tracking-tight text-ink sm:text-3xl">
        Profile settings
      </h1>
      <p class="mt-1.5 text-sm text-ink-muted">
        Manage your account, public profile, AI keys, and space sharing.
      </p>
    </header>

    <div class="space-y-6">
      <!-- ===================== Account ===================== -->
      <section class="card p-6">
        <h2 class="flex items-center gap-2 font-display text-lg font-semibold text-ink">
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
            <h2 class="flex items-center gap-2 font-display text-lg font-semibold text-ink">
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
            View as public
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

      <!-- ===================== AI providers ===================== -->
      <section class="card p-6">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h2 class="flex items-center gap-2 font-display text-lg font-semibold text-ink">
              <AppIcon name="key" class="h-5 w-5 text-accent-soft" />
              AI providers
            </h2>
            <p class="mt-1.5 text-sm text-ink-muted">
              Chatting, uploading and study generation
              <strong class="text-ink-soft">require</strong> your own AI API key. Bring a key
              from any provider below — keys are encrypted at rest and can be revealed to you
              here at any time.
            </p>
          </div>
          <span
            class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium"
            :class="
              auth.hasAnyAiKey
                ? 'border-success/40 bg-success/10 text-success'
                : 'border-line bg-surface text-ink-muted'
            "
          >
            <AppIcon :name="auth.hasAnyAiKey ? 'check' : 'alert'" class="h-3.5 w-3.5" />
            {{ auth.hasAnyAiKey ? 'Ready' : 'No key yet' }}
          </span>
        </div>

        <!-- Default model. Only meaningful once a key exists; a radio group
             (not the per-request ProviderPicker) because this writes the
             ACCOUNT default rather than a one-off override. -->
        <div class="mt-5 rounded-xl2 border border-line bg-surface-soft/50 p-4">
          <p class="text-sm font-medium text-ink-soft">Default model</p>

          <template v-if="canChooseDefault">
            <p class="mt-0.5 text-xs text-ink-muted">
              Used whenever a request doesn't pick a model itself.
            </p>
            <AlertBanner v-if="providerError" :message="providerError" class="mt-3" />
            <fieldset class="mt-3" data-testid="default-provider">
              <legend class="sr-only">Default AI model</legend>
              <div class="flex flex-wrap gap-2">
                <label
                  v-for="p in auth.availableProviders"
                  :key="p"
                  class="relative"
                >
                  <input
                    class="peer sr-only"
                    type="radio"
                    name="default-ai-provider"
                    :value="p"
                    :checked="defaultProvider === p"
                    :disabled="providerSaving !== null"
                    :data-testid="`default-provider-${p}`"
                    @change="chooseDefaultProvider(p)"
                  />
                  <span
                    class="inline-flex cursor-pointer items-center gap-2 rounded-xl2 border px-3 py-2 text-sm font-medium transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-accent peer-focus-visible:ring-offset-1 peer-focus-visible:ring-offset-surface peer-disabled:cursor-not-allowed peer-disabled:opacity-60"
                    :class="
                      defaultProvider === p
                        ? 'border-accent bg-accent/12 text-accent-ink'
                        : 'border-line bg-surface text-ink-soft hover:border-line-strong hover:text-ink'
                    "
                  >
                    <AppIcon
                      v-if="providerSaving === p"
                      name="spinner"
                      class="h-4 w-4 shrink-0 animate-spin"
                    />
                    <AppIcon
                      v-else
                      :name="AI_PROVIDER_META[p].icon"
                      class="h-4 w-4 shrink-0"
                    />
                    {{ AI_PROVIDER_META[p].label }}
                    <AppIcon
                      v-if="defaultProvider === p"
                      name="check"
                      class="h-3.5 w-3.5 shrink-0"
                    />
                  </span>
                </label>
              </div>
            </fieldset>
            <p v-if="auth.availableProviders.length === 1" class="mt-2.5 text-xs text-ink-muted">
              Add a second key below to switch models per chat, upload or study set.
            </p>
          </template>

          <p v-else class="mt-0.5 text-xs text-ink-muted" data-testid="default-provider-empty">
            Add a key below and it becomes your default automatically.
          </p>
        </div>

        <!-- One card per provider — same behaviour, zero duplicated logic. -->
        <div class="mt-4 space-y-3">
          <ProviderKeyCard v-for="p in AI_PROVIDERS" :key="p" :provider="p" />
        </div>
      </section>

      <!-- ================== Sharing & members ==================
           NOT a second copy of the Home space list: this is the member/invite
           manager for the spaces you OWN. Titled accordingly so it doesn't read
           as a duplicate of "My spaces" on `/`. -->
      <section class="card p-6">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h2 class="flex items-center gap-2 font-display text-lg font-semibold text-ink">
              <AppIcon name="users" class="h-5 w-5 text-accent-soft" />
              Sharing &amp; members
            </h2>
            <p class="mt-1.5 text-sm text-ink-muted">
              Manage who can access the spaces you own. Add members by email or share an invite
              link. Browse all your spaces on
              <RouterLink to="/" class="text-accent-ink underline-offset-2 hover:underline">
                Home</RouterLink>.
            </p>
          </div>
          <button type="button" class="btn-primary shrink-0 px-3.5 py-2 text-sm" @click="showNewSubject = true">
            <AppIcon name="plus" class="h-4 w-4" />
            <span class="hidden sm:inline">New space</span>
          </button>
        </div>

        <div class="mt-5">
          <div v-if="subjectsLoading" class="space-y-2">
            <div v-for="n in 3" :key="n" class="skeleton h-14 rounded-xl2" />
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

    <NewSubjectModal
      v-if="showNewSubject"
      @close="showNewSubject = false"
      @created="onSubjectCreated"
    />
  </div>
</template>
