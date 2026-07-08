<script setup lang="ts">
/**
 * Edit an owned subject: rename, edit description, and (admins only) toggle
 * public visibility. Uses the generic subjectsApi.update. Emits `updated` with
 * the new Subject so the parent can refresh its list. Deletion lives in a
 * separate destructive confirm (SubjectDeleteModal) launched from here.
 */
import { ref } from 'vue'
import { subjectsApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'
import type { Subject } from '@/types'
import AppModal from '@/components/ui/AppModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'

const props = defineProps<{ subject: Subject }>()

const emit = defineEmits<{
  (e: 'updated', subject: Subject): void
  (e: 'close'): void
  /** Ask the parent to open the destructive delete confirm for this subject. */
  (e: 'request-delete'): void
}>()

const auth = useAuthStore()

const name = ref(props.subject.name)
const description = ref(props.subject.description ?? '')
const isGlobal = ref(props.subject.is_global)

const saving = ref(false)
const error = ref('')

async function onSave() {
  if (saving.value) return
  const trimmed = name.value.trim()
  if (!trimmed) {
    error.value = 'Name is required.'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const body: { name?: string; description?: string; is_global?: boolean } = {}
    if (trimmed !== props.subject.name) body.name = trimmed
    if (description.value.trim() !== (props.subject.description ?? ''))
      body.description = description.value.trim()
    // Only admins may change visibility; include it only when it actually changed.
    if (auth.isAdmin && isGlobal.value !== props.subject.is_global)
      body.is_global = isGlobal.value

    if (Object.keys(body).length === 0) {
      emit('close') // nothing changed
      return
    }
    const updated = await subjectsApi.update(props.subject.id, body)
    emit('updated', updated)
  } catch (e) {
    error.value =
      e instanceof ApiError && e.status === 403
        ? 'You do not have permission to make this change.'
        : e instanceof Error
          ? e.message
          : 'Failed to save changes.'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AppModal
    title="Subject settings"
    :description="`Edit “${subject.name}”.`"
    :persistent="saving"
    :hide-close="saving"
    @close="emit('close')"
  >
    <form class="space-y-4" @submit.prevent="onSave">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="subject-edit-name"
        v-model="name"
        label="Name"
        icon="book"
        placeholder="Subject name"
        required
      />
      <FormField
        id="subject-edit-description"
        v-model="description"
        label="Description"
        placeholder="Optional short description"
      />

      <!-- Publish toggle — admins only (only admins may set is_global). -->
      <label
        v-if="auth.isAdmin"
        class="flex cursor-pointer items-start gap-3 rounded-xl2 border border-line bg-surface-soft/60 px-3.5 py-3 transition-colors hover:border-line-strong"
      >
        <input v-model="isGlobal" type="checkbox" class="sr-only" :disabled="saving" />
        <span
          class="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md border transition-colors"
          :class="isGlobal ? 'border-accent accent-gradient text-white' : 'border-line bg-surface'"
        >
          <AppIcon v-if="isGlobal" name="check" class="h-3.5 w-3.5" />
        </span>
        <span class="min-w-0">
          <span class="flex items-center gap-1.5 text-sm font-medium text-ink">
            <AppIcon name="globe" class="h-4 w-4 text-accent-soft" />
            Public to everyone
          </span>
          <span class="mt-0.5 block text-xs text-ink-muted">
            When on, this subject is discoverable by all users in the community library.
          </span>
        </span>
      </label>

      <button type="submit" class="hidden" aria-hidden="true" tabindex="-1" />
    </form>

    <!-- Danger zone: delete the whole subject -->
    <div class="mt-5 rounded-xl2 border border-danger/30 bg-danger/5 p-3.5">
      <div class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="flex items-center gap-1.5 text-sm font-semibold text-danger">
            <AppIcon name="alert" class="h-4 w-4" />
            Delete subject
          </p>
          <p class="mt-0.5 text-xs text-ink-muted">
            Permanently removes this subject and all its documents and chats.
          </p>
        </div>
        <button
          type="button"
          class="btn-ghost shrink-0 px-3 py-2 text-sm !text-danger"
          :disabled="saving"
          @click="emit('request-delete')"
        >
          <AppIcon name="trash" class="h-4 w-4" />
          Delete
        </button>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost px-4 py-2.5 text-sm" :disabled="saving" @click="emit('close')">
        Cancel
      </button>
      <button type="button" class="btn-primary px-4 py-2.5 text-sm" :disabled="saving" @click="onSave">
        <AppIcon v-if="saving" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ saving ? 'Saving…' : 'Save changes' }}</span>
      </button>
    </template>
  </AppModal>
</template>
