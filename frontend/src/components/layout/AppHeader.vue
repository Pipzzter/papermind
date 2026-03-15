<script setup lang="ts">
</script>

<template>
  <header class="bg-slate-900 border-b border-slate-700">
    <div class="max-w-7xl mx-auto px-4 py-4 flex items-center justify-between">
      <router-link to="/" class="text-xl font-bold text-white hover:text-slate-300 flex items-center gap-2">
        📚 PaperMind
      </router-link>

      <nav class="flex items-center gap-4">
        <router-link
          to="/"
          class="text-slate-400 hover:text-white text-sm transition-colors"
        >
          Home
        </router-link>
        <router-link
          to="/chat"
          class="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm font-medium"
        >
          💬 Chat
        </router-link>
      </nav>
    </div>
  </header>
</template>

