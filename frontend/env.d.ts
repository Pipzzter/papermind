/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, unknown>
  export default component
}

declare module '*.svg' {
  const src: string
  export default src
}

declare module '*.png' {
  const src: string
  export default src
}

declare module '*.jpg' {
  const src: string
  export default src
}

interface ImportMetaEnv {
  readonly VITE_API_URL: string
  /**
   * Google Identity Services OAuth 2.0 Web client id. When empty (the default),
   * the "Sign in with Google" button is hidden and Google sign-in is disabled —
   * the app works fully with password auth. Must match the backend's
   * GOOGLE_CLIENT_ID. Added in the v2 pivot (Session 1).
   */
  readonly VITE_GOOGLE_CLIENT_ID: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

