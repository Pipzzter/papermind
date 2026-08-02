/**
 * Client-side ChatScope builders (v5 · report #10).
 *
 * The server builds `ChatScope.label` for a *persisted* conversation scope
 * (ORCHESTRATOR C4). When the user picks a FRESH scope there is nothing to fetch
 * — the tree already holds the folder name / filename — so the label is built
 * here instead. These helpers exist so exactly one module owns that wording and
 * the chip can never disagree with the sidebar's server-built label.
 *
 * PAGE NUMBERING, the one thing to get right: `scope.page_number` is **0-based
 * on the wire** (it is re-sent verbatim to `POST /chat/page`, whose vision agent
 * indexes pages from 0), while the *label* is **1-based** because that is what a
 * reader sees in the viewer's page counter. The server's own label does `+ 1`
 * for the same reason, so `page_number: 6` renders as `atlas.pdf · p.7` on both
 * sides. Never store the display number.
 */
import { WHOLE_SPACE_SCOPE, type ChatScope, type DocumentInfo, type Folder } from '@/types'

/** The whole active Space — the default, and what everything degrades to. */
export function subjectScope(): ChatScope {
  return { ...WHOLE_SPACE_SCOPE }
}

/** One folder (and its subfolders) of the active Space. */
export function folderScope(folder: Pick<Folder, 'id' | 'name'>): ChatScope {
  return {
    kind: 'folder',
    folder_id: folder.id,
    document_id: null,
    page_number: null,
    label: folder.name,
  }
}

/** One document of the active Space. */
export function documentScope(doc: Pick<DocumentInfo, 'id' | 'filename'>): ChatScope {
  return {
    kind: 'document',
    folder_id: null,
    document_id: doc.id,
    page_number: null,
    label: doc.filename,
  }
}

/**
 * One page of one PDF. `page` is the viewer's 0-based index; the label adds 1.
 * Callers must gate on `file_type === 'pdf'` — the vision agent 422s otherwise.
 */
export function pageScope(
  doc: Pick<DocumentInfo, 'id' | 'filename'>,
  page: number,
): ChatScope {
  return {
    kind: 'page',
    folder_id: null,
    document_id: doc.id,
    page_number: page,
    label: `${doc.filename} · p.${page + 1}`,
  }
}

/**
 * Normalise anything the API (or a stale cache) hands us into a usable scope.
 * `scope` is optional on both ConversationInfo and ConversationSummary on
 * purpose — a server that predates the field must not blank the composer.
 */
export function scopeOrDefault(scope: ChatScope | null | undefined): ChatScope {
  return scope ?? { ...WHOLE_SPACE_SCOPE }
}
