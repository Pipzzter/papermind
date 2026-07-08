<script setup lang="ts">
/**
 * Modal dialog to create a new subject. Auto-suggests a URL slug from the name
 * (until the user edits the slug manually) and includes an "is_global" toggle.
 */
import { ref, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'
import AppModal from '@/components/ui/AppModal.vue'

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'created', subject: Subject): void
}>()

const auth = useAuthStore()

const name = ref('')
const slug = ref('')
const slugEdited = ref(false)
const description = ref('')
const isGlobal = ref(false)

const submitting = ref(false)
const error = ref('')

function slugify(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
}

// Keep slug in sync with name until the user types a custom slug.
watch(name, (value) => {
  if (!slugEdited.value) slug.value = slugify(value)
})

function onSlugInput(value: string) {
  slugEdited.value = true
  slug.value = slugify(value)
}

async function onSubmit() {
  if (submitting.value) return
  error.value = ''
  if (!name.value.trim() || !slug.value.trim()) {
    error.value = 'Name and slug are required.'
    return
  }
  submitting.value = true
  try {
    const subject = await subjectsApi.create({
      name: name.value.trim(),
      slug: slug.value.trim(),
      description: description.value.trim() || undefined,
      is_global: isGlobal.value,
    })
    emit('created', subject)
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to create subject.'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AppModal
    title="New subject"
    description="Create a subject to organise your materials."
    @close="emit('close')"
  >
    <form class="space-y-4" @submit.prevent="onSubmit">
      <AlertBanner v-if="error" :message="error" />

      <FormField
        id="subject-name"
        v-model="name"
        label="Name"
        placeholder="e.g. Linear Algebra"
        icon="book"
        required
      />

      <FormField
        id="subject-slug"
        :model-value="slug"
        label="URL slug"
        placeholder="linear-algebra"
        hint="Used in the address bar. Auto-filled from the name."
        required
        @update:model-value="onSlugInput"
      />

      <FormField
        id="subject-description"
        v-model="description"
        label="Description"
        placeholder="Optional short description"
      />

      <!-- is_global toggle — admins only (only admins may publish globally). -->
      <label
        v-if="auth.isAdmin"
        class="flex cursor-pointer items-start gap-3 rounded-xl2 border border-line bg-surface-soft/60 px-3.5 py-3 transition-colors hover:border-line-strong"
      >
        <input v-model="isGlobal" type="checkbox" class="sr-only" />
        <span
          class="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md border transition-colors"
          :class="isGlobal ? 'border-accent accent-gradient text-white' : 'border-line bg-surface'"
        >
          <AppIcon v-if="isGlobal" name="check" class="h-3.5 w-3.5" />
        </span>
        <span class="min-w-0">
          <span class="flex items-center gap-1.5 text-sm font-medium text-ink">
            <AppIcon name="globe" class="h-4 w-4 text-accent-soft" />
            Make visible to everyone
          </span>
          <span class="mt-0.5 block text-xs text-ink-muted">
            Global subjects appear for all users. Leave off to keep it private and shared only
            with members you add.
          </span>
        </span>
      </label>

      <!-- Submit lives in a hidden button so Enter submits; visible actions are in the footer. -->
      <button type="submit" class="hidden" aria-hidden="true" tabindex="-1" />
    </form>

    <template #footer>
      <button type="button" class="btn-ghost px-4 py-2.5 text-sm" @click="emit('close')">
        Cancel
      </button>
      <button
        type="button"
        class="btn-primary px-4 py-2.5 text-sm"
        :disabled="submitting || !name.trim() || !slug.trim()"
        @click="onSubmit"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Creating…' : 'Create subject' }}</span>
      </button>
    </template>
  </AppModal>
</template>
