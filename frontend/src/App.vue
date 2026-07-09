<script setup lang="ts">
import { ref, watch, onErrorCaptured } from 'vue'
import { useRoute } from 'vue-router'
import DefaultLayout from '@/layouts/DefaultLayout.vue'
import ToastHost from '@/components/ui/ToastHost.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
// v3 (S5): the global Ctrl/Cmd+K quick switcher — mounted once here so it's
// reachable from every authenticated page (it self-gates to authed users).
import QuickSwitcher from '@/components/ui/QuickSwitcher.vue'

const route = useRoute()

// App-level error boundary: if a descendant (a page) throws during render or a
// lifecycle hook, show a themed fallback instead of a blank white screen. The
// error is contained here (returning false stops further propagation), so the
// shell around it stays usable.
const hasError = ref(false)

onErrorCaptured((err) => {
  console.error('Render error captured by the App boundary:', err)
  hasError.value = true
  return false
})

// Clear the error when the route changes so navigating away (via the header)
// recovers without a full reload.
watch(
  () => route.fullPath,
  () => {
    hasError.value = false
  },
)

function reload() {
  window.location.reload()
}
</script>

<template>
  <DefaultLayout>
    <div
      v-if="hasError"
      class="mx-auto flex max-w-lg flex-col items-center rounded-2xl border border-line bg-surface/60 px-6 py-16 text-center"
    >
      <span
        class="grid h-14 w-14 place-items-center rounded-2xl border border-danger/40 bg-danger/10 text-danger"
      >
        <AppIcon name="alert" class="h-7 w-7" />
      </span>
      <h1 class="mt-5 text-xl font-bold tracking-tight text-ink">
        Something went wrong
      </h1>
      <p class="mt-2 max-w-sm text-sm text-ink-muted">
        An unexpected error interrupted this page. Reloading usually fixes it —
        if it keeps happening, please try again later.
      </p>
      <button type="button" class="btn-primary mt-6 px-4 py-2.5 text-sm" @click="reload">
        <AppIcon name="refresh" class="h-4 w-4" />
        Reload
      </button>
    </div>
    <RouterView v-else />
  </DefaultLayout>
  <QuickSwitcher />
  <ToastHost />
</template>

<style scoped></style>
