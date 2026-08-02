<script setup lang="ts">
/**
 * ProviderPicker — choose which AI provider runs THIS request.
 *
 * FORM CHOICE: a two-option segmented control built on native radios, NOT a
 * dropdown. Rationale: there are at most two providers, so a segmented control
 * shows both choices AND which one is the account default at a glance, with no
 * popover / outside-click / portal / focus-restore machinery to get wrong. The
 * native radio group also gives us arrow-key roving, grouping semantics and
 * screen-reader announcements for free — a hand-rolled dropdown would need all
 * of that written (and tested) to hide the very same two options behind a click.
 *
 * MODEL: `modelValue` is a per-request OVERRIDE where `null` means "use my
 * account default". Picking the segment that IS the account default therefore
 * emits `null` — same meaning, and it keeps redundant overrides out of request
 * bodies. Picking the other provider emits that provider id.
 *
 * VISIBILITY: renders nothing at all when the user has fewer than two available
 * providers — there is nothing to choose, so no chrome appears.
 *
 * Tokens only: every color comes from the Paper & Ink CSS variables via Tailwind
 * utilities (DESIGN §12 forbids component-local hex). Small accent text uses
 * `accent-ink`, never raw coral (§10).
 */
import { computed, useId } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { AI_PROVIDER_META } from '@/utils/aiProviders'
import AppIcon from './AppIcon.vue'
import type { AiProvider } from '@/types'

const props = withDefaults(
  defineProps<{
    /** Per-request override; `null` = use the account default. */
    modelValue: AiProvider | null
    /** Visible label above the control. Omit for an sr-only label. */
    label?: string
    /** Lock the control (e.g. while a request is in flight). */
    disabled?: boolean
  }>(),
  { label: undefined, disabled: false },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: AiProvider | null): void
}>()

const auth = useAuthStore()

/** Unique radio-group name so several pickers can coexist on one page. */
const groupName = `provider-picker-${useId()}`

/** Nothing to choose with 0 or 1 providers — the control stays unrendered. */
const visible = computed(() => auth.availableProviders.length > 1)

/** The account default, or the first available provider as a sane stand-in. */
const defaultProvider = computed<AiProvider | null>(
  () => auth.aiProvider ?? auth.availableProviders[0] ?? null,
)

/** Which segment reads as selected (an unset override shows the default). */
const selected = computed<AiProvider | null>(
  () => props.modelValue ?? defaultProvider.value,
)

function choose(provider: AiProvider) {
  if (props.disabled) return
  // Choosing the account default clears the override rather than pinning it.
  emit('update:modelValue', provider === defaultProvider.value ? null : provider)
}
</script>

<template>
  <fieldset v-if="visible" class="min-w-0" :disabled="disabled" data-testid="provider-picker">
    <legend :class="label ? 'mb-1.5 text-xs font-medium text-ink-muted' : 'sr-only'">
      {{ label || 'AI model for this request' }}
    </legend>

    <div
      class="inline-flex items-center gap-0.5 rounded-xl2 border border-line bg-surface p-0.5"
      :class="disabled ? 'opacity-50' : ''"
    >
      <label
        v-for="p in auth.availableProviders"
        :key="p"
        class="relative"
        :title="
          p === defaultProvider
            ? `${AI_PROVIDER_META[p].label} — your account default`
            : `Use ${AI_PROVIDER_META[p].label} for this request`
        "
      >
        <input
          class="peer sr-only"
          type="radio"
          :name="groupName"
          :value="p"
          :checked="selected === p"
          :disabled="disabled"
          @change="choose(p)"
        />
        <span
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-accent peer-focus-visible:ring-offset-1 peer-focus-visible:ring-offset-surface peer-disabled:cursor-not-allowed"
          :class="
            selected === p
              ? 'bg-accent/12 text-accent-ink'
              : 'text-ink-muted hover:bg-surface-hover hover:text-ink'
          "
        >
          <AppIcon :name="AI_PROVIDER_META[p].icon" class="h-3.5 w-3.5 shrink-0" />
          {{ AI_PROVIDER_META[p].label }}
          <!-- Default marker: a glyph + accessible text, never color alone (§10).
               Deliberately NOT a check — a check would read as "selected". -->
          <AppIcon
            v-if="p === defaultProvider"
            name="pin"
            class="h-3 w-3 shrink-0 text-ink-faint"
            data-testid="provider-default-marker"
          />
          <span v-if="p === defaultProvider" class="sr-only">(account default)</span>
        </span>
      </label>
    </div>
  </fieldset>
</template>
