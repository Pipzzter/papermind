<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { subjectsApi } from '@/api/services'
import type { Subject } from '@/types'

const subjects = ref<Subject[]>([])
const loading = ref(true)

onMounted(async () => {
  try {
    const res = await subjectsApi.list()
    subjects.value = res.subjects
  } catch (e) {
    console.error('Failed to load subjects:', e)
  } finally {
    loading.value = false
  }
})

const groupedBySemester = computed(() => {
  const map = new Map<number, Subject[]>()
  for (const s of subjects.value) {
    if (!map.has(s.semester)) map.set(s.semester, [])
    map.get(s.semester)!.push(s)
  }
  return Array.from(map.entries()).sort((a, b) => a[0] - b[0])
})
</script>

<template>
  <div>
    <!-- Hero -->
    <div class="text-center mb-16">
      <h1 class="text-5xl font-bold text-white mb-4">📚 PaperMind</h1>
      <p class="text-slate-400 text-xl max-w-3xl mx-auto">
        AI-powered study assistant. Chat with your course materials — ask questions, get answers with citations
        back to the exact page and document.
      </p>
    </div>

    <!-- How it works -->
    <div class="mb-16">
      <h2 class="text-2xl font-semibold text-white mb-8 text-center">How it works</h2>
      <div class="grid md:grid-cols-3 gap-8 max-w-4xl mx-auto">
        <div class="text-center">
          <div class="text-4xl mb-3">🎯</div>
          <h3 class="text-lg font-medium text-white mb-2">Pick a subject</h3>
          <p class="text-slate-400 text-sm">Choose the course you're studying from the dropdown</p>
        </div>
        <div class="text-center">
          <div class="text-4xl mb-3">💬</div>
          <h3 class="text-lg font-medium text-white mb-2">Ask anything</h3>
          <p class="text-slate-400 text-sm">Type your question — the AI searches through all uploaded lecture materials</p>
        </div>
        <div class="text-center">
          <div class="text-4xl mb-3">📄</div>
          <h3 class="text-lg font-medium text-white mb-2">See the source</h3>
          <p class="text-slate-400 text-sm">Click a citation to open the exact PDF page where the answer came from</p>
        </div>
      </div>
    </div>

    <!-- Subjects -->
    <div v-if="!loading && subjects.length > 0">
      <h2 class="text-2xl font-semibold text-white mb-6 text-center">Available Subjects</h2>
      <div v-for="[semester, subjectList] in groupedBySemester" :key="semester" class="mb-8">
        <h3 class="text-lg font-medium text-slate-300 mb-3">Semester {{ semester }}</h3>
        <div class="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          <router-link
            v-for="subject in subjectList"
            :key="subject.id"
            :to="`/chat/${subject.slug}`"
            class="bg-slate-900 rounded-xl border border-slate-800 p-5 hover:border-slate-600 transition-colors group"
          >
            <h4 class="text-white font-medium group-hover:text-slate-200 mb-1">{{ subject.name }}</h4>
            <p class="text-slate-500 text-sm">{{ subject.document_count }} document(s)</p>
          </router-link>
        </div>
      </div>
    </div>

    <div v-if="!loading && subjects.length === 0" class="text-center">
      <p class="text-slate-500">No subjects available yet. Add subjects and upload PDFs to get started.</p>
    </div>

    <!-- CTA -->
    <div class="text-center mt-12">
      <router-link
        to="/chat"
        class="inline-flex items-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium"
      >
        💬 Start Chatting
      </router-link>
    </div>
  </div>
</template>

