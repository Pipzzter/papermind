/**
 * ChatPage scope wiring (v5 · report #10) — the three entry points.
 *
 * 1. Tree folder row  -> folder scope, labelled with the folder's name.
 * 2. Tree document row -> opens the viewer and NOTHING ELSE (the anti-hijack).
 * 3. "Ask about this page" -> page scope on the document + page being read,
 *    which is the first time that button has ever done what its label says.
 */
import { describe, it, expect, beforeEach, beforeAll, afterEach, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { createRouter, createMemoryHistory, type Router } from 'vue-router'
import type { DocumentInfo, Subject } from '@/types'

vi.mock('@/api/services', () => ({
  subjectsApi: { list: vi.fn() },
  documentsApi: { listBySubject: vi.fn() },
  foldersApi: { listBySubject: vi.fn() },
  chatApi: {
    listAllConversations: vi.fn().mockResolvedValue([]),
    getConversation: vi.fn(),
    listConversations: vi.fn().mockResolvedValue([]),
    streamMessage: vi.fn(),
  },
}))

import { subjectsApi, documentsApi, foldersApi, chatApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { useHeaderContext } from '@/composables/useHeaderContext'
import ChatPage from '../ChatPage.vue'

const noop = { template: '<div />' }
const router: Router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/', name: 'home', component: noop },
    { path: '/chat', name: 'chat', component: noop },
    { path: '/chat/:owner/:subjectSlug', name: 'chat-subject', component: noop },
    { path: '/space/:owner/:subjectSlug', name: 'space', component: noop },
    { path: '/:pathMatch(.*)*', name: 'not-found', component: noop },
  ],
})

/** Named stubs so the test can address them, exposing the methods the page calls. */
const namedStub = (name: string, methods: Record<string, () => void> = {}) => ({
  name,
  template: '<div />',
  methods,
})
const stubs = {
  ConversationSidebar: namedStub('ConversationSidebar'),
  ChatPanel: namedStub('ChatPanel', { scrollToBottom: () => {}, focusComposer: () => {} }),
  MaterialsPanel: namedStub('MaterialsPanel'),
  DocumentViewer: namedStub('DocumentViewer'),
  UploadModal: namedStub('UploadModal'),
  NewSubjectModal: namedStub('NewSubjectModal'),
}

function makeSpace(): Subject {
  return {
    id: 1,
    name: 'Physics',
    slug: 'physics',
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    last_activity_at: '2026-01-01T00:00:00Z',
    joined_at: null,
    document_count: 1,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: 'ana',
    members: [],
    relation: 'owner',
  }
}

function makeDoc(over: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 11,
    subject_id: 1,
    filename: 'atlas.pdf',
    total_pages: 20,
    uploaded_at: '2026-01-01',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type: 'pdf',
    status: 'completed',
    page_count: 20,
    pages_processed: 20,
    error_message: null,
    ingested_at: '2026-01-01',
    ...over,
  }
}

let pinia: Pinia
const mounted: VueWrapper[] = []

function mountChat() {
  const wrapper = mount(ChatPage, { global: { plugins: [pinia, router], stubs } })
  mounted.push(wrapper)
  return wrapper
}

beforeAll(() => {
  if (!window.matchMedia) {
    window.matchMedia = ((q: string) => ({
      matches: false,
      media: q,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia
  }
})

beforeEach(async () => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.clearAllMocks()
  localStorage.clear()
  useHeaderContext().setCrumbs([])
  ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({ subjects: [makeSpace()] })
  ;(documentsApi.listBySubject as ReturnType<typeof vi.fn>).mockResolvedValue({
    documents: [makeDoc()],
  })
  ;(foldersApi.listBySubject as ReturnType<typeof vi.fn>).mockResolvedValue({
    folders: [{ id: 3, subject_id: 1, parent_id: null, name: 'Week 1', created_at: '2026-01-01' }],
  })
  ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])
  ;(chatApi.listConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])

  const auth = useAuthStore()
  auth.token = 'header.payload.signature'
  auth.user = {
    id: 1,
    email: 'ana@example.com',
    full_name: 'Ana',
    username: 'ana',
    avatar_url: null,
    bio: null,
    github_url: null,
    has_gemini_key: true,
    is_admin: false,
  }

  await router.push('/chat/ana/physics')
  await router.isReady()
})

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
})

