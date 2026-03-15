<script setup lang="ts">
import { ref, onMounted, watch, nextTick, computed, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { subjectsApi, documentsApi, chatApi } from '@/api/services'
import type { Subject, DocumentInfo, MessageInfo, SourceReference } from '@/types'
import MarkdownIt from 'markdown-it'

const route = useRoute()
const md = new MarkdownIt()

// State
const subjects = ref<Subject[]>([])
const selectedSubject = ref<Subject | null>(null)
const documents = ref<DocumentInfo[]>([])
const messages = ref<MessageInfo[]>([])
const inputMessage = ref('')
const sending = ref(false)
const conversationId = ref<number | null>(null)
const messagesContainer = ref<HTMLElement | null>(null)

// PDF viewer state
const viewingDocument = ref<DocumentInfo | null>(null)
const viewingPage = ref(0)
const pdfViewerSrc = ref('')

// Resizable panel state
const panelWidth = ref(40) // percentage for right panel
const isDragging = ref(false)
const containerRef = ref<HTMLElement | null>(null)

function startDrag(e: MouseEvent) {
  isDragging.value = true
  e.preventDefault()
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}

function onDrag(e: MouseEvent) {
  if (!isDragging.value || !containerRef.value) return
  const rect = containerRef.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const pct = ((rect.width - x) / rect.width) * 100
  panelWidth.value = Math.max(20, Math.min(60, pct))
}

function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
}

onBeforeUnmount(() => {
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
})

// Load subjects on mount
onMounted(async () => {
  try {
    const res = await subjectsApi.list()
    subjects.value = res.subjects

    const slug = route.params.subjectSlug as string
    if (slug) {
      const match = subjects.value.find(s => s.slug === slug)
      if (match) selectedSubject.value = match
    }
  } catch (e) {
    console.error('Failed to load subjects:', e)
  }
})

// When subject changes, load its documents
watch(selectedSubject, async (subject) => {
  documents.value = []
  messages.value = []
  conversationId.value = null
  viewingDocument.value = null
  if (!subject) return

  try {
    const res = await documentsApi.listBySubject(subject.id)
    documents.value = res.documents
  } catch (e) {
    console.error('Failed to load documents:', e)
  }
})

// Send message
async function sendMessage() {
  if (!inputMessage.value.trim() || !selectedSubject.value || sending.value) return

  const userMsg: MessageInfo = {
    id: Date.now(),
    role: 'user',
    content: inputMessage.value,
    created_at: new Date().toISOString(),
  }
  messages.value.push(userMsg)
  const question = inputMessage.value
  inputMessage.value = ''
  sending.value = true

  await scrollToBottom()

  try {
    const response = await chatApi.send({
      message: question,
      subject_id: selectedSubject.value.id,
      conversation_id: conversationId.value,
    })

    conversationId.value = response.conversation_id

    const assistantMsg: MessageInfo = {
      id: Date.now() + 1,
      role: 'assistant',
      content: response.message,
      sources: response.sources,
      created_at: new Date().toISOString(),
    }
    messages.value.push(assistantMsg)
  } catch (e: unknown) {
    const errMsg = e instanceof Error ? e.message : 'Failed to get response'
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: `Error: ${errMsg}`,
      created_at: new Date().toISOString(),
    })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

// Ask about this page
async function askAboutPage() {
  if (!viewingDocument.value || !inputMessage.value.trim() || sending.value) return

  const userMsg: MessageInfo = {
    id: Date.now(),
    role: 'user',
    content: `[Page ${viewingPage.value + 1} of ${viewingDocument.value.filename}] ${inputMessage.value}`,
    created_at: new Date().toISOString(),
  }
  messages.value.push(userMsg)
  const question = inputMessage.value
  inputMessage.value = ''
  sending.value = true

  await scrollToBottom()

  try {
    const response = await chatApi.sendPageQuestion({
      message: question,
      document_id: viewingDocument.value.id,
      page_number: viewingPage.value,
      conversation_id: conversationId.value,
    })

    conversationId.value = response.conversation_id
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: response.message,
      sources: response.sources,
      created_at: new Date().toISOString(),
    })
  } catch (e: unknown) {
    const errMsg = e instanceof Error ? e.message : 'Failed to get response'
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: `Error: ${errMsg}`,
      created_at: new Date().toISOString(),
    })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

// Open a PDF in the viewer
function openDocument(doc: DocumentInfo, page = 0) {
  viewingDocument.value = doc
  viewingPage.value = page
  pdfViewerSrc.value = documentsApi.getFileUrl(doc.id)
}

// Handle citation click
function onCitationClick(source: SourceReference) {
  const doc = documents.value.find(d => d.id === source.document_id)
  if (doc) {
    openDocument(doc, source.page_number)
  }
}

// Navigate PDF pages
function prevPage() {
  if (viewingPage.value > 0) viewingPage.value--
}
function nextPage() {
  if (viewingDocument.value && viewingPage.value < viewingDocument.value.total_pages - 1) {
    viewingPage.value++
  }
}

