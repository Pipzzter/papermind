<script setup lang="ts">
/**
 * SpacePage — the Space **workbench** at `/space/:owner/:subjectSlug`
 * (refactor-v4 · 06-space-workbench).
 *
 * One page, two panes: **materials on the left, always**, and a tab host on the
 * right (Overview · Learn · Activity · About). Learn used to be a standalone
 * `/study` page with its own space picker; it lives here now, at the level of
 * the space, so "study this material" is one click from the material itself.
 *
 * `?tab=` is the source of truth for the right pane (synced with
 * `router.replace`), so `/space/a/b?tab=learn` deep-links — which is exactly
 * where the legacy `/study/:owner/:slug` redirect lands. Selecting a material
 * shows the viewer OVER the tab content (with a back affordance) and does not
 * change `?tab=`.
 *
 * The route is `meta.shell === 'full'` (ORCHESTRATOR C1), so the layout hands us
 * a `h-[calc(100dvh-var(--app-header-h))] overflow-hidden` main and every scroll
 * region below is ours. We publish **no** header crumb: the space name is already
 * the `<h1>` in `<SpaceHeader>` two rows down, so the crumb was pure duplication
 * (fixes-v5 #4). The `document.title` override below is the browser tab, which is
 * a different surface and still worth setting.
 *
 * Resolution uses `subjectsApi.getByOwnerSlug`: 200 → the full per-caller
 * Subject; 403 → private (lock card); 404 → not-found card. Roles come straight
 * off it: owner (`is_owner`); member = owner OR explicit member
 * (`is_subscribed`); community viewer = a non-member on a public space (may
 * subscribe). Activity is membership-gated (the endpoint 403s otherwise).
 */
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import { subjectsApi, documentsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import { useStudyStore } from '@/stores/study'
import { useToast } from '@/composables/useToast'
import type { DocumentInfo, Subject } from '@/types'

import SplitPane from '@/components/ui/SplitPane.vue'
import UploadModal from '@/components/chat/UploadModal.vue'
import MoveDocumentModal from '@/components/chat/MoveDocumentModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import InviteManagerModal from '@/components/profile/InviteManagerModal.vue'
import SubjectSettingsModal from '@/components/profile/SubjectSettingsModal.vue'
import SpaceHeader from '@/components/space/SpaceHeader.vue'
import MaterialsTab from '@/components/space/MaterialsTab.vue'
import SpaceTabs, { type SpaceTab } from '@/components/space/SpaceTabs.vue'
import SpaceViewer from '@/components/space/SpaceViewer.vue'
import SpaceLockCard from '@/components/space/SpaceLockCard.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

type ResolveState = 'loading' | 'ready' | 'private' | 'not-found' | 'error'

/** Valid `?tab=` values; anything else falls back to the first (default). */
const SPACE_TABS = ['overview', 'learn', 'activity', 'about'] as const
const TAB_LABELS: Record<SpaceTab, string> = {
  overview: 'Overview',
  learn: 'Learn',
  activity: 'Activity',
  about: 'About',
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const materials = useMaterialsStore()
const study = useStudyStore()
const toast = useToast()

const state = ref<ResolveState>('loading')
const resolveError = ref('')
const subject = ref<Subject | null>(null)

const selectedDocId = ref<number | null>(null)
const viewingPage = ref(0)
/** Narrow layout only: which single column is on screen. */
const mobilePane = ref<'materials' | 'workspace'>('materials')

// Modal / action state.
const showUpload = ref(false)
const showInvite = ref(false)
const showSettings = ref(false)
const moveTarget = ref<DocumentInfo | null>(null)
const moving = ref(false)
const moveError = ref('')
const pendingDeleteDoc = ref<DocumentInfo | null>(null)
const deletingDoc = ref(false)
const deleteDocError = ref('')
const showDeleteSpace = ref(false)
const deletingSpace = ref(false)
const deleteSpaceError = ref('')
const subscribing = ref(false)
const showLeaveSpace = ref(false)
const leavingSpace = ref(false)
const leaveSpaceError = ref('')
const retryingIds = ref<Set<number>>(new Set())

// Responsive: below 900px we collapse to a single column + a segmented switch.
const isNarrow = ref(false)
let mql: MediaQueryList | null = null
function applyMql(e: MediaQueryList | MediaQueryListEvent) {
  isNarrow.value = e.matches
}

// --- Route params + tab ------------------------------------------------------
const routeOwner = computed(() => String(route.params.owner ?? ''))
const routeSlug = computed(() => String(route.params.subjectSlug ?? ''))

const activeTab = computed<SpaceTab>(() => {
  const q = String(route.query.tab ?? '')
  return (SPACE_TABS as readonly string[]).includes(q) ? (q as SpaceTab) : 'overview'
})

/** `?tab=` is the source of truth; `overview` is implicit (no query noise). */
function setTab(tab: SpaceTab) {
  if (tab === activeTab.value) return
  const query = { ...route.query }
  if (tab === 'overview') delete query.tab
  else query.tab = tab
  void router.replace({ query })
}

// --- Materials (from the shared store) --------------------------------------
const mat = computed(() => (subject.value ? materials.materialsFor(subject.value.id) : null))
const documents = computed(() => mat.value?.documents ?? [])
const folders = computed(() => mat.value?.folders ?? [])
const matLoading = computed(() => mat.value?.loading ?? false)
const matLoaded = computed(() => mat.value?.loaded ?? false)

// --- Roles (exact per the backend; see file header) -------------------------
const isMember = computed(
  () => !!subject.value && (subject.value.is_owner || !!subject.value.is_subscribed),
)
const canViewActivity = computed(() => isMember.value)
const isSpaceOwner = computed(() => !!subject.value?.is_owner)
const currentUserId = computed(() => auth.user?.id ?? null)

const ownerHandle = computed(() => subject.value?.owner_username || routeOwner.value || null)
const chatTo = computed<RouteLocationRaw>(() =>
  subject.value && ownerHandle.value
    ? { name: 'chat-subject', params: { owner: ownerHandle.value, subjectSlug: subject.value.slug } }
    : { name: 'chat' },
)

const selectedDoc = computed(
  () => documents.value.find((d) => d.id === selectedDocId.value) ?? null,
)

// --- Resolution -------------------------------------------------------------
async function resolve() {
  state.value = 'loading'
  resolveError.value = ''
  subject.value = null
  selectedDocId.value = null
  mobilePane.value = 'materials'

  const owner = routeOwner.value
  const slug = routeSlug.value
  try {
    const s = await subjectsApi.getByOwnerSlug(owner, slug)
    // Guard against a stale response if the route changed mid-flight.
    if (owner !== routeOwner.value || slug !== routeSlug.value) return
    subject.value = s
    state.value = 'ready'
    void materials.ensureMaterials(s.id).then(() => materials.ensurePolling(s.id))
  } catch (e) {
    if (owner !== routeOwner.value || slug !== routeSlug.value) return
    if (e instanceof ApiError && e.status === 403) state.value = 'private'
    else if (e instanceof ApiError && e.status === 404) state.value = 'not-found'
    else {
      state.value = 'error'
      resolveError.value = e instanceof Error ? e.message : 'Failed to load this space.'
    }
  }
}

// Set the browser tab title to the space name (the router's default is "Space").
// No `setCrumbs` — see the file header (fixes-v5 #4).
watch(
  () => subject.value?.name,
  (name) => {
    if (name) document.title = `${name} · PaperMind`
  },
)

// Re-resolve whenever the owner/slug changes (SPA navigation between spaces).
watch([routeOwner, routeSlug], () => resolve())

onMounted(() => {
  if (typeof window.matchMedia === 'function') {
    mql = window.matchMedia('(max-width: 899px)')
    applyMql(mql)
    mql.addEventListener('change', applyMql)
  }
  resolve()
})

onBeforeUnmount(() => {
  mql?.removeEventListener('change', applyMql)
  study.stopPolling()
  if (subject.value) materials.stopPolling(subject.value.id)
})

// --- Document selection / preview -------------------------------------------
function onSelect(doc: DocumentInfo) {
  selectedDocId.value = doc.id
  viewingPage.value = 0
  mobilePane.value = 'workspace'
}
function closeViewer() {
  selectedDocId.value = null
}
function goToChat() {
  void router.push(chatTo.value)
}

// --- Upload -----------------------------------------------------------------
function onUpload() {
  showUpload.value = true
}
function onUploaded(payload: { count: number }) {
  if (!subject.value) return
  subject.value.document_count += payload.count
  materials.ensurePolling(subject.value.id)
}

// --- Move -------------------------------------------------------------------
function onMove(doc: DocumentInfo) {
  moveError.value = ''
  moveTarget.value = doc
}
async function confirmMove(folderId: number | null) {
  const doc = moveTarget.value
  if (!doc || !subject.value) return
  moving.value = true
  moveError.value = ''
  try {
    await materials.moveDocument(subject.value.id, doc.id, folderId)
    moveTarget.value = null
    toast.success('Moved')
  } catch (e) {
    moveError.value = e instanceof Error ? e.message : 'Could not move the document.'
  } finally {
    moving.value = false
  }
}

// --- Delete document --------------------------------------------------------
function onDelete(doc: DocumentInfo) {
  deleteDocError.value = ''
  pendingDeleteDoc.value = doc
}
async function confirmDeleteDoc() {
  const doc = pendingDeleteDoc.value
  if (!doc || !subject.value) return
  deletingDoc.value = true
  deleteDocError.value = ''
  try {
    await materials.deleteDocument(subject.value.id, doc.id)
    if (selectedDocId.value === doc.id) selectedDocId.value = null
    if (subject.value.document_count > 0) subject.value.document_count -= 1
    pendingDeleteDoc.value = null
    toast.success('Document deleted')
  } catch (e) {
    deleteDocError.value = e instanceof Error ? e.message : 'Could not delete the document.'
  } finally {
    deletingDoc.value = false
  }
}

// --- Re-ingest --------------------------------------------------------------
async function onReingest(doc: DocumentInfo) {
  if (!subject.value) return
  const next = new Set(retryingIds.value)
  next.add(doc.id)
  retryingIds.value = next
  try {
    await materials.reingestDocument(subject.value.id, doc.id)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : 'Could not restart processing.')
  } finally {
    const after = new Set(retryingIds.value)
    after.delete(doc.id)
    retryingIds.value = after
  }
}

// --- Subscribe (community viewer) -------------------------------------------
async function onSubscribe() {
  if (!subject.value || subscribing.value) return
  subscribing.value = true
  try {
    await subjectsApi.subscribe(subject.value.id)
    subject.value.is_subscribed = true
    subject.value.relation = 'member'
    subject.value.member_count += 1
    toast.success('Added to your spaces')
  } catch (e) {
    toast.error(e instanceof Error ? e.message : 'Could not add this space.')
  } finally {
    subscribing.value = false
  }
}

// --- Leave (member) ---------------------------------------------------------
/**
 * The confirm body is the whole point of this dialog: leaving a space cleans up
 * NOTHING. Every document, conversation and study artifact the member created
 * stays in the space and stays visible to its owner (there is a backend test
 * pinning exactly that). Saying so is the difference between an informed choice
 * and a nasty surprise. No type-to-confirm phrase — this is reversible for a
 * public space, and merely inconvenient for a private one.
 */
const leaveMessage = computed(() => {
  const base =
    'Your uploaded materials, conversations and study sets stay in this space and remain visible to the owner.'
  return subject.value?.is_global
    ? `${base} You can rejoin a public space at any time.`
    : `${base} This space is private — you will need a new invite to come back.`
})

function onRequestLeaveSpace() {
  leaveSpaceError.value = ''
  showLeaveSpace.value = true
}
async function confirmLeaveSpace() {
  if (!subject.value || leavingSpace.value) return
  leavingSpace.value = true
  leaveSpaceError.value = ''
  const id = subject.value.id
  try {
    await subjectsApi.unsubscribe(id)
    materials.stopPolling(id)
    toast.success('You left this space')
    // Don't linger on a page the caller may no longer be allowed to see.
    void router.push('/')
  } catch (e) {
    // A 400 here means the caller is the owner (ORCHESTRATOR C3) — the server's
    // own wording is more useful than a generic failure.
    leaveSpaceError.value =
      e instanceof ApiError || e instanceof Error ? e.message : 'Could not leave this space.'
    leavingSpace.value = false
  }
}

// --- Document visibility (public spaces only) -------------------------------
/**
 * Flip `is_global` on a document (ORCHESTRATOR C2). Optimistic: the cached
 * document object IS the store's object, so mutating it in place updates every
 * row rendering it without a refetch; a failure puts the old value back.
 */
async function onToggleVisibility(doc: DocumentInfo) {
  const previous = doc.is_global
  const next = !previous
  doc.is_global = next
  try {
    const updated = await documentsApi.update(doc.id, { is_global: next })
    doc.is_global = updated.is_global
    toast.success(updated.is_global ? 'Visible to visitors' : 'Members only')
  } catch (e) {
    doc.is_global = previous
    toast.error(e instanceof Error ? e.message : 'Could not change who can see this.')
  }
}

// --- Settings (owner) -------------------------------------------------------
function onSettingsUpdated(updated: Subject) {
  // Preserve caller-scoped flags the settings response doesn't recompute here.
  if (subject.value) {
    subject.value = { ...subject.value, ...updated }
  }
  showSettings.value = false
  toast.success('Space updated')
}
function onRequestDeleteSpace() {
  showSettings.value = false
  deleteSpaceError.value = ''
  showDeleteSpace.value = true
}
async function confirmDeleteSpace() {
  if (!subject.value || deletingSpace.value) return
  deletingSpace.value = true
  deleteSpaceError.value = ''
  const id = subject.value.id
  try {
    await subjectsApi.delete(id)
    materials.stopPolling(id)
    toast.success('Space deleted')
    void router.push('/')
  } catch (e) {
    deleteSpaceError.value = e instanceof Error ? e.message : 'Could not delete the space.'
    deletingSpace.value = false
  }
}
</script>

<template>
  <!-- Non-ready states scroll on their own; the workbench itself never does. -->
  <div v-if="state !== 'ready' || !subject" class="scroll-thin h-full overflow-y-auto px-4 py-8">
    <!-- Loading skeletons -->
    <div v-if="state === 'loading'" class="mx-auto max-w-5xl space-y-6">
      <div class="space-y-3">
        <div class="skeleton h-6 w-24 rounded-full" />
        <div class="skeleton h-9 w-2/3 rounded-lg" />
        <div class="skeleton h-5 w-48 rounded" />
      </div>
      <div class="skeleton h-[50vh] min-h-[20rem] rounded-xl3" />
    </div>

    <!-- Private (403) / Not-found (404) -->
    <SpaceLockCard v-else-if="state === 'private'" variant="private" />
    <SpaceLockCard v-else-if="state === 'not-found'" variant="not-found" />

    <!-- Unexpected error -->
    <div
      v-else
      class="mx-auto flex max-w-md flex-col items-center rounded-xl3 border border-danger/40 bg-danger/5 px-6 py-12 text-center"
    >
      <span class="grid h-14 w-14 place-items-center rounded-xl2 bg-danger/10 text-danger">
        <AppIcon name="alert" class="h-7 w-7" />
      </span>
      <h1 class="mt-5 font-display text-2xl font-bold tracking-tight text-ink">
        Something went wrong
      </h1>
      <p class="mt-2 text-sm text-ink-muted">{{ resolveError }}</p>
      <button type="button" class="btn-primary mt-6 px-4 py-2.5 text-sm" @click="resolve">
        <AppIcon name="refresh" class="h-4 w-4" />
        Try again
      </button>
    </div>
  </div>

  <!-- Ready: the workbench -->
  <div v-else class="flex h-full min-h-0 flex-col bg-canvas">
    <SpaceHeader
      :subject="subject"
      :owner-handle="ownerHandle"
      :subscribing="subscribing"
      :leaving="leavingSpace"
      @upload="onUpload"
      @invite="showInvite = true"
      @settings="showSettings = true"
      @subscribe="onSubscribe"
      @leave="onRequestLeaveSpace"
    />

    <!-- Narrow: Materials / Workspace switch -->
    <div v-if="isNarrow" class="shrink-0 border-b border-line bg-surface px-3 py-2">
      <div class="inline-flex rounded-xl2 border border-line bg-surface-soft p-0.5" role="tablist">
        <button
          v-for="p in (['materials', 'workspace'] as const)"
          :key="p"
          type="button"
          role="tab"
          :aria-selected="mobilePane === p"
          class="rounded-xl px-3.5 py-1.5 text-sm font-medium capitalize transition-colors"
          :class="mobilePane === p ? 'bg-surface text-ink shadow-soft' : 'text-ink-muted hover:text-ink'"
          @click="mobilePane = p"
        >
          {{ p }}
        </button>
      </div>
    </div>

    <div class="min-h-0 flex-1">
      <!-- Wide: resizable split — materials LEFT, always. -->
      <SplitPane
        v-if="!isNarrow"
        class="h-full"
        storage-key="papermind_space_split"
        :initial="32"
        :min="22"
        :max="50"
      >
        <template #left>
          <!-- `:key` remounts on a space→space navigation; MaterialsTab ALSO
               resets its expansion state off `subjectId` (fixes-v5 #3b). Both,
               deliberately — they guard different failure modes. -->
          <MaterialsTab
            :key="`materials-${subject.id}`"
            :subject-id="subject.id"
            :documents="documents"
            :folders="folders"
            :loading="matLoading"
            :loaded="matLoaded"
            :active-document-id="selectedDocId"
            :can-manage="isMember"
            :retrying-ids="retryingIds"
            :subject-is-global="subject.is_global"
            :is-space-owner="isSpaceOwner"
            :current-user-id="currentUserId"
            @select="onSelect"
            @move="onMove"
            @delete="onDelete"
            @reingest="onReingest"
            @toggle-visibility="onToggleVisibility"
            @upload="onUpload"
          />
        </template>
        <template #right>
          <!-- The viewer takes over the pane; the tab host stays mounted
               underneath (v-show) so an open quiz/review survives a preview. -->
          <div class="h-full min-h-0">
            <SpaceTabs
              v-show="!selectedDoc"
              :key="`tabs-${subject.id}`"
              :model-value="activeTab"
              :subject="subject"
              :can-view-activity="canViewActivity"
              :selected-document-id="selectedDocId"
              @update:model-value="setTab"
            />
            <SpaceViewer
              v-if="selectedDoc"
              :document="selectedDoc"
              v-model:page="viewingPage"
              :chat-to="chatTo"
              :back-label="TAB_LABELS[activeTab]"
              @close="closeViewer"
              @ask="goToChat"
            />
          </div>
        </template>
      </SplitPane>

      <!-- Narrow: one column at a time -->
      <div v-else class="h-full min-h-0">
        <MaterialsTab
          v-if="mobilePane === 'materials'"
          :key="`materials-narrow-${subject.id}`"
          :subject-id="subject.id"
          :documents="documents"
          :folders="folders"
          :loading="matLoading"
          :loaded="matLoaded"
          :active-document-id="selectedDocId"
          :can-manage="isMember"
          :retrying-ids="retryingIds"
          :subject-is-global="subject.is_global"
          :is-space-owner="isSpaceOwner"
          :current-user-id="currentUserId"
          @select="onSelect"
          @move="onMove"
          @delete="onDelete"
          @reingest="onReingest"
          @toggle-visibility="onToggleVisibility"
          @upload="onUpload"
        />
        <div v-else class="h-full min-h-0">
          <SpaceTabs
            v-show="!selectedDoc"
            :key="`tabs-narrow-${subject.id}`"
            :model-value="activeTab"
            :subject="subject"
            :can-view-activity="canViewActivity"
            :selected-document-id="selectedDocId"
            @update:model-value="setTab"
          />
          <SpaceViewer
            v-if="selectedDoc"
            :document="selectedDoc"
            v-model:page="viewingPage"
            :chat-to="chatTo"
            :back-label="TAB_LABELS[activeTab]"
            @close="closeViewer"
            @ask="goToChat"
          />
        </div>
      </div>
    </div>

    <!-- ============================ Modals ============================ -->
    <UploadModal
      v-if="showUpload"
      :subject-id="subject.id"
      :subject-is-global="subject.is_global"
      :subject-name="subject.name"
      :folder-id="null"
      @close="showUpload = false"
      @uploaded="onUploaded"
    />

    <InviteManagerModal v-if="showInvite" :subject="subject" @close="showInvite = false" />

    <SubjectSettingsModal
      v-if="showSettings"
      :subject="subject"
      @updated="onSettingsUpdated"
      @request-delete="onRequestDeleteSpace"
      @close="showSettings = false"
    />

    <MoveDocumentModal
      v-if="moveTarget"
      :document="moveTarget"
      :folders="folders"
      :moving="moving"
      :error="moveError"
      @confirm="confirmMove"
      @cancel="moveTarget = null"
    />

    <ConfirmModal
      v-if="pendingDeleteDoc"
      title="Delete document?"
      :message="`“${pendingDeleteDoc.filename}” will be permanently removed from this space.`"
      confirm-label="Delete"
      danger
      :loading="deletingDoc"
      :error="deleteDocError"
      @confirm="confirmDeleteDoc"
      @cancel="pendingDeleteDoc = null"
    />

    <ConfirmModal
      v-if="showLeaveSpace"
      title="Leave this space?"
      :message="leaveMessage"
      confirm-label="Leave space"
      :loading="leavingSpace"
      :error="leaveSpaceError"
      @confirm="confirmLeaveSpace"
      @cancel="showLeaveSpace = false"
    />

    <ConfirmModal
      v-if="showDeleteSpace"
      title="Delete space?"
      message="This permanently and irreversibly removes the space and everything in it — every document and folder, every member's uploads, all chats, and all guides, quizzes and flashcards. Nothing can be recovered."
      :confirm-phrase="subject.name"
      confirm-label="Delete space"
      danger
      :loading="deletingSpace"
      :error="deleteSpaceError"
      @confirm="confirmDeleteSpace"
      @cancel="showDeleteSpace = false"
    />
  </div>
</template>
