<script setup lang="ts">
/**
 * Modal dialog to create a new subject. Auto-suggests a URL slug from the name
 * (until the user edits the slug manually) and includes an "is_global" toggle.
 */
import { ref, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'created', subject: Subject): void
}>()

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
  <div
    class="fixed inset-0 z-50 flex items-center justify-center p-4"
    role="dialog"
    aria-modal="true"
    aria-labelledby="new-subject-title"
  >
    <!-- Backdrop -->
    <div
      class="absolute inset-0 bg-canvas/80 backdrop-blur-sm animate-fade-in"
      @click="emit('close')"
    />

    <!-- Dialog -->
    <div class="card relative w-full max-w-lg animate-fade-up p-6 sm:p-7">
      <div class="mb-5 flex items-start justify-between gap-4">
        <div>
          <h2 id="new-subject-title" class="text-lg font-semibold text-ink">New subject</h2>
          <p class="mt-1 text-sm text-ink-muted">Create a subject to organise your materials.</p>
        </div>
        <button
          type="button"
          class="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          aria-label="Close"
          @click="emit('close')"
        >
          <AppIcon name="close" class="h-4 w-4" />
        </button>
      </div>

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

        <!-- is_global toggle -->
        <label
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

        <div class="flex justify-end gap-2.5 pt-1">
          <button type="button" class="btn-ghost px-4 py-2.5 text-sm" @click="emit('close')">
            Cancel
          </button>
          <button
            type="submit"
            class="btn-primary px-4 py-2.5 text-sm"
            :disabled="submitting || !name.trim() || !slug.trim()"
          >
            <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
            <span>{{ submitting ? 'Creating…' : 'Create subject' }}</span>
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