describe('ChatPage — scope entry points', () => {
  it('starts every Space on the whole-space scope', async () => {
    mountChat()
    await flushPromises()
    expect(useChatStore().scope).toMatchObject({ kind: 'subject', label: 'Whole space' })
  })

  it('REGRESSION: opening a document does NOT scope the chat to it', async () => {
    const wrapper = mountChat()
    await flushPromises()

    wrapper
      .findComponent({ name: 'MaterialsPanel' })
      .vm.$emit('open-document', { subjectId: 1, doc: makeDoc() })
    await flushPromises()

    const chat = useChatStore()
    // The viewer IS open…
    expect(wrapper.findComponent({ name: 'DocumentViewer' }).exists()).toBe(true)
    // …and the composer is still asking the whole space. That is the fix.
    expect(chat.scope.kind).toBe('subject')
  })

  it('"Ask about this page" sets a page scope on the page being read', async () => {
    const wrapper = mountChat()
    await flushPromises()

    wrapper
      .findComponent({ name: 'MaterialsPanel' })
      .vm.$emit('open-document', { subjectId: 1, doc: makeDoc() })
    await flushPromises()

    const viewer = wrapper.findComponent({ name: 'DocumentViewer' })
    viewer.vm.$emit('update:page', 6) // reader turns to the 7th page
    await flushPromises()
    viewer.vm.$emit('ask-page')
    await flushPromises()

    expect(useChatStore().scope).toEqual({
      kind: 'page',
      folder_id: null,
      document_id: 11,
      page_number: 6, // 0-based on the wire…
      label: 'atlas.pdf · p.7', // …1-based in the label, like the server's.
    })
  })

  it('sends that page scope through to chatApi (i.e. POST /chat/page)', async () => {
    ;(chatApi.streamMessage as ReturnType<typeof vi.fn>).mockImplementation(
      async function* () {
        yield { event: 'done', data: {} }
      },
    )
    const wrapper = mountChat()
    await flushPromises()

    wrapper
      .findComponent({ name: 'MaterialsPanel' })
      .vm.$emit('open-document', { subjectId: 1, doc: makeDoc() })
    await flushPromises()
    const viewer = wrapper.findComponent({ name: 'DocumentViewer' })
    viewer.vm.$emit('update:page', 6)
    await flushPromises()
    viewer.vm.$emit('ask-page')
    await flushPromises()

    wrapper.findComponent({ name: 'ChatPanel' }).vm.$emit('send', 'what is on this page?', null)
    await flushPromises()

    const call = (chatApi.streamMessage as ReturnType<typeof vi.fn>).mock.calls[0]
    expect(call[2]).toMatchObject({ kind: 'page', document_id: 11, page_number: 6 })
  })

  it('refuses a page scope for a non-PDF, even though the pane gates it too', async () => {
    const wrapper = mountChat()
    await flushPromises()

    wrapper.findComponent({ name: 'MaterialsPanel' }).vm.$emit('open-document', {
      subjectId: 1,
      doc: makeDoc({ id: 12, filename: 'notes.md', file_type: 'markdown' }),
    })
    await flushPromises()
    wrapper.findComponent({ name: 'DocumentViewer' }).vm.$emit('ask-page')
    await flushPromises()

    expect(useChatStore().scope.kind).toBe('subject')
  })

  it('a page scope follows the reader as they turn pages', async () => {
    const wrapper = mountChat()
    await flushPromises()

    wrapper
      .findComponent({ name: 'MaterialsPanel' })
      .vm.$emit('open-document', { subjectId: 1, doc: makeDoc() })
    await flushPromises()
    const viewer = wrapper.findComponent({ name: 'DocumentViewer' })
    viewer.vm.$emit('ask-page')
    await flushPromises()
    expect(useChatStore().scope.label).toBe('atlas.pdf · p.1')

    viewer.vm.$emit('update:page', 3)
    await flushPromises()
    expect(useChatStore().scope).toMatchObject({ page_number: 3, label: 'atlas.pdf · p.4' })
  })

  it('selecting a folder in the tree scopes to it and labels the chip', async () => {
    const wrapper = mountChat()
    await flushPromises()

    wrapper
      .findComponent({ name: 'MaterialsPanel' })
      .vm.$emit('select-context', { subjectId: 1, folderId: 3 })
    await flushPromises()

    expect(useChatStore().scope).toEqual({
      kind: 'folder',
      folder_id: 3,
      document_id: null,
      page_number: null,
      label: 'Week 1',
    })
  })

  it('re-selecting the whole Space widens the scope back', async () => {
    const wrapper = mountChat()
    await flushPromises()
    const panel = wrapper.findComponent({ name: 'MaterialsPanel' })

    panel.vm.$emit('select-context', { subjectId: 1, folderId: 3 })
    await flushPromises()
    expect(useChatStore().scope.kind).toBe('folder')

    panel.vm.$emit('select-context', { subjectId: 1, folderId: null })
    await flushPromises()
    expect(useChatStore().scope).toMatchObject({ kind: 'subject', label: 'Whole space' })
  })
})
