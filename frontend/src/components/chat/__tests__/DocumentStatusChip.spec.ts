import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import DocumentStatusChip from '../DocumentStatusChip.vue'
import type { DocumentInfo, DocumentStatus } from '@/types'

function makeDoc(overrides: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 1,
    subject_id: 1,
    filename: 'notes.pdf',
    total_pages: 10,
    uploaded_at: '2026-01-01T00:00:00Z',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type: 'pdf',
    status: 'pending' as DocumentStatus,
    page_count: null,
    pages_processed: 0,
    error_message: null,
    ingested_at: null,
    ...overrides,
  }
}

describe('DocumentStatusChip', () => {
  it('renders a queued chip for pending', () => {
    const wrapper = mount(DocumentStatusChip, { props: { doc: makeDoc({ status: 'pending' }) } })
    expect(wrapper.text()).toContain('Queued')
  })

  it('shows progress with a percent while processing (page_count known)', () => {
    const wrapper = mount(DocumentStatusChip, {
      props: { doc: makeDoc({ status: 'processing', page_count: 10, pages_processed: 3 }) },
    })
    expect(wrapper.text()).toContain('Processing 3/10')
    expect(wrapper.text()).toContain('30%')
  })

  it('shows a generic processing label until page_count is known', () => {
    const wrapper = mount(DocumentStatusChip, {
      props: { doc: makeDoc({ status: 'processing', page_count: null }) },
    })
    expect(wrapper.text()).toContain('Processing…')
    expect(wrapper.text()).not.toContain('%')
  })

  it('renders a "Ready" chip for a clean completed document', () => {
    const wrapper = mount(DocumentStatusChip, {
      props: { doc: makeDoc({ status: 'completed', error_message: null }) },
    })
    expect(wrapper.text()).toContain('Ready')
  })

  it('renders a partial-failure warning when completed with an error_message', () => {
    const wrapper = mount(DocumentStatusChip, {
      props: {
        doc: makeDoc({ status: 'completed', error_message: '2 pages skipped' }),
      },
    })
    expect(wrapper.text()).toContain('Partial')
  })

  it('renders a failed chip with a Retry button and emits `retry` on click', async () => {
    const wrapper = mount(DocumentStatusChip, {
      props: { doc: makeDoc({ status: 'failed', error_message: 'boom' }) },
    })
    expect(wrapper.text()).toContain('Failed')
    const retryBtn = wrapper.get('button')
    await retryBtn.trigger('click')
    expect(wrapper.emitted('retry')).toBeTruthy()
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('disables the retry button while retrying', () => {
    const wrapper = mount(DocumentStatusChip, {
      props: { doc: makeDoc({ status: 'failed', error_message: 'boom' }), retrying: true },
    })
    expect(wrapper.get('button').attributes('disabled')).toBeDefined()
  })
})
