<script setup lang="ts">
import AppIcon from './AppIcon.vue'

withDefaults(defineProps<{ size?: 'sm' | 'md' }>(), { size: 'md' })
</script>

<template>
  <span class="inline-flex items-center gap-2.5">
    <span
      class="relative grid place-items-center rounded-xl text-white accent-gradient shadow-soft ring-1 ring-white/10"
      :class="size === 'sm' ? 'h-8 w-8' : 'h-9 w-9'"
    >
      <AppIcon name="logo" :class="size === 'sm' ? 'h-4 w-4' : 'h-5 w-5'" />
    </span>
    <span
      class="font-bold tracking-tight text-ink"
      :class="size === 'sm' ? 'text-base' : 'text-lg'"
    >
      Paper<span class="text-gradient">Mind</span>
    </span>
  </span>
</template>
