<script setup lang="ts">
/**
 * SpacePage — `/space/:owner/:subjectSlug` (PRODUCT §4.8, DECISIONS D8).
 *
 * The canonical "home of a Space": a split-screen of Materials | Activity | About
 * tabs on the left and a document preview on the right, under a header with the
 * owner chip, member avatar-stack, visibility badge and role-aware actions.
 *
 * Resolution uses the backend resolver `subjectsApi.getByOwnerSlug` (CONTRACTS
 * C3): 200 → the full per-caller Subject; 403 → private/no-access (lock card);
 * 404 → not-found card. After a 200 we load the materials tree via the shared
 * store and the member summary. Roles come straight off the resolved Subject:
 * owner (`is_owner`); member = owner OR explicit member (`is_subscribed`, which
 * the backend sets for any non-owner with a subject_members row); community
 * viewer = a non-member on a public space (may Subscribe). Activity is
 * membership-gated (the endpoint 403s for community viewers).
 *
 * Reuses (no forks): the materials store, UploadModal, DocumentViewer (via
 * SpaceViewer), MoveDocumentModal, ConfirmModal, InviteManagerModal (S1) and
 * SubjectSettingsModal. The split divider is the shared SplitPane primitive.
 */
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useMaterialsStore } from '@/stores/materials'
import { useToast } from '@/composables/useToast'
import type { DocumentInfo, MemberSummary, Subject } from '@/types'

import SplitPane from '@/components/ui/SplitPane.vue'
import UploadModal from '@/components/chat/UploadModal.vue'
import MoveDocumentModal from '@/components/chat/MoveDocumentModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import InviteManagerModal from '@/components/profile/InviteManagerModal.vue'
import SubjectSettingsModal from '@/components/profile/SubjectSettingsModal.vue'
import SpaceHeader from '@/components/space/SpaceHeader.vue'
import SpaceTabs from '@/components/space/SpaceTabs.vue'
import SpaceViewer from '@/components/space/SpaceViewer.vue'
import SpaceLockCard from '@/components/space/SpaceLockCard.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

type ResolveState = 'loading' | 'ready' | 'private' | 'not-found' | 'error'
type Tab = 'materials' | 'activity' | 'about'

const route = useRoute()
const router = useRouter()
const materials = useMaterialsStore()
const toast = useToast()

const state = ref<ResolveState>('loading')
const resolveError = ref('')
const subject = ref<Subject | null>(null)
const members = ref<MemberSummary | null>(null)
const membersLoading = ref(false)

const activeTab = ref<Tab>('materials')
const selectedDocId = ref<number | null>(null)
const viewingPage = ref(0)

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
const retryingIds = ref<Set<number>>(new Set())

// Responsive: below 900px we stack (preview replaces the tabs) instead of a split.
const isNarrow = ref(false)
let mql: MediaQueryList | null = null
function applyMql(e: MediaQueryList | MediaQueryListEvent) {
  isNarrow.value = e.matches
}

// --- Route params -----------------------------------------------------------
const routeOwner = computed(() => String(route.params.owner ?? ''))
const routeSlug = computed(() => String(route.params.subjectSlug ?? ''))

// --- Materials (from the shared store) --------------------------------------
const mat = computed(() => (subject.value ? materials.materialsFor(subject.value.id) : null))
const documents = computed(() => mat.value?.documents ?? [])
const folders = computed(() => mat.value?.folders ?? [])
const matLoading = computed(() => mat.value?.loading ?? false)
const matLoaded = computed(() => mat.value?.loaded ?? false)

// --- Roles (exact per the backend; see file header) -------------------------
const isOwner = computed(() => subject.value?.is_owner ?? false)
const isMember = computed(
  () => !!subject.value && (subject.value.is_owner || !!subject.value.is_subscribed),
)
const canViewActivity = computed(() => isMember.value)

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
  members.value = null
  selectedDocId.value = null
  activeTab.value = 'materials'

  const owner = routeOwner.value
  const slug = routeSlug.value
  try {
    const s = await subjectsApi.getByOwnerSlug(owner, slug)
    // Guard against a stale response if the route changed mid-flight.
    if (owner !== routeOwner.value || slug !== routeSlug.value) return
    subject.value = s
    state.value = 'ready'
    void materials.ensureMaterials(s.id)
    void loadMembers(s.id)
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

async function loadMembers(subjectId: number) {
  membersLoading.value = true
  try {
    const summary = await subjectsApi.membersSummary(subjectId)
    if (subject.value?.id === subjectId) members.value = summary
  } catch {
    // Non-blocking: the header falls back to the subject's member_count.
  } finally {
    membersLoading.value = false
  }
}

// Set the tab title to the space name (falls back to the router's "Space").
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
  if (subject.value) materials.stopPolling(subject.value.id)
})

