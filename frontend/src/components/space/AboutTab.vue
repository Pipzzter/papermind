<script setup lang="ts">
/**
 * AboutTab — the "About" pane of the Space page (PRODUCT §4.8): description,
 * owner, counts, created date, and a plain-language visibility explanation.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import { formatDate } from './time'
import type { Subject } from '@/types'

const props = defineProps<{ subject: Subject }>()

const created = computed(() => formatDate(props.subject.created_at))
</script>

<template>
  <div class="scroll-thin h-full overflow-y-auto px-4 py-4">
    <div class="mx-auto max-w-xl space-y-5">
      <!-- Description -->
      <section>
        <h3 class="text-xs font-semibold uppercase tracking-wide text-ink-muted">About</h3>
        <p v-if="subject.description" class="mt-1.5 text-sm leading-relaxed text-ink-soft">
          {{ subject.description }}
        </p>
        <p v-else class="mt-1.5 text-sm italic text-ink-faint">No description yet.</p>
      </section>

      <!-- Facts grid -->
      <section class="grid gap-3 sm:grid-cols-2">
        <div class="rounded-xl2 border border-line bg-surface-soft/50 p-3.5">
          <p class="text-xs font-medium text-ink-muted">Owner</p>
          <div class="mt-1.5">
            <UserChip :user="subject.owner ?? null" size="md" />
          </div>
        </div>

        <div class="rounded-xl2 border border-line bg-surface-soft/50 p-3.5">
          <p class="text-xs font-medium text-ink-muted">Created</p>
          <p class="mt-1.5 flex items-center gap-1.5 text-sm text-ink-soft">
            <AppIcon name="clock" class="h-4 w-4 text-ink-muted" />
            {{ created || 'Unknown' }}
          </p>
        </div>

        <div class="rounded-xl2 border border-line bg-surface-soft/50 p-3.5">
          <p class="text-xs font-medium text-ink-muted">Members</p>
          <p class="mt-1.5 flex items-center gap-1.5 text-sm text-ink-soft">
            <AppIcon name="users" class="h-4 w-4 text-ink-muted" />
            {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
          </p>
        </div>

        <div class="rounded-xl2 border border-line bg-surface-soft/50 p-3.5">
          <p class="text-xs font-medium text-ink-muted">Materials</p>
          <p class="mt-1.5 flex items-center gap-1.5 text-sm text-ink-soft">
            <AppIcon name="document" class="h-4 w-4 text-ink-muted" />
            {{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}
          </p>
        </div>
      </section>

      <!-- Visibility explanation -->
      <section
        class="rounded-xl2 border p-3.5"
        :class="subject.is_global ? 'border-success/30 bg-success/5' : 'border-line bg-surface-soft/50'"
      >
        <p class="flex items-center gap-1.5 text-sm font-semibold text-ink">
          <AppIcon
            :name="subject.is_global ? 'globe' : 'lock'"
            class="h-4 w-4"
            :class="subject.is_global ? 'text-success' : 'text-ink-soft'"
          />
          {{ subject.is_global ? 'Public space' : 'Private space' }}
        </p>
        <p class="mt-1 text-sm leading-relaxed text-ink-muted">
          <template v-if="subject.is_global">
            Anyone can discover this space in the community library, preview shared materials, and
            chat with them. Members can also add materials.
          </template>
          <template v-else>
            Only the owner and invited members can see this space and its materials. Share an invite
            link to add people.
          </template>
        </p>
      </section>
    </div>
  </div>
</template>
