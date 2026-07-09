<script setup lang="ts">
/** Full-screen reader for a study guide's rendered markdown. */
import { ref, watch, computed } from 'vue'
import { studyApi } from '@/api/services'
import { renderStudyMarkdown } from '@/components/study/markdown'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { StudyGuideDetail } from '@/types'

const props = defineProps<{ guideId: number }>()
const emit = defineEmits<{ back: [] }>()

const guide = ref<StudyGuideDetail | null>(null)
const loading = ref(false)
const error = ref('')

const html = computed(() =>
  guide.value?.content_md ? renderStudyMarkdown(guide.value.content_md) : '',
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    guide.value = await studyApi.getGuide(props.guideId)
  } catch {
    error.value = 'Could not load this study guide.'
  } finally {
    loading.value = false
  }
}

watch(() => props.guideId, load, { immediate: true })
</script>

<template>
  <div class="animate-fade-in">
    <button type="button" class="btn-ghost mb-4 px-3 py-1.5 text-sm" @click="emit('back')">
      <AppIcon name="arrow-left" class="h-4 w-4" /> Back to guides
    </button>

    <div v-if="loading" class="card space-y-4 p-6 sm:p-8" aria-hidden="true">
      <div class="skeleton h-7 w-2/3" />
      <div class="skeleton h-4 w-full" />
      <div class="skeleton h-4 w-11/12" />
      <div class="skeleton h-4 w-full" />
      <div class="skeleton h-4 w-4/5" />
    </div>
    <p v-else-if="error" class="py-16 text-center text-danger">{{ error }}</p>

    <article v-else-if="guide" class="card p-6 sm:p-8">
      <h1 class="mb-4 font-display text-2xl font-semibold text-ink">{{ guide.title }}</h1>
      <div v-if="html" class="markdown" v-html="html" />
      <p v-else class="text-ink-muted">This guide has no content.</p>
    </article>
  </div>
</template>
