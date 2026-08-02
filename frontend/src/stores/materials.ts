/**
 * Materials store
 *
 * Single source of truth for the multi-subject materials tree shown on the chat
 * page. Holds the user's subject list plus a LAZY, per-subject cache of that
 * subject's folders + documents (loaded the first time a subject is expanded).
 *
 * Both <SubjectTree> (renders the tree) and <ChatPage> (resolves citations,
 * drives uploads/mutations) read from here so there is exactly one copy of each
 * subject's materials.
 *
 * Folder/document mutations live here too (create/rename/delete/move + upload)
 * so the cache stays consistent after every change. Moves are optimistic with a
 * revert on failure; everything re-syncs from the server afterwards.
 */
import { defineStore } from 'pinia'
import { reactive, ref } from 'vue'
import { subjectsApi, documentsApi, foldersApi } from '@/api/services'
import type { AiProvider, Subject, DocumentInfo, Folder, DocumentStatus } from '@/types'

/** Ingestion states that are still in progress (worth polling). */
const ACTIVE_STATUSES: readonly DocumentStatus[] = ['pending', 'processing']

/** How often we poll a subject's in-progress documents for status. */
const POLL_INTERVAL_MS = 2000

function isActive(status: DocumentStatus): boolean {
  return ACTIVE_STATUSES.includes(status)
}

/** Cached materials + load state for a single subject. */
export interface SubjectMaterials {
  folders: Folder[]
  documents: DocumentInfo[]
  /** True while the first (or a refresh) fetch is in flight. */
  loading: boolean
  /** True once a fetch has completed successfully at least once. */
  loaded: boolean
  /** Non-blocking partial-load message (documents and/or folders failed). */
  error: string
}

function emptyMaterials(): SubjectMaterials {
  return { folders: [], documents: [], loading: false, loaded: false, error: '' }
}

/**
 * Shared, immutable placeholder returned for subjects not yet in the cache.
 * Using one frozen instance keeps the reference stable across renders (so the
 * embedded folder tree doesn't churn) WITHOUT mutating reactive state during
 * render (which would otherwise warn / loop).
 */
const EMPTY_MATERIALS: SubjectMaterials = Object.freeze({
  folders: [],
  documents: [],
  loading: false,
  loaded: false,
  error: '',
})