function closeViewer() {
  viewingDocument.value = null
  pdfViewerSrc.value = ''
}

// Render markdown with citation links
function renderMessage(content: string, sources?: SourceReference[] | null): string {
  let rendered = md.render(content)
  if (sources && sources.length > 0) {
    rendered = rendered.replace(/\[(\d+)]/g, (match, num) => {
      const idx = parseInt(num) - 1
      const src = idx >= 0 && idx < sources.length ? sources[idx] : undefined
      if (src) {
        return `<button class="citation-btn" data-source-idx="${idx}" title="${src.filename}, p.${src.page_number + 1}">[${num}]</button>`
      }
      return match
    })
  }
  return rendered
}

async function scrollToBottom() {
  await nextTick()
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
  }
}

const pageImageUrl = computed(() => {
  if (!viewingDocument.value) return ''
  return documentsApi.getPageImageUrl(viewingDocument.value.id, viewingPage.value)
})

const chatWidth = computed(() => `${100 - panelWidth.value}%`)
const sourceWidth = computed(() => `${panelWidth.value}%`)
</script>

<template>
  <div class="flex flex-col h-screen bg-slate-950 text-slate-100">
    <!-- Top bar: logo + subject selector -->
    <div class="flex items-center gap-4 px-4 py-3 bg-slate-900 border-b border-slate-700 shrink-0">
      <router-link to="/" class="text-lg font-bold text-white hover:text-slate-300 flex items-center gap-2 shrink-0">
        📚 PaperMind
      </router-link>

      <div class="h-5 w-px bg-slate-700"></div>

      <select
        class="bg-slate-800 text-white border border-slate-700 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-blue-500"
        :value="selectedSubject?.id ?? ''"
        @change="(e) => {
          const id = Number((e.target as HTMLSelectElement).value)
          selectedSubject = subjects.find(s => s.id === id) ?? null
        }"
      >
        <option value="" disabled>Select a subject...</option>
        <option v-for="s in subjects" :key="s.id" :value="s.id">
          {{ s.name }} (Sem. {{ s.semester }})
        </option>
      </select>

      <span v-if="selectedSubject" class="text-slate-500 text-xs">
        {{ documents.length }} document(s)
      </span>
    </div>

    <!-- Main two-panel layout with resizable divider -->
    <div ref="containerRef" class="flex flex-1 overflow-hidden" :class="{ 'select-none': isDragging }">
      <!-- Left: Chat -->
      <div class="flex flex-col border-r border-slate-700" :style="{ width: chatWidth }">
        <!-- Messages -->
        <div ref="messagesContainer" class="flex-1 overflow-y-auto p-4 space-y-4">
          <div v-if="!selectedSubject" class="flex items-center justify-center h-full">
            <p class="text-slate-500 text-lg">Select a subject to start chatting</p>
          </div>

          <div v-if="selectedSubject && messages.length === 0" class="flex items-center justify-center h-full">
            <div class="text-center">
              <p class="text-slate-500 text-lg mb-2">Ask a question about {{ selectedSubject.name }}</p>
              <p class="text-slate-600 text-sm">The AI will search through uploaded lecture materials to answer</p>
            </div>
          </div>

          <div
            v-for="msg in messages"
            :key="msg.id"
            class="flex"
            :class="msg.role === 'user' ? 'justify-end' : 'justify-start'"
          >
            <div
              class="max-w-[80%] rounded-xl px-4 py-3"
              :class="msg.role === 'user'
                ? 'bg-blue-600 text-white'
                : 'bg-slate-800 text-slate-200'"
            >
              <div
                v-if="msg.role === 'assistant'"
                class="prose prose-invert prose-sm max-w-none"
                v-html="renderMessage(msg.content, msg.sources)"
                @click="(e: MouseEvent) => {
                  const btn = (e.target as HTMLElement).closest('.citation-btn') as HTMLElement | null
                  if (btn && msg.sources) {
                    const idx = parseInt(btn.dataset.sourceIdx ?? '-1')
                    const source = idx >= 0 && idx < msg.sources.length ? msg.sources[idx] : undefined
                    if (source) onCitationClick(source)
                  }
                }"
              />
              <div v-else class="whitespace-pre-wrap">{{ msg.content }}</div>

              <!-- Source badges -->
              <div v-if="msg.sources && msg.sources.length > 0" class="mt-2 flex flex-wrap gap-1">
                <button
                  v-for="(src, idx) in msg.sources"
                  :key="idx"
                  @click="onCitationClick(src)"
                  class="text-xs bg-slate-700 hover:bg-slate-600 text-slate-300 px-2 py-1 rounded transition-colors"
                >
                  📄 {{ src.filename }} p.{{ src.page_number + 1 }}
                </button>
              </div>
            </div>
          </div>

          <div v-if="sending" class="flex justify-start">
            <div class="bg-slate-800 text-slate-400 rounded-xl px-4 py-3 animate-pulse">
              Thinking...
            </div>
          </div>
        </div>

        <!-- Input -->
        <div class="p-4 border-t border-slate-700 shrink-0">
          <form @submit.prevent="viewingDocument ? askAboutPage() : sendMessage()" class="flex gap-2">
            <input
              v-model="inputMessage"
              :placeholder="viewingDocument
                ? `Ask about page ${viewingPage + 1} of ${viewingDocument.filename}...`
                : 'Type your question...'"
              :disabled="!selectedSubject || sending"
              class="flex-1 bg-slate-800 text-white border border-slate-700 rounded-lg px-4 py-3 focus:outline-none focus:border-blue-500 placeholder-slate-500 disabled:opacity-50"
            />
            <button
              type="submit"
              :disabled="!selectedSubject || !inputMessage.trim() || sending"
              class="bg-blue-600 text-white px-6 py-3 rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed font-medium"
            >
              Send
            </button>
          </form>
          <div v-if="viewingDocument" class="mt-2 text-xs text-slate-500">
            📌 Asking about: {{ viewingDocument.filename }}, page {{ viewingPage + 1 }}
            <button @click="closeViewer()" class="ml-2 text-blue-400 hover:text-blue-300">Clear context</button>
          </div>
        </div>
      </div>

      <!-- Resizable divider -->
      <div
        class="w-1 cursor-col-resize bg-slate-700 hover:bg-blue-500 transition-colors shrink-0"
        :class="{ 'bg-blue-500': isDragging }"
        @mousedown="startDrag"
      ></div>

      <!-- Right: Source panel -->
      <div class="flex flex-col bg-slate-950" :style="{ width: sourceWidth }">
        <!-- PDF Viewer -->
        <template v-if="viewingDocument">
          <div class="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-700 shrink-0">
            <button @click="closeViewer()" class="text-slate-400 hover:text-white text-sm">
              ← Back
            </button>
            <span class="text-slate-300 text-sm font-medium truncate mx-2">
              {{ viewingDocument.filename }}
            </span>
            <div class="flex items-center gap-2">
              <button @click="prevPage()" :disabled="viewingPage <= 0"
                class="text-slate-400 hover:text-white disabled:opacity-30 text-sm px-2">‹</button>
              <span class="text-slate-400 text-sm">
                {{ viewingPage + 1 }} / {{ viewingDocument.total_pages }}
              </span>
              <button @click="nextPage()" :disabled="viewingPage >= viewingDocument.total_pages - 1"
                class="text-slate-400 hover:text-white disabled:opacity-30 text-sm px-2">›</button>
            </div>
          </div>

          <div class="flex-1 overflow-auto p-2">
            <img
              :src="pageImageUrl"
              :alt="`Page ${viewingPage + 1}`"
              class="w-full rounded border border-slate-800"
            />
          </div>

          <div class="px-4 py-2 border-t border-slate-700 shrink-0">
            <button
              @click="inputMessage = ''"
              class="w-full bg-slate-800 hover:bg-slate-700 text-slate-300 text-sm py-2 rounded-lg transition-colors"
            >
              📝 Ask about this page
            </button>
          </div>
        </template>

        <!-- Document list -->
        <template v-else>
          <div class="px-4 py-3 border-b border-slate-700 shrink-0">
            <h3 class="text-slate-300 font-medium text-sm">
              {{ selectedSubject ? 'Course Materials' : 'Materials' }}
            </h3>
          </div>
          <div class="flex-1 overflow-y-auto p-2">
            <div v-if="!selectedSubject" class="flex items-center justify-center h-full">
              <p class="text-slate-600 text-sm">Select a subject to see materials</p>
            </div>
            <div v-else-if="documents.length === 0" class="flex items-center justify-center h-full">
              <p class="text-slate-600 text-sm">No documents uploaded yet</p>
            </div>
            <div v-else class="space-y-1">
              <button
                v-for="doc in documents"
                :key="doc.id"
                @click="openDocument(doc)"
                class="w-full text-left px-3 py-3 rounded-lg hover:bg-slate-800 transition-colors group"
              >
                <div class="flex items-center gap-2">
                  <span class="text-lg">📄</span>
                  <div class="min-w-0">
                    <div class="text-slate-300 text-sm font-medium truncate group-hover:text-white">
                      {{ doc.filename }}
                    </div>
                    <div class="text-slate-600 text-xs">
                      {{ doc.total_pages }} pages
                    </div>
                  </div>
                </div>
              </button>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style>
.citation-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background-color: rgba(37, 99, 235, 0.3);
  color: rgb(96, 165, 250);
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 0.75rem;
  font-family: monospace;
  cursor: pointer;
  border: none;
  transition: background-color 0.15s;
}
.citation-btn:hover {
  background-color: rgba(37, 99, 235, 0.5);
}
</style>

