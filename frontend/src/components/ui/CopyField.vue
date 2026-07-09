<script setup lang="ts">
/**
 * CopyField — a readonly value with a copy button (CONTRACTS C6).
 *
 * Used for invite links (Session 1) and any other copy-to-clipboard surface.
 * Prefers the async Clipboard API; falls back to `document.execCommand('copy')`
 * when `navigator.clipboard` is unavailable (e.g. a non-HTTPS LAN origin). Shows
 * a success toast on copy, an error toast if both paths fail.
 */
import { ref } from 'vue'
import { useToast } from '@/composables/useToast'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{ value: string; label?: string }>()
const toast = useToast()
const inputRef = ref<HTMLInputElement | null>(null)

function selectAll() {
  const el = inputRef.value
  if (!el) return
  el.focus()
  el.select()
}

function fallbackCopy(): boolean {
  try {
    selectAll()
    return document.execCommand('copy')
  } catch {
    return false
  }
}

async function copy() {
  let ok = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(props.value)
      ok = true
    }
  } catch {
    ok = false
  }
  if (!ok) ok = fallbackCopy()
  if (ok) toast.success('Copied')
  else toast.error("Couldn't copy — select the text and copy manually")
}
</script>

<template>
  <div>
    <label v-if="label" class="mb-1.5 block text-xs font-medium text-ink-muted">
      {{ label }}
    </label>
    <div class="flex items-stretch gap-2">
      <input
        ref="inputRef"
        :value="value"
        type="text"
        readonly
        class="min-w-0 flex-1 rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink-soft focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
        @focus="selectAll"
      />
      <button type="button" class="btn-ghost shrink-0 px-3 py-2 text-sm" @click="copy">
        <AppIcon name="copy" class="h-4 w-4" />
        <span class="hidden sm:inline">Copy</span>
      </button>
    </div>
  </div>
</template>
