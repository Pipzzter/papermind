/**
 * Shared types + pure helpers for the materials folder tree.
 *
 * The tree is built client-side from the two flat lists the API returns
 * (folders + documents). Documents/folders with a null parent sit at the
 * subject root. The recursive <MaterialTreeNode> renders these nodes and talks
 * back to <MaterialTree> through a single `TreeContext` object so drag-and-drop
 * state (and descendant checks) live in exactly one place.
 */
import type { DocumentInfo, Folder } from '@/types'

/** A folder plus its already-resolved child folders and documents. */
export interface TreeFolderNode {
  id: number
  name: string
  parent_id: number | null
  folders: TreeFolderNode[]
  documents: DocumentInfo[]
}

/** What is currently being dragged. */
export type DragKind = 'document' | 'folder' | null

/**
 * The callbacks + reactive state every tree node needs. Provided by
 * <MaterialTree> and passed down (unchanged) through recursion.
 */
export interface TreeContext {
  // --- selection / expansion state ---
  expanded: Set<number>
  activeDocumentId: number | null
  /**
   * Folder currently selected as the chat context (highlighted), or null when
   * the subject root (or another subject) is the active context. Folder
   * selection is what scopes chat retrieval to a folder.
   */
  selectedFolderId: number | null
  renamingId: number | null
  /**
   * Folder id under which a new (sub)folder is currently being named, or
   * undefined when not creating, or null when creating at the subject root.
   */
  creatingUnderId: number | null | undefined
  // --- drag state ---
  dragKind: DragKind
  dragDocumentId: number | null
  dragFolderId: number | null
  /** Folder id currently highlighted as a drop target (null = root zone). */
  dropTargetFolderId: number | null

  // --- expansion ---
  toggleFolder(id: number): void

  // --- document actions ---
  openDocument(doc: DocumentInfo): void
  /** Re-run ingestion for a failed document. */
  retryDocument(documentId: number): void
  /** Delete a document (opens a styled confirm in the parent). */
  deleteDocument(documentId: number, filename: string): void
  /** Open the keyboard "Move to…" folder picker for a document. */
  moveDocumentTo(documentId: number): void
  /** True while a re-ingest request for this document is in flight. */
  isRetrying(documentId: number): boolean

  // --- folder actions ---
  /** Select this folder as the active chat context. */
  selectFolder(id: number): void
  startRename(id: number): void
  cancelRename(): void
  renameFolder(id: number, name: string): void
  deleteFolder(id: number, name: string): void
  createFolderUnder(parentId: number): void
  /** Commit the inline new-folder input (name already trimmed by the caller). */
  submitCreateFolder(name: string): void
  cancelCreateFolder(): void
  uploadInto(folderId: number): void

  // --- drag handlers ---
  startDocumentDrag(docId: number, e: DragEvent): void
  startFolderDrag(folderId: number, e: DragEvent): void
  endDrag(): void
  onFolderDragOver(folderId: number, e: DragEvent): void
  onFolderDragLeave(folderId: number, e: DragEvent): void
  onDropOnFolder(folderId: number, e: DragEvent): void
}

/**
 * Build the nested tree from flat lists. Folders whose parent_id is missing
 * from the set (orphans) are treated as roots so nothing silently disappears.
 * Children are sorted alphabetically (case-insensitive); documents by filename.
 */
export function buildTree(
  folders: Folder[],
  documents: DocumentInfo[],
): { rootFolders: TreeFolderNode[]; rootDocuments: DocumentInfo[] } {
  const nodes = new Map<number, TreeFolderNode>()
  for (const f of folders) {
    nodes.set(f.id, {
      id: f.id,
      name: f.name,
      parent_id: f.parent_id,
      folders: [],
      documents: [],
    })
  }

  const rootFolders: TreeFolderNode[] = []
  for (const f of folders) {
    const node = nodes.get(f.id)!
    const parent = f.parent_id != null ? nodes.get(f.parent_id) : undefined
    if (parent) {
      parent.folders.push(node)
    } else {
      rootFolders.push(node)
    }
  }

  const rootDocuments: DocumentInfo[] = []
  for (const d of documents) {
    const parent = d.folder_id != null ? nodes.get(d.folder_id) : undefined
    if (parent) {
      parent.documents.push(d)
    } else {
      rootDocuments.push(d)
    }
  }

  const byName = (a: string, b: string) => a.toLowerCase().localeCompare(b.toLowerCase())
  const sortNode = (node: TreeFolderNode) => {
    node.folders.sort((a, b) => byName(a.name, b.name))
    node.documents.sort((a, b) => byName(a.filename, b.filename))
    node.folders.forEach(sortNode)
  }
  rootFolders.sort((a, b) => byName(a.name, b.name))
  rootFolders.forEach(sortNode)
  rootDocuments.sort((a, b) => byName(a.filename, b.filename))

  return { rootFolders, rootDocuments }
}

/**
 * True if `candidateId` is `folderId` itself or any of its descendants.
 * Used to forbid dropping a folder into its own subtree (which the backend
 * also rejects with 400). Works directly off the flat folder list.
 */
export function isSelfOrDescendant(
  folders: Folder[],
  folderId: number,
  candidateId: number,
): boolean {
  if (folderId === candidateId) return true
  const childrenByParent = new Map<number, number[]>()
  for (const f of folders) {
    if (f.parent_id == null) continue
    const arr = childrenByParent.get(f.parent_id) ?? []
    arr.push(f.id)
    childrenByParent.set(f.parent_id, arr)
  }
  const stack = [folderId]
  while (stack.length) {
    const current = stack.pop()!
    if (current === candidateId) return true
    const kids = childrenByParent.get(current)
    if (kids) stack.push(...kids)
  }
  return false
}
