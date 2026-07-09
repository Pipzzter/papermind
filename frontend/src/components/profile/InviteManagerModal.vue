<script setup lang="ts">
/**
 * InviteManagerModal — mint / list / revoke invite links for one owned Space
 * (DECISIONS D3, CONTRACTS C2/C9). Built on <AppModal>; copy fields use the
 * shared <CopyField>; revocation is confirmed via <ConfirmModal>. Outcomes are
 * surfaced with toasts. Owner-only: the parent (SubjectMembers) only renders
 * this for spaces the caller owns.
 */
import { ref, computed, onMounted } from 'vue'
import { invitesApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { Subject, InviteInfo } from '@/types'
import AppModal from '@/components/ui/AppModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import CopyField from '@/components/ui/CopyField.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{ subject: Subject }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const toast = useToast()

const links = ref<InviteInfo[]>([])
const loading = ref(true)

// Create-form state. Expiry mirrors D3: 1 / 7 (default) / 30 days, or Never.
const expiryDays = ref<number | null>(7)
// `<input type="number">` v-model yields a number (or a string for empty/garbage
// input) — hold both and normalize at create time.
const maxUses = ref<string | number>('') // empty = unlimited
const creating = ref(false)

// The id of the just-minted link, so we can highlight its row.
const justCreatedId = ref<number | null>(null)

// Revoke confirmation.
const pendingRevoke = ref<InviteInfo | null>(null)
const revoking = ref(false)

const EXPIRY_OPTIONS: { label: string; value: number | null }[] = [
  { label: '1 day', value: 1 },
  { label: '7 days', value: 7 },
  { label: '30 days', value: 30 },
  { label: 'Never', value: null },
]

const hasLinks = computed(() => links.value.length > 0)

function errorMessage(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return fallback
}

async function load() {
  loading.value = true
  try {
    links.value = await invitesApi.list(props.subject.id)
  } catch (e) {
    toast.error(errorMessage(e, 'Failed to load invite links.'))
  } finally {
    loading.value = false
  }
}

onMounted(load)

async function create() {
  if (creating.value) return
  // Parse the optional max-uses; an empty / non-positive value means unlimited.
  const raw = String(maxUses.value).trim()
  const parsed = raw ? Number.parseInt(raw, 10) : null
  const max_uses = parsed !== null && Number.isFinite(parsed) && parsed > 0 ? parsed : null

  creating.value = true
  try {
    const link = await invitesApi.create(props.subject.id, {
      expires_in_days: expiryDays.value,
      max_uses,
    })
    links.value.unshift(link)
    justCreatedId.value = link.id
    maxUses.value = ''
    toast.success('Invite link created')
  } catch (e) {
    toast.error(errorMessage(e, 'Failed to create invite link.'))
  } finally {
    creating.value = false
  }
}

async function confirmRevoke() {
  const link = pendingRevoke.value
  if (!link || revoking.value) return
  revoking.value = true
  try {
    await invitesApi.revoke(props.subject.id, link.id)
    links.value = links.value.filter((l) => l.id !== link.id)
    if (justCreatedId.value === link.id) justCreatedId.value = null
    pendingRevoke.value = null
    toast.success('Invite link revoked')
  } catch (e) {
    toast.error(errorMessage(e, 'Failed to revoke invite link.'))
  } finally {
    revoking.value = false
  }
}

/** Human date, e.g. "Jul 9, 2026". */
function fmtDate(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

/** Expiry sentence for a link row. */
function expiryLabel(link: InviteInfo): string {
  if (!link.expires_at) return 'Never expires'
  return `Expires ${fmtDate(link.expires_at)}`
}

/** Uses sentence for a link row. */
function usesLabel(link: InviteInfo): string {
  return link.max_uses != null
    ? `${link.use_count} / ${link.max_uses} uses`
    : `${link.use_count} ${link.use_count === 1 ? 'use' : 'uses'}`
}
</script>

<template>
  <AppModal
    title="Invite link"
    :description="`Anyone with this link can join “${subject.name}”.`"
    max-width-class="max-w-lg"
    @close="emit('close')"
  >
    <div class="space-y-5">
      <!-- Create section -->
      <section class="rounded-xl2 border border-line bg-surface-soft/60 p-4">
        <h3 class="mb-3 text-sm font-semibold text-ink">Create invite link</h3>
        <div class="flex flex-wrap items-end gap-3">
          <div class="min-w-[8rem] flex-1">
            <label for="invite-expiry" class="mb-1.5 block text-xs font-medium text-ink-muted">
              Link expires
            </label>
            <select
              id="invite-expiry"
              v-model="expiryDays"
              class="w-full rounded-xl2 border border-line bg-surface px-3 py-2.5 text-sm text-ink transition-colors hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
            >
              <option v-for="opt in EXPIRY_OPTIONS" :key="opt.label" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
          </div>
          <div class="min-w-[8rem] flex-1">
            <label for="invite-max-uses" class="mb-1.5 block text-xs font-medium text-ink-muted">
              Max uses (optional)
            </label>
            <input
              id="invite-max-uses"
              v-model="maxUses"
              type="number"
              min="1"
              inputmode="numeric"
              placeholder="Unlimited"
              class="w-full rounded-xl2 border border-line bg-surface px-3 py-2.5 text-sm text-ink transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
            />
          </div>
          <button
            type="button"
            class="btn-primary shrink-0 px-4 py-2.5 text-sm"
            :disabled="creating"
            @click="create"
          >
            <AppIcon :name="creating ? 'spinner' : 'plus'" class="h-4 w-4" :class="creating ? 'animate-spin' : ''" />
            <span>Create link</span>
          </button>
        </div>
      </section>

      <!-- Active links -->
      <section>
        <h3 class="mb-2 text-sm font-semibold text-ink">Active links</h3>

        <div v-if="loading" class="space-y-2">
          <div class="skeleton h-16 rounded-xl2" />
          <div class="skeleton h-16 rounded-xl2" />
        </div>

        <div
          v-else-if="!hasLinks"
          class="rounded-xl2 border border-dashed border-line px-4 py-8 text-center"
        >
          <div
            class="mx-auto mb-2 grid h-10 w-10 place-items-center rounded-xl2 bg-accent/10 text-accent-ink"
          >
            <AppIcon name="users" class="h-5 w-5" />
          </div>
          <p class="text-sm text-ink-muted">No active invite links.</p>
        </div>

        <ul v-else class="max-h-72 space-y-2.5 overflow-y-auto pr-1">
          <li
            v-for="link in links"
            :key="link.id"
            class="rounded-xl2 border bg-surface p-3 transition-colors"
            :class="
              link.id === justCreatedId
                ? 'border-accent ring-2 ring-accent/25'
                : 'border-line'
            "
          >
            <CopyField :value="link.url" />
            <div class="mt-2 flex items-center justify-between gap-2">
              <p class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-muted">
                <span>{{ expiryLabel(link) }}</span>
                <span aria-hidden="true">·</span>
                <span>{{ usesLabel(link) }}</span>
              </p>
              <button
                type="button"
                class="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-ink-muted transition-colors hover:bg-danger/10 hover:text-danger"
                @click="pendingRevoke = link"
              >
                <AppIcon name="trash" class="h-3.5 w-3.5" />
                Revoke link
              </button>
            </div>
          </li>
        </ul>
      </section>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost px-4 py-2.5 text-sm" @click="emit('close')">
        Done
      </button>
    </template>
  </AppModal>

  <!-- Revoke confirmation -->
  <ConfirmModal
    v-if="pendingRevoke"
    title="Revoke link?"
    message="Anyone who hasn’t joined yet will no longer be able to use this link. People who already joined keep their access."
    confirm-label="Revoke link"
    danger
    :loading="revoking"
    @confirm="confirmRevoke"
    @cancel="pendingRevoke = null"
  />
</template>
