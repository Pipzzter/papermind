import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

// Standalone Vitest config (kept separate from vite.config.ts so the dev-only
// vueDevTools / tailwind plugins don't run under the test environment). Tests
// live in src/**/__tests__/ and run in jsdom.
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/__tests__/**/*.spec.ts'],
    // Root cause of flaky teardown: ensure a clean DOM between component tests.
    restoreMocks: true,
    clearMocks: true,
  },
})
