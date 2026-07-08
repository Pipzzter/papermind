<script setup lang="ts">
/**
 * Modal dialog to create a new Space (Subject). Auto-suggests a URL slug from
 * the name (until the user edits the slug manually) and includes a "publish to
 * community" toggle — open to every user since the v2 pivot (DECISIONS D2).
 *
 * Inputs are validated client-side against the same caps the backend enforces
 * (CONTRACTS C4: name ≤200, slug lowercase/digits/dashes ≤200, description
 * ≤2000) so over-long/mis-formatted values get a friendly inline message via
 * FormField's `error` prop instead of a raw 422.
 */
import { ref, computed, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'
import AppModal from '@/components/ui/AppModal.vue'

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'created', subject: Subject): void
}>()

// Validation caps — mirror backend app/schemas/subject.py (CONTRACTS C4).
const NAME_MAX = 200
const SLUG_MAX = 200
const DESC_MAX = 2000
const SLUG_RE = /^[a-z0-9-]+$/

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

const nameError = computed(() =>
  name.value.trim().length > NAME_MAX
    ? `Name must be ${NAME_MAX} characters or fewer.`
    : '',
)
const slugError = computed(() => {
  const v = slug.value.trim()
  if (!v) return ''
  if (v.length > SLUG_MAX) return `Slug must be ${SLUG_MAX} characters or fewer.`
  if (!SLUG_RE.test(v)) return 'Use lowercase letters, numbers and dashes only.'
  return ''
})
const descriptionError = computed(() =>
  description.value.length > DESC_MAX
    ? `Description must be ${DESC_MAX} characters or fewer.`
    : '',
)
const hasFieldErrors = computed(
  () => !!nameError.value || !!slugError.value || !!descriptionError.value,
)
const canSubmit = computed(
  () => !!name.value.trim() && !!slug.value.trim() && !hasFieldErrors.value,
)

async function onSubmit() {
  if (submitting.value) return
  error.value = ''
  if (!name.value.trim() || !slug.value.trim()) {
    error.value = 'Name and slug are required.'
    return
  }
  if (hasFieldErrors.value) return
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
    if (e instanceof ApiError) {
      error.value =
        e.status === 422
          ? 'Please check the space name and slug, then try again.'
          : e.message
    } else {
      error.value = e instanceof Error ? e.message : 'Failed to create space.'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AppModal
    title="New space"
    description="Create a space to organise your materials and chat with them."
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
        :error="nameError"
      />

      <FormField
        id="subject-slug"
        :model-value="slug"
        label="URL slug"
        placeholder="linear-algebra"
        hint="Used in the address bar. Auto-filled from the name."
        required
        :error="slugError"
        @update:model-value="onSlugInput"
      />

      <FormField
        id="subject-description"
        v-model="description"
        label="Description"
        placeholder="Optional short description"
        :error="descriptionError"
      />

      <!-- Publish toggle — open to every user (DECISIONS D2). -->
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
            Publish to the community
          </span>
          <span class="mt-0.5 block text-xs text-ink-muted">
            Anyone can discover and add a public space. Leave off to keep it private and shared only
            with members you add — you can publish it later from your library.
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
        :disabled="submitting || !canSubmit"
        @click="onSubmit"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ submitting ? 'Creating…' : 'Create space' }}</span>
      </button>
    </template>
  </AppModal>
</template>
