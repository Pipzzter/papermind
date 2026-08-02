/**
 * AI provider metadata (v4 multi-provider).
 *
 * One place that knows the display name, help copy and "where do I get a key"
 * link for each provider, shared by ProviderPicker (per-request choice) and
 * ProviderKeyCard (account settings). Adding a third provider means adding one
 * entry here plus the union member in `types/index.ts`.
 *
 * Icons are deliberately GENERIC AppIcon glyphs, not vendor logos: we don't
 * ship third-party brand marks, and the design system has no brand colors
 * outside the Paper & Ink palette (DESIGN §12).
 */
import type { AiProvider } from '@/types'

export interface AiProviderMeta {
  /** Human label used in every user-visible string. */
  label: string
  /** AppIcon name (brand-neutral glyph). */
  icon: 'sparkles' | 'target'
  /** Placeholder for the "paste a key" field. */
  placeholder: string
  /** Where the user mints a key. */
  consoleUrl: string
  /** Short description shown on the account page card. */
  hint: string
}

/** Canonical display order (stable across the app). */
export const AI_PROVIDERS: readonly AiProvider[] = ['gemini', 'openai'] as const

export const AI_PROVIDER_META: Record<AiProvider, AiProviderMeta> = {
  gemini: {
    label: 'Gemini',
    icon: 'sparkles',
    placeholder: 'Paste your Google Gemini API key',
    consoleUrl: 'https://aistudio.google.com/app/apikey',
    hint: 'Google AI Studio key (starts with “AIza…”).',
  },
  openai: {
    label: 'OpenAI',
    icon: 'target',
    placeholder: 'Paste your OpenAI API key',
    consoleUrl: 'https://platform.openai.com/api-keys',
    hint: 'OpenAI platform key (starts with “sk-…”).',
  },
}

/** True when `value` is a provider this build knows how to render. */
export function isAiProvider(value: unknown): value is AiProvider {
  return value === 'gemini' || value === 'openai'
}

/**
 * Display label for a provider id. Falls back to the raw id (capitalised) so a
 * provider the server knows about but this build doesn't still reads sanely.
 */
export function providerLabel(provider: string | null | undefined): string {
  if (!provider) return ''
  if (isAiProvider(provider)) return AI_PROVIDER_META[provider].label
  return provider.charAt(0).toUpperCase() + provider.slice(1)
}
