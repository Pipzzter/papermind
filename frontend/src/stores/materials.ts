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
import type { Subject, DocumentInfo, Folder } from '@/types'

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

  /** Upload a PDF into a subject (optionally a folder). Caller handles 403. */
  async function uploadDocument(
    subjectId: number,
    file: File,
    isGlobal: boolean,
    folderId: number | null,
  ): Promise<void> {
    await documentsApi.upload(subjectId, file, isGlobal, folderId)
    await refreshMaterials(subjectId)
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
  }
})
