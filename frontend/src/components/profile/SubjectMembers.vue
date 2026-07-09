<script setup lang="ts">
/**
 * Member management for a single owned subject: list members, add by email,
 * remove. Lazily loads members the first time it's expanded.
 */
import { ref } from 'vue'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { Subject, UserSummary } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import SubjectSettingsModal from './SubjectSettingsModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import InviteManagerModal from './InviteManagerModal.vue'

const props = defineProps<{ subject: Subject }>()

const emit = defineEmits<{
  /** The subject was edited (name/description/visibility). */
  (e: 'updated', subject: Subject): void
  /** The subject was deleted — the parent should drop it from its list. */
  (e: 'deleted', subjectId: number): void
}>()

const expanded = ref(false)
const loaded = ref(false)
const loading = ref(false)
const members = ref<UserSummary[]>([])

const newEmail = ref('')
const adding = ref(false)
const error = ref('')
const removingId = ref<number | null>(null)
const pendingRemove = ref<UserSummary | null>(null)

// --- Invite links (owner-minted shareable join links) ---
const showInvites = ref(false)

// --- Subject settings (edit) + delete (type-to-confirm) ---
const showSettings = ref(false)
const showDelete = ref(false)
const deleting = ref(false)
const deleteError = ref('')

function onUpdated(subject: Subject) {
  showSettings.value = false
  emit('updated', subject)
}

async function confirmDelete() {
  if (deleting.value) return
  deleting.value = true
  deleteError.value = ''
  try {
    await subjectsApi.delete(props.subject.id)
    showDelete.value = false
    showSettings.value = false
    emit('deleted', props.subject.id)
  } catch (e) {
    deleteError.value =
      e instanceof ApiError && e.status === 403
        ? 'You do not have permission to delete this space.'
        : e instanceof Error
          ? e.message
          : 'Failed to delete space.'
  } finally {
    deleting.value = false
  }
}

async function loadMembers() {
  loading.value = true
  error.value = ''
  try {
    members.value = await subjectsApi.listMembers(props.subject.id)
    loaded.value = true
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to load members.'
  } finally {
    loading.value = false
  }
}

async function toggle() {
  expanded.value = !expanded.value
  if (expanded.value && !loaded.value) {
    await loadMembers()
  }
}

async function addMember() {
  const email = newEmail.value.trim()
  if (!email || adding.value) return
  adding.value = true
  error.value = ''
  try {
    const member = await subjectsApi.addMember(props.subject.id, email)
    // Avoid duplicates if the backend returns an already-present member.
    if (!members.value.some((m) => m.id === member.id)) {
      members.value.push(member)
      // Keep the header count in sync (was stale until a full reload).
      emit('updated', { ...props.subject, member_count: props.subject.member_count + 1 })
    }
    newEmail.value = ''
  } catch (e) {
    if (e instanceof ApiError) {
      error.value =
        e.status === 404
          ? 'No user found with that email.'
          : e.status === 409
            ? 'That user is already a member.'
            : e.message
    } else {
      error.value = 'Failed to add member.'
    }
  } finally {
    adding.value = false
  }
}

function askRemoveMember(member: UserSummary) {
  pendingRemove.value = member
}

async function confirmRemoveMember() {
  const member = pendingRemove.value
  if (!member || removingId.value !== null) return
  removingId.value = member.id
  error.value = ''
  try {
    await subjectsApi.removeMember(props.subject.id, member.id)
    members.value = members.value.filter((m) => m.id !== member.id)
    // Keep the header count in sync (was stale until a full reload).
    emit('updated', {
      ...props.subject,
      member_count: Math.max(0, props.subject.member_count - 1),
    })
    pendingRemove.value = null
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to remove member.'
  } finally {
    removingId.value = null
  }
}
</script>