// --- Document selection / preview -------------------------------------------
function onSelect(doc: DocumentInfo) {
  selectedDocId.value = doc.id
  viewingPage.value = 0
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
  if (subject.value) subject.value.document_count += payload.count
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
    subject.value.member_count += 1
    toast.success('Added to your library')
    void loadMembers(subject.value.id)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : 'Could not add this space.')
  } finally {
    subscribing.value = false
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
    void router.push('/library')
  } catch (e) {
    deleteSpaceError.value = e instanceof Error ? e.message : 'Could not delete the space.'
    deletingSpace.value = false
  }
}
</script>

<template>
  <!-- Loading skeletons -->
  <div v-if="state === 'loading'" class="space-y-6">
    <div class="space-y-3">
      <div class="skeleton h-6 w-24 rounded-full" />
      <div class="skeleton h-9 w-2/3 rounded-lg" />
      <div class="skeleton h-5 w-48 rounded" />
    </div>
    <div class="skeleton h-[60vh] min-h-[24rem] rounded-xl3" />
  </div>

  <!-- Private (403) / Not-found (404) -->
  <div v-else-if="state === 'private'" class="py-8">
    <SpaceLockCard variant="private" />
  </div>
  <div v-else-if="state === 'not-found'" class="py-8">
    <SpaceLockCard variant="not-found" />
  </div>

  <!-- Unexpected error -->
  <div v-else-if="state === 'error'" class="py-8">
    <div class="mx-auto flex max-w-md flex-col items-center rounded-xl3 border border-danger/40 bg-danger/5 px-6 py-12 text-center">
      <span class="grid h-14 w-14 place-items-center rounded-xl2 bg-danger/10 text-danger">
        <AppIcon name="alert" class="h-7 w-7" />
      </span>
      <h1 class="mt-5 font-display text-2xl font-semibold text-ink">Something went wrong</h1>
      <p class="mt-2 text-sm text-ink-muted">{{ resolveError }}</p>
      <button type="button" class="btn-primary mt-6 px-4 py-2.5 text-sm" @click="resolve">
        <AppIcon name="refresh" class="h-4 w-4" />
        Try again
      </button>
    </div>
  </div>

  <!-- Ready -->
  <template v-else-if="subject">
    <SpaceHeader
      :subject="subject"
      :owner-handle="ownerHandle"
      :members="members"
      :members-loading="membersLoading"
      :subscribing="subscribing"
      @upload="onUpload"
      @invite="showInvite = true"
      @settings="showSettings = true"
      @subscribe="onSubscribe"
    />

    <div class="mt-5 h-[72vh] min-h-[30rem] overflow-hidden rounded-xl3 border border-line bg-surface shadow-soft">
      <!-- Wide: resizable split -->
      <SplitPane
        v-if="!isNarrow"
        class="h-full"
        storage-key="papermind_space_split"
        :initial="40"
        :min="28"
        :max="62"
      >
        <template #left>
          <SpaceTabs
            v-model="activeTab"
            :subject="subject"
            :documents="documents"
            :folders="folders"
            :loading="matLoading"
            :loaded="matLoaded"
            :active-document-id="selectedDocId"
            :can-manage="isMember"
            :can-view-activity="canViewActivity"
            :retrying-ids="retryingIds"
            @select="onSelect"
            @move="onMove"
            @delete="onDelete"
            @reingest="onReingest"
            @upload="onUpload"
          />
        </template>
        <template #right>
          <SpaceViewer
            :document="selectedDoc"
            v-model:page="viewingPage"
            :chat-to="chatTo"
            @close="closeViewer"
            @ask="goToChat"
          />
        </template>
      </SplitPane>

      <!-- Narrow: stack — the preview replaces the tabs when a document is open -->
      <div v-else class="h-full">
        <SpaceViewer
          v-if="selectedDoc"
          :document="selectedDoc"
          v-model:page="viewingPage"
          :chat-to="chatTo"
          @close="closeViewer"
          @ask="goToChat"
        />
        <SpaceTabs
          v-else
          v-model="activeTab"
          :subject="subject"
          :documents="documents"
          :folders="folders"
          :loading="matLoading"
          :loaded="matLoaded"
          :active-document-id="selectedDocId"
          :can-manage="isMember"
          :can-view-activity="canViewActivity"
          :retrying-ids="retryingIds"
          @select="onSelect"
          @move="onMove"
          @delete="onDelete"
          @reingest="onReingest"
          @upload="onUpload"
        />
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
      v-if="showDeleteSpace"
      title="Delete space?"
      message="This permanently removes the space and all its documents, folders and chats."
      :confirm-phrase="subject.name"
      confirm-label="Delete space"
      danger
      :loading="deletingSpace"
      :error="deleteSpaceError"
      @confirm="confirmDeleteSpace"
      @cancel="showDeleteSpace = false"
    />
  </template>
</template>