export const useMaterialsStore = defineStore('materials', () => {
  /** The user's subjects (owned + subscribed), shown as tree roots. */
  const subjects = ref<Subject[]>([])
  const subjectsLoading = ref(false)
  const subjectsError = ref('')

  /** Per-subject materials cache, keyed by subject id. Reactive map. */
  const cache = reactive(new Map<number, SubjectMaterials>())

  /**
   * Active status-poll timers, keyed by subject id. A subject is polled while it
   * has any document in an active (pending/processing) state; the timer clears
   * itself once all its documents reach a terminal state.
   */
  const pollTimers = new Map<number, ReturnType<typeof setInterval>>()

  /** Get (creating if needed) the cache entry for a subject. */
  function entry(subjectId: number): SubjectMaterials {
    let e = cache.get(subjectId)
    if (!e) {
      e = emptyMaterials()
      cache.set(subjectId, e)
    }
    return e
  }

  /**
   * Read-only accessor used by components. Returns the subject's reactive cache
   * entry once it exists, or a shared frozen empty placeholder otherwise. This
   * is a PURE read (no map mutation) so it's safe to call during render. Once
   * ensureMaterials/fetchMaterials creates the real entry, the reactive Map's
   * `get` dependency re-renders consumers with live data.
   */
  function materialsFor(subjectId: number): SubjectMaterials {
    return cache.get(subjectId) ?? EMPTY_MATERIALS
  }

  /** Load (or reload) the subject list. */
  async function loadSubjects(): Promise<void> {
    subjectsLoading.value = true
    subjectsError.value = ''
    try {
      const res = await subjectsApi.list()
      subjects.value = res.subjects
    } catch (e) {
      subjectsError.value = e instanceof Error ? e.message : 'Failed to load subjects.'
      throw e
    } finally {
      subjectsLoading.value = false
    }
  }

  /**
   * Fetch a subject's folders + documents into the cache. The two requests load
   * INDEPENDENTLY (allSettled): if one fails the other still populates, and a
   * non-blocking error is recorded for whichever failed.
   */
  async function fetchMaterials(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    e.loading = true
    e.error = ''
    const [docsResult, foldersResult] = await Promise.allSettled([
      documentsApi.listBySubject(subjectId),
      foldersApi.listBySubject(subjectId),
    ])

    const failed: string[] = []
    if (docsResult.status === 'fulfilled') {
      e.documents = docsResult.value.documents
    } else {
      console.error('Failed to load documents:', docsResult.reason)
      failed.push('documents')
    }
    if (foldersResult.status === 'fulfilled') {
      e.folders = foldersResult.value.folders
    } else {
      console.error('Failed to load folders:', foldersResult.reason)
      failed.push('folders')
    }

    e.error = failed.length
      ? `Couldn't load ${failed.join(' and ')}. Showing what loaded — try refreshing.`
      : ''
    e.loaded = true
    e.loading = false

    // If any freshly-loaded document is still ingesting (e.g. a refresh landed
    // mid-processing), resume polling so its chip progresses to a terminal state.
    ensurePolling(subjectId)
  }

  /** Lazy-load a subject's materials the first time it's needed. */
  async function ensureMaterials(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    if (e.loaded || e.loading) return
    await fetchMaterials(subjectId)
  }

  /** Force a refresh of a subject's materials (after a mutation/upload). */
  async function refreshMaterials(subjectId: number): Promise<void> {
    await fetchMaterials(subjectId)
  }

  // =======================================================================
  // Mutations. Each performs the API call then refreshes that subject so the
  // cache reflects the server. Optimistic edits revert on failure before the
  // re-sync. Errors propagate so the caller can surface them.
  // =======================================================================

  async function createFolder(
    subjectId: number,
    name: string,
    parentId: number | null,
  ): Promise<void> {
    await foldersApi.create(subjectId, name, parentId)
    await refreshMaterials(subjectId)
  }

  async function renameFolder(subjectId: number, folderId: number, name: string): Promise<void> {
    const e = entry(subjectId)
    const folder = e.folders.find((f) => f.id === folderId)
    const prevName = folder?.name
    if (folder) folder.name = name // optimistic
    try {
      await foldersApi.rename(folderId, name)
    } catch (err) {
      if (folder && prevName !== undefined) folder.name = prevName
      throw err
    } finally {
      await refreshMaterials(subjectId)
    }
  }

  async function deleteFolder(subjectId: number, folderId: number): Promise<void> {
    await foldersApi.delete(folderId)
    await refreshMaterials(subjectId)
  }

  async function moveDocument(
    subjectId: number,
    documentId: number,
    folderId: number | null,
  ): Promise<void> {
    const e = entry(subjectId)
    const doc = e.documents.find((d) => d.id === documentId)
    const prev = doc?.folder_id ?? null
    if (doc) doc.folder_id = folderId // optimistic
    try {
      await documentsApi.move(documentId, folderId)
    } catch (err) {
      if (doc) doc.folder_id = prev
      throw err
    } finally {
      await refreshMaterials(subjectId)
    }
  }

  async function moveFolder(
    subjectId: number,
    folderId: number,
    parentId: number | null,
  ): Promise<void> {
    const e = entry(subjectId)
    const folder = e.folders.find((f) => f.id === folderId)
    const prev = folder?.parent_id ?? null
    if (folder) folder.parent_id = parentId // optimistic
    try {
      await foldersApi.reparent(folderId, parentId)
    } catch (err) {
      if (folder) folder.parent_id = prev
      throw err
    } finally {
      await refreshMaterials(subjectId)
    }
  }

  /**
   * Upload a document into a subject (optionally a folder). Ingestion runs in
   * the background: upload returns 202 with the document in `pending`. We insert
   * that document into the cache IMMEDIATELY (so its status chip appears at
   * once) and kick off status polling. Caller handles 403 (no AI key at all).
   * Returns the created document so the caller can react (e.g. partial-failure).
   *
   * `provider` picks which AI provider runs ingestion for this upload; null uses
   * the account default. The request is multipart, so it travels as a form field
   * rather than JSON (see documentsApi.upload).
   */
  async function uploadDocument(
    subjectId: number,
    file: File,
    isGlobal: boolean,
    folderId: number | null,
    provider: AiProvider | null = null,
  ): Promise<DocumentInfo> {
    const doc = await documentsApi.upload(subjectId, file, isGlobal, folderId, provider)
    const e = entry(subjectId)
    // Insert (or replace) the new document without blowing away the tree.
    const idx = e.documents.findIndex((d) => d.id === doc.id)
    if (idx === -1) e.documents = [doc, ...e.documents]
    else e.documents.splice(idx, 1, doc)
    ensurePolling(subjectId)
    return doc
  }

  // =======================================================================
  // Ingestion status polling. While any document in a subject is pending/
  // processing we poll GET /documents/{id}/status every ~2s and patch the
  // cached document in place; the timer stops once none remain active.
  // =======================================================================

  /** Patch a cached document's status fields in place from a status response. */
  function applyStatus(
    subjectId: number,
    documentId: number,
    patch: Partial<DocumentInfo>,
  ): void {
    const e = cache.get(subjectId)
    const doc = e?.documents.find((d) => d.id === documentId)
    if (doc) Object.assign(doc, patch)
  }

  /** Ids of a subject's documents still being ingested. */
  function activeDocIds(subjectId: number): number[] {
    const e = cache.get(subjectId)
    if (!e) return []
    return e.documents.filter((d) => isActive(d.status)).map((d) => d.id)
  }

  /** One poll pass: fetch status for every active doc, patch, stop if all done. */
  async function pollOnce(subjectId: number): Promise<void> {
    const ids = activeDocIds(subjectId)
    if (ids.length === 0) {
      stopPolling(subjectId)
      return
    }
    await Promise.all(
      ids.map(async (id) => {
        try {
          const s = await documentsApi.getStatus(id)
          applyStatus(subjectId, id, {
            status: s.status,
            page_count: s.page_count,
            pages_processed: s.pages_processed,
            error_message: s.error_message,
            ingested_at: s.ingested_at,
          })
        } catch {
          // Transient status errors are ignored; the next pass retries. A 404
          // (deleted) will simply drop out of activeDocIds next time.
        }
      }),
    )
    if (activeDocIds(subjectId).length === 0) stopPolling(subjectId)
  }

  /** Begin polling a subject's in-progress documents (idempotent). */
  function ensurePolling(subjectId: number): void {
    if (pollTimers.has(subjectId)) return
    if (activeDocIds(subjectId).length === 0) return
    // Kick an immediate pass, then poll on an interval.
    void pollOnce(subjectId)
    const timer = setInterval(() => {
      void pollOnce(subjectId)
    }, POLL_INTERVAL_MS)
    pollTimers.set(subjectId, timer)
  }

  /** Stop polling a subject (e.g. all docs terminal, or the view unmounted). */
  function stopPolling(subjectId: number): void {
    const timer = pollTimers.get(subjectId)
    if (timer) {
      clearInterval(timer)
      pollTimers.delete(subjectId)
    }
  }

  /** Stop every active poll timer (call on chat-page unmount). */
  function stopAllPolling(): void {
    for (const timer of pollTimers.values()) clearInterval(timer)
    pollTimers.clear()
  }

  /**
   * Re-run ingestion for a failed/completed document (owner/admin). Optimistically
   * flips it to `pending` and resumes polling; reverts on failure.
   */
  async function reingestDocument(subjectId: number, documentId: number): Promise<void> {
    const e = entry(subjectId)
    const doc = e.documents.find((d) => d.id === documentId)
    const prev = doc
      ? {
          status: doc.status,
          pages_processed: doc.pages_processed,
          error_message: doc.error_message,
          ingested_at: doc.ingested_at,
        }
      : null
    if (doc) {
      doc.status = 'pending'
      doc.pages_processed = 0
      doc.error_message = null
      doc.ingested_at = null
    }
    try {
      const updated = await documentsApi.reingest(documentId)
      applyStatus(subjectId, documentId, {
        status: updated.status,
        page_count: updated.page_count,
        pages_processed: updated.pages_processed,
        error_message: updated.error_message,
        ingested_at: updated.ingested_at,
      })
      ensurePolling(subjectId)
    } catch (err) {
      if (doc && prev) Object.assign(doc, prev)
      throw err
    }
  }

  /**
   * Delete a document with an optimistic removal + revert on failure (mirrors the
   * move pattern). No full refresh so the rest of the tree stays put.
   */
  async function deleteDocument(subjectId: number, documentId: number): Promise<void> {
    const e = entry(subjectId)
    const idx = e.documents.findIndex((d) => d.id === documentId)
    const removed = idx !== -1 ? e.documents[idx] : null
    if (idx !== -1) e.documents.splice(idx, 1) // optimistic
    try {
      await documentsApi.delete(documentId)
    } catch (err) {
      if (removed) e.documents.splice(idx, 0, removed) // revert
      throw err
    }
  }

  return {
    subjects,
    subjectsLoading,
    subjectsError,
    cache,
    materialsFor,
    loadSubjects,
    ensureMaterials,
    refreshMaterials,
    createFolder,
    renameFolder,
    deleteFolder,
    moveDocument,
    moveFolder,
    uploadDocument,
    deleteDocument,
    reingestDocument,
    ensurePolling,
    stopPolling,
    stopAllPolling,
  }
})