<template>
  <div class="rounded-xl2 border border-line bg-surface-soft/60">
    <!-- Header / toggle + settings -->
    <div class="flex w-full items-center gap-1 px-2 py-2">
      <button
        type="button"
        class="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-soft"
        :aria-expanded="expanded"
        @click="toggle"
      >
        <span
          class="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-strong text-accent-soft"
        >
          <AppIcon name="book" class="h-4 w-4" />
        </span>
        <span class="min-w-0 flex-1">
          <span class="block truncate text-sm font-medium text-ink">{{ subject.name }}</span>
          <span class="mt-0.5 flex items-center gap-2 text-xs text-ink-muted">
            <span class="inline-flex items-center gap-1">
              <AppIcon name="users" class="h-3.5 w-3.5" />
              {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
            </span>
            <span
              v-if="subject.is_global"
              class="inline-flex items-center gap-1 rounded-full border border-line bg-surface px-1.5 py-0.5 text-[0.7rem] text-ink-muted"
            >
              <AppIcon name="globe" class="h-3 w-3" />
              Public
            </span>
          </span>
        </span>
        <AppIcon
          name="chevron-right"
          class="h-4 w-4 shrink-0 text-ink-muted transition-transform"
          :class="expanded ? 'rotate-90' : ''"
        />
      </button>
      <button
        type="button"
        class="inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
        title="Invite link"
        :aria-label="`Create an invite link for ${subject.name}`"
        @click="showInvites = true"
      >
        <!-- Chain-link glyph (no shared icon exists for this yet). -->
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.75"
          stroke-linecap="round"
          stroke-linejoin="round"
          class="h-4 w-4"
          aria-hidden="true"
        >
          <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
          <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
        </svg>
        <span class="hidden sm:inline">Invite link</span>
      </button>
      <button
        type="button"
        class="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
        title="Space settings"
        :aria-label="`Settings for ${subject.name}`"
        @click="showSettings = true"
      >
        <AppIcon name="settings" class="h-4 w-4" />
      </button>
    </div>

    <!-- Body -->
    <div v-if="expanded" class="border-t border-line px-4 py-4">
      <AlertBanner v-if="error" :message="error" class="mb-3" />

      <!-- Add member -->
      <form class="mb-4 flex items-center gap-2" @submit.prevent="addMember">
        <div class="relative flex-1">
          <AppIcon
            name="mail"
            class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
          />
          <input
            v-model="newEmail"
            type="email"
            :aria-label="`Add a member to ${subject.name} by email`"
            placeholder="Add member by email…"
            :disabled="adding"
            class="w-full rounded-xl border border-line bg-surface py-2 pl-9 pr-3 text-sm text-ink transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none disabled:opacity-50"
          />
        </div>
        <button
          type="submit"
          class="btn-primary shrink-0 px-3 py-2 text-sm"
          :disabled="adding || !newEmail.trim()"
        >
          <AppIcon :name="adding ? 'spinner' : 'plus'" class="h-4 w-4" :class="adding ? 'animate-spin' : ''" />
          <span class="hidden sm:inline">Add</span>
        </button>
      </form>

      <!-- Member list -->
      <div v-if="loading" class="py-2 text-sm text-ink-muted">Loading members…</div>
      <div v-else-if="members.length === 0" class="py-2 text-sm text-ink-muted">
        No members yet. Add someone by email to share this space.
      </div>
      <ul v-else class="space-y-1.5">
        <li
          v-for="member in members"
          :key="member.id"
          class="flex items-center gap-3 rounded-lg border border-line bg-surface px-3 py-2"
        >
          <span
            class="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-surface-strong text-xs font-semibold uppercase text-ink-soft"
          >
            {{ (member.full_name || member.email).charAt(0) }}
          </span>
          <span class="min-w-0 flex-1">
            <span v-if="member.full_name" class="block truncate text-sm text-ink">{{
              member.full_name
            }}</span>
            <span class="block truncate text-xs text-ink-muted">{{ member.email }}</span>
          </span>
          <button
            type="button"
            class="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-ink-muted transition-colors hover:bg-danger/10 hover:text-danger disabled:opacity-40"
            :disabled="removingId === member.id"
            :aria-label="`Remove ${member.email}`"
            @click="askRemoveMember(member)"
          >
            <AppIcon
              :name="removingId === member.id ? 'spinner' : 'trash'"
              class="h-4 w-4"
              :class="removingId === member.id ? 'animate-spin' : ''"
            />
          </button>
        </li>
      </ul>
    </div>

    <!-- Invite-link manager (create / list / revoke shareable join links) -->
    <InviteManagerModal
      v-if="showInvites"
      :subject="subject"
      @close="showInvites = false"
    />

    <!-- Subject settings (rename / description / publish + delete launcher) -->
    <SubjectSettingsModal
      v-if="showSettings"
      :subject="subject"
      @updated="onUpdated"
      @request-delete="showDelete = true"
      @close="showSettings = false"
    />

    <!-- Destructive delete: type the subject name to confirm -->
    <ConfirmModal
      v-if="showDelete"
      :title="`Delete “${subject.name}”?`"
      message="This permanently deletes the space and every document, folder and chat inside it. This cannot be undone."
      :confirm-phrase="subject.name"
      confirm-label="Delete space"
      danger
      :loading="deleting"
      :error="deleteError"
      @confirm="confirmDelete"
      @cancel="showDelete = false"
    />

    <!-- Remove-member confirmation -->
    <ConfirmModal
      v-if="pendingRemove"
      :title="`Remove ${pendingRemove.full_name || pendingRemove.email}?`"
      message="They will lose access to this space. You can add them again later."
      confirm-label="Remove"
      danger
      :loading="removingId !== null"
      @confirm="confirmRemoveMember"
      @cancel="pendingRemove = null"
    />
  </div>
</template>
