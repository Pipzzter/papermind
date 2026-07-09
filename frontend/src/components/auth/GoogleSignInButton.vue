<script lang="ts">
/**
 * Named exports live in a classic <script> block (alongside <script setup>) so
 * the theme-mapping helper is unit-testable in isolation.
 */
export type GisTheme = 'filled_black' | 'outline'

/**
 * Map the resolved Paper & Ink theme to the Google Identity Services button
 * variant (DESIGN §12): the dark, high-contrast "filled_black" pill on dark
 * surfaces; the light "outline" pill on paper. Keeping this pure makes the
 * mapping trivially testable and keeps the render path declarative.
 */
export function gisThemeForResolved(resolved: 'light' | 'dark'): GisTheme {
  return resolved === 'dark' ? 'filled_black' : 'outline'
}
</script>

<script setup lang="ts">
/**
 * GoogleSignInButton — renders Google Identity Services' official "Sign in with
 * Google" button and emits the returned ID token (`credential`) for the parent
 * to exchange via `auth.loginWithGoogle` (DECISIONS D3, CONTRACTS C2).
 *
 * Feature-flagged on `VITE_GOOGLE_CLIENT_ID`: when it is empty the component
 * renders nothing and loads no external script, so the app runs fully without
 * any Google configuration. The GIS client script is injected once per page.
 *
 * Theme-aware (DESIGN §12): the button variant follows the active Paper & Ink
 * theme — "outline" on light, "filled_black" on dark — and re-renders whenever
 * the resolved theme changes, so toggling the theme never leaves a mismatched
 * button behind.
 */
import { ref, onMounted, watch } from 'vue'
import { useTheme } from '@/composables/useTheme'

const emit = defineEmits<{
  (e: 'credential', credential: string): void
  (e: 'error', message: string): void
}>()

const GIS_SRC = 'https://accounts.google.com/gsi/client'
const clientId = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim()
const enabled = clientId.length > 0

const { resolved } = useTheme()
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

// Held once initialised so a theme change can re-render without re-loading GIS.
let gisId: GisIdApi | null = null

/** Inject the GIS client script once; resolve when the API is available. */
function loadGis(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (gisApi()) {
      resolve()
      return
    }
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GIS_SRC}"]`)
    if (existing) {
      existing.addEventListener('load', () => resolve())
      existing.addEventListener('error', () => reject(new Error('Failed to load Google sign-in.')))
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

/**
 * (Re-)render the GIS button into our container with the theme-appropriate
 * variant. Clears the container first so a re-render (on theme change) replaces
 * the button rather than stacking a second one beside it.
 */
function renderButton() {
  if (!gisId || !buttonRef.value) return
  buttonRef.value.innerHTML = ''
  gisId.renderButton(buttonRef.value, {
    theme: gisThemeForResolved(resolved.value),
    size: 'large',
    text: 'continue_with',
    shape: 'pill',
    logo_alignment: 'center',
    width: 320,
  })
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
    gisId = id
    id.initialize({ client_id: clientId, callback: onCredential })
    renderButton()
  } catch (e) {
    emit('error', e instanceof Error ? e.message : 'Could not load Google sign-in.')
  }
})

// Re-render when the theme flips so the button variant always matches (DESIGN §13).
watch(resolved, () => renderButton())
</script>

<template>
  <!-- Nothing renders when Google sign-in is not configured (flag off). -->
  <div v-if="enabled" class="flex justify-center">
    <div ref="buttonRef" />
  </div>
</template>
