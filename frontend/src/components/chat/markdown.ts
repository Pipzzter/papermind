/**
 * Markdown + citation rendering (XSS-safe).
 *
 * The old ChatPage rendered markdown to an HTML string and then *string-spliced*
 * `title="${src.filename}…"` into it before handing the result to `v-html`.
 * Because filenames come from other users' uploads in shared/global subjects, a
 * name like `x" onmouseover=alert(1) .pdf` broke out of the attribute → stored
 * XSS. The `[\d]` regex also happily rewrote citation-looking text INSIDE code
 * blocks.
 *
 * This module fixes both properly by treating citations as structured data:
 * a markdown-it **inline rule** recognises `[N]` markers and emits a dedicated
 * `citation` token, and a custom renderer turns that token into a `<button>`
 * whose every attribute value is HTML-escaped via markdown-it's own
 * `escapeHtml`. markdown-it's inline parser never descends into fenced/inline
 * code, so code blocks are left untouched for free.
 */
import MarkdownIt from 'markdown-it'
import type { SourceReference } from '@/types'

/**
 * Minimal structural shapes for the two markdown-it callbacks we implement.
 *
 * `@types/markdown-it` exposes these as namespace types (`MarkdownIt.StateInline`,
 * `MarkdownIt.Token`), but under this project's `verbatimModuleSyntax` a default
 * value import can't be used as a type namespace, so we type only the fields we
 * touch. The rules are registered via casts (the runtime objects are the real
 * markdown-it state/token instances).
 */
interface InlineState {
  pos: number
  posMax: number
  src: string
  push(type: string, tag: string, nesting: number): CitationToken
}
interface CitationToken {
  meta: unknown
}

// markdown-it's `escapeHtml` util does attribute-safe escaping (&<>"). Reused
// for every interpolated citation attribute value.
const esc = new MarkdownIt().utils.escapeHtml

/**
 * The list of sources for the message currently being rendered. markdown-it
 * rules are synchronous and run within a single `render()` call, so we stash the
 * active sources here for the citation renderer to read. Set immediately before
 * each `render()` and never awaited across, so there is no interleaving.
 */
let activeSources: SourceReference[] = []

/** Inline rule: parse a `[<digits>]` citation marker into a `citation` token. */
function citationRule(state: InlineState, silent: boolean): boolean {
  const start = state.pos
  const src = state.src
  if (src.charCodeAt(start) !== 0x5b /* [ */) return false

  let pos = start + 1
  let digits = ''
  while (pos < state.posMax) {
    const ch = src.charCodeAt(pos)
    if (ch >= 0x30 && ch <= 0x39) {
      digits += src[pos]
      pos++
    } else {
      break
    }
  }
  // Require at least one digit followed immediately by a closing bracket.
  if (!digits || src.charCodeAt(pos) !== 0x5d /* ] */) return false

  const index = parseInt(digits, 10) - 1
  // Only treat it as a citation when a matching source exists; otherwise leave
  // the literal text (e.g. array indexing in prose) alone.
  if (index < 0 || index >= activeSources.length) return false

  if (!silent) {
    const token = state.push('citation', '', 0)
    token.meta = { index, num: digits }
  }
  state.pos = pos + 1
  return true
}

function citationRenderer(tokens: CitationToken[], idx: number): string {
  const meta = tokens[idx]?.meta as { index: number; num: string } | undefined
  if (!meta) return ''
  const { index, num } = meta
  const src = activeSources[index]
  const title = src ? `${src.filename}, p.${src.page_number + 1}` : ''
  // Every interpolated value is attribute-escaped. `data-source-idx` is a number.
  return (
    `<button class="citation-btn" type="button" data-source-idx="${index}" ` +
    `title="${esc(title)}">[${esc(num)}]</button>`
  )
}

const md = new MarkdownIt({ breaks: false, linkify: false })
// eslint-disable-next-line @typescript-eslint/no-explicit-any
md.inline.ruler.push('citation', citationRule as any)
// eslint-disable-next-line @typescript-eslint/no-explicit-any
md.renderer.rules.citation = citationRenderer as any

/**
 * Render assistant markdown to safe HTML, turning `[N]` markers into clickable
 * citation buttons for the provided sources. Returns HTML intended for `v-html`;
 * markdown-it escapes all raw HTML by default (no `html: true`), and every
 * citation attribute is escaped, so untrusted filenames cannot inject markup.
 */
export function renderMarkdown(content: string, sources?: SourceReference[] | null): string {
  activeSources = sources ?? []
  try {
    return md.render(content)
  } finally {
    activeSources = []
  }
}
