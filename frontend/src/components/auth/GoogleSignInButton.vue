<script setup lang="ts">
/**
 * GoogleSignInButton — renders Google Identity Services' official "Sign in with
 * Google" button and emits the returned ID token (`credential`) for the parent
 * to exchange via `auth.loginWithGoogle` (DECISIONS D3, CONTRACTS C2).
 *
 * Feature-flagged on `VITE_GOOGLE_CLIENT_ID`: when it is empty the component
 * renders nothing and loads no external script, so the app runs fully without
 * any Google configuration. The GIS client script is injected once per page.
 */
import { ref, onMounted } from 'vue'

const emit = defineEmits<{
  (e: 'credential', credential: string): void
  (e: 'error', message: string): void
}>()

const GIS_SRC = 'https://accounts.google.com/gsi/client'
const clientId = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim()
const enabled = clientId.length > 0

const buttonRef = ref<HTMLDivElement | null>(null)

// Minimal typing for just the slice of the GIS API we use (avoids `any`).
interface GisCredentialResponse {
  credential?: string
}
interface GisIdApi {
  initialize(config: {
    client_id: string
    callback: (response: GisCredentialResponse) => void
  }): void
  renderButton(parent: HTMLElement, options: Record<string, unknown>): void
}
type GisWindow = Window & {
  google?: { accounts?: { id?: GisIdApi } }
}

function gisApi(): GisIdApi | undefined {
  return (window as GisWindow).google?.accounts?.id
}

/** Inject the GIS client script once; resolve when the API is available. */
function loadGis(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (gisApi()) {
      resolve()
      return
    }
    const existing = document.querySelector<HTMLScriptElement>(
      `script[src="${GIS_SRC}"]`,
    )
    if (existing) {
      existing.addEventListener('load', () => resolve())
      existing.addEventListener('error', () =>
        reject(new Error('Failed to load Google sign-in.')),
      )
      if (gisApi()) resolve()
      return
    }
    const script = document.createElement('script')
    script.src = GIS_SRC
    script.async = true
    script.defer = true
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('Failed to load Google sign-in.'))
    document.head.appendChild(script)
  })
}

function onCredential(response: GisCredentialResponse) {
  if (response.credential) emit('credential', response.credential)
  else emit('error', 'Google sign-in did not return a credential.')
}

onMounted(async () => {
  if (!enabled) return
  try {
    await loadGis()
    const id = gisApi()
    if (!id || !buttonRef.value) {
      emit('error', 'Could not initialise Google sign-in.')
      return
    }
    id.initialize({ client_id: clientId, callback: onCredential })
    id.renderButton(buttonRef.value, {
      theme: 'filled_black',
      size: 'large',
      text: 'continue_with',
      shape: 'pill',
      logo_alignment: 'center',
      width: 320,
    })
  } catch (e) {
    emit('error', e instanceof Error ? e.message : 'Could not load Google sign-in.')
  }
})
</script>

<template>
  <!-- Nothing renders when Google sign-in is not configured (flag off). -->
  <div v-if="enabled" class="flex justify-center">
    <div ref="buttonRef" />
  </div>
</template>
