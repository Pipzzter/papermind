<script setup lang="ts">
/**
 * ProviderKeyCard — one AI provider's API-key block on the account page (v4).
 *
 * WHY a component and not repeated markup: the key flow juggles five states that
 * must stay consistent (stored/not, revealed/hidden, saving, removing, and the
 * confirm dialog) plus two banners. Duplicating that per provider is exactly
 * where the copies drift, so the card is rendered once per entry in
 * `AI_PROVIDERS` and knows nothing beyond its `provider` id + the metadata table.
 * Adding a third provider means adding one entry to `utils/aiProviders.ts`.
 *
 * REVEAL (DECISIONS D5): keys are stored under a reversible cipher so their
 * OWNER can read them back. We therefore re-fetch the plaintext on every reveal
 * and drop it from component state on hide — it never sits in page state longer
 * than the user is actually looking at it.
 *
 * ERRORS: the server validates a key against the live provider before storing
 * it, so a 422 carries a human-readable reason. We surface that message
 * VERBATIM instead of inventing our own — only the provider knows why it said no.
 *
 * "Has a key" is read from `auth.availableProviders` rather than a per-provider
 * boolean so this component never needs a `provider === 'gemini' ? … : …` ladder.
 */
import { computed, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { usersApi } from '@/api/services'
import { AI_PROVIDER_META } from '@/utils/aiProviders'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import FormField from '@/components/ui/FormField.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import type { AiProvider } from '@/types'

const props = defineProps<{ provider: AiProvider }>()

const auth = useAuthStore()

const meta = computed(() => AI_PROVIDER_META[props.provider])
/** Providers the server says are usable == providers with a stored key. */
const hasKey = computed(() => auth.availableProviders.includes(props.provider))
/** Removing this key would leave the account with no AI access at all. */
const isOnlyKey = computed(() => hasKey.value && auth.availableProviders.length === 1)

const keyInput = ref('')
const saving = ref(false)
const removing = ref(false)
const message = ref('')
const error = ref('')
const showRemoveConfirm = ref(false)

/** Plaintext key while revealed; `null` = hidden (nothing held in state). */
const revealedKey = ref<string | null>(null)
const revealing = ref(false)

/** Fixed-width stand-in shown until the user asks to see the real key. */
const MASK = '••••••••••••••••'

function clearFeedback() {
  message.value = ''
  error.value = ''
}

async function toggleReveal() {
  if (revealing.value) return
  // Hide: forget the plaintext immediately.
  if (revealedKey.value !== null) {
    revealedKey.value = null
    return
  }
  revealing.value = true
  error.value = ''
  try {
    const res = await usersApi.getAiKey(props.provider)
    if (res.api_key) {
      revealedKey.value = res.api_key
    } else {
      error.value = 'This key can no longer be revealed. Please re-enter it.'
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to reveal key.'
  } finally {
    revealing.value = false
  }
}

async function saveKey() {
  const key = keyInput.value.trim()
  if (!key || saving.value) return
  saving.value = true
  clearFeedback()
  try {
    await usersApi.setAiKey(props.provider, key)
    // Never optimistic: the flags follow the server's view of the account.
    await auth.fetchMe()
    keyInput.value = ''
    revealedKey.value = null
    message.value = `${meta.value.label} API key saved.`
  } catch (e) {
    // A 422 message explains WHY the provider rejected the key — show it as-is.
    error.value = e instanceof Error ? e.message : 'Failed to save key.'
  } finally {
    saving.value = false
  }
}

async function removeKey() {
  if (removing.value) return
  removing.value = true
  clearFeedback()
  try {
    await usersApi.removeAiKey(props.provider)
    await auth.fetchMe()
    revealedKey.value = null
    showRemoveConfirm.value = false
    message.value = `${meta.value.label} API key removed.`
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to remove key.'
  } finally {
    removing.value = false
  }
}
</script>

<template>
  <div
    class="rounded-xl2 border border-line bg-surface p-4"
    :data-testid="`provider-card-${provider}`"
  >
    <div class="flex items-start justify-between gap-3">
      <div class="min-w-0">
        <h3 class="flex items-center gap-2 text-sm font-semibold text-ink">
          <AppIcon :name="meta.icon" class="h-4 w-4 shrink-0 text-accent-soft" />
          {{ meta.label }}
        </h3>
        <p class="mt-1 text-xs text-ink-muted">
          {{ meta.hint }}
          <a
            :href="meta.consoleUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 font-medium text-accent-ink underline underline-offset-2 hover:text-accent"
          >
            Get a key
            <AppIcon name="external" class="h-3 w-3" />
          </a>
        </p>
      </div>

      <!-- Status pill: glyph + text, never color alone (DESIGN §10). -->
      <span
        class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium"
        :class="
          hasKey
            ? 'border-success/40 bg-success/10 text-success'
            : 'border-line bg-surface-soft text-ink-muted'
        "
        :data-testid="`provider-status-${provider}`"
      >
        <AppIcon :name="hasKey ? 'check' : 'alert'" class="h-3.5 w-3.5" />
        {{ hasKey ? 'Key set' : 'No key' }}
      </span>
    </div>

    <AlertBanner v-if="error" :message="error" class="mt-3" />
    <AlertBanner v-if="message" variant="success" :message="message" class="mt-3" />

    <!-- Stored key with a lazy reveal toggle (only once a key exists). -->
    <div v-if="hasKey" class="mt-3">
      <FormField
        :id="`ai-key-${provider}-current`"
        :model-value="revealedKey !== null ? revealedKey : MASK"
        label="Current key"
        icon="key"
        readonly
        mono
        :aria-label="
          revealedKey !== null
            ? `Your ${meta.label} API key`
            : `${meta.label} API key (hidden)`
        "
      >
        <template #trailing>
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-muted transition-colors hover:text-ink disabled:opacity-50"
            :aria-label="
              revealedKey !== null
                ? `Hide ${meta.label} API key`
                : `Reveal ${meta.label} API key`
            "
            :aria-pressed="revealedKey !== null"
            :disabled="revealing"
            :data-testid="`provider-reveal-${provider}`"
            @click="toggleReveal"
          >
            <AppIcon
              :name="revealing ? 'spinner' : revealedKey !== null ? 'eye-off' : 'eye'"
              class="h-4 w-4"
              :class="revealing ? 'animate-spin' : ''"
            />
          </button>
        </template>
      </FormField>
    </div>

    <form class="mt-3 flex flex-col gap-2.5 sm:flex-row sm:items-start" @submit.prevent="saveKey">
      <div class="min-w-0 flex-1">
        <FormField
          :id="`ai-key-${provider}`"
          v-model="keyInput"
          :label="hasKey ? 'Replace key' : 'API key'"
          type="password"
          icon="key"
          autocomplete="off"
          :disabled="saving"
          :placeholder="hasKey ? 'Enter a new key to replace…' : meta.placeholder"
        />
      </div>
      <button
        type="submit"
        class="btn-primary shrink-0 px-4 py-2.5 text-sm sm:mt-[1.6875rem]"
        :disabled="saving || !keyInput.trim()"
        :data-testid="`provider-save-${provider}`"
      >
        <AppIcon v-if="saving" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ saving ? 'Saving…' : 'Save key' }}</span>
      </button>
    </form>

    <button
      v-if="hasKey"
      type="button"
      class="mt-2.5 inline-flex items-center gap-1.5 text-sm font-medium text-danger transition-opacity hover:opacity-80 disabled:opacity-50"
      :disabled="removing"
      :data-testid="`provider-remove-${provider}`"
      @click="showRemoveConfirm = true"
    >
      <AppIcon
        :name="removing ? 'spinner' : 'trash'"
        class="h-4 w-4"
        :class="removing ? 'animate-spin' : ''"
      />
      Remove key
    </button>

    <ConfirmModal
      v-if="showRemoveConfirm"
      :title="`Remove ${meta.label} API key?`"
      :message="
        isOnlyKey
          ? 'Chat, uploads, and study generation will stop working until you add a key again. You can re-enter it any time.'
          : `Requests will use your other provider instead. You can re-enter the ${meta.label} key any time.`
      "
      confirm-label="Remove key"
      danger
      :loading="removing"
      :error="error"
      @confirm="removeKey"
      @cancel="showRemoveConfirm = false"
    />
  </div>
</template>
