/**
 * Minimal, XSS-safe markdown -> HTML for study-guide bodies.
 *
 * Separate from the chat renderer (which has a citation inline-rule we don't
 * need here). markdown-it is configured WITHOUT `html: true`, so any raw HTML in
 * the model output is escaped — generated guides can't inject markup. Output is
 * meant for `v-html` inside a `.markdown` container (see main.css).
 */
import MarkdownIt from 'markdown-it'

const md = new MarkdownIt({ breaks: false, linkify: false, html: false })

export function renderStudyMarkdown(content: string): string {
  return md.render(content || '')
}
