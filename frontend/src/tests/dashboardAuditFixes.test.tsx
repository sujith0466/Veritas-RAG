import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { ExecutiveKpiGrid } from '@/components/dashboard/ExecutiveKpiGrid'
import { KnowledgePipelineCard } from '@/components/dashboard/KnowledgePipelineCard'
import { DocumentsPage } from '@/pages/documents/DocumentsPage'
import { documentService } from '@/services/documentService'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import type { CommandKpisDTO, CommandKnowledgeHealthDTO } from '@/types'

vi.mock('framer-motion', async (importOriginal) => {
  const actual = await importOriginal<typeof import('framer-motion')>()
  return {
    ...actual,
    useReducedMotion: () => true,
  }
})

vi.mock('@/services/documentService', () => ({
  documentService: {
    listDocuments: vi.fn(),
    listDlqJobs: vi.fn(),
  },
}))

vi.mock('@/pages/documents/components', () => ({
  UploadDropzone: () => <div data-testid="upload-dropzone" />,
  DocumentProgress: () => <div data-testid="doc-progress" />,
  DocumentList: ({ documents }: any) => (
    <div data-testid="doc-list">docs:{documents.length}</div>
  ),
  DocumentDetailDrawer: () => null,
  ZipPreviewDialog: () => null,
  AddWebsiteDialog: () => null,
}))

describe('Dashboard Self-Correction Rate & Inspect Failures (F-01..F-07)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Veritas Workspace', slug: 'veritas' } as any,
    })
  })

  it('F-07: renders N/A when total_queries is 0 and 0.0% when eligible queries exist with 0 corrections', () => {
    const emptyKpis: CommandKpisDTO = {
      total_queries: 0,
      avg_reliability_score: null,
      avg_confidence_score: null,
      avg_latency_ms: null,
      p95_latency_ms: null,
      self_correction_rate: null,
      clarification_rate: 0,
      hallucination_prevention_count: 0,
      active_tenants: 1,
      active_workspaces: 1,
    }

    const { rerender } = render(
      <ExecutiveKpiGrid kpis={emptyKpis} isLoading={false} timeWindow="24h" trendPoints={[]} />
    )
    expect(screen.getAllByText('N/A').length).toBeGreaterThanOrEqual(2)

    rerender(
      <ExecutiveKpiGrid
        kpis={{ ...emptyKpis, total_queries: 25, self_correction_rate: 0.0 }}
        isLoading={false}
        timeWindow="24h"
        trendPoints={[]}
      />
    )
    expect(screen.getByText('0.0%')).toBeInTheDocument()
  })

  it('F-05: shows Inspect Failures when failed_documents > 0 even if failed_jobs is 0, and navigates to /documents?status=FAILED', () => {
    const knowledge: CommandKnowledgeHealthDTO = {
      total_documents: 10,
      processed_documents: 8,
      failed_documents: 2,
      total_chunks: 100,
      total_embeddings: 100,
      pending_jobs: 0,
      failed_jobs: 0,
      vector_status: 'green',
    }

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/dashboard" element={<KnowledgePipelineCard knowledge={knowledge} isLoading={false} />} />
          <Route path="/documents" element={<div data-testid="docs-route">Documents Route</div>} />
        </Routes>
      </MemoryRouter>
    )

    const btn = screen.getByRole('button', { name: /Inspect Failures/i })
    expect(btn).toBeInTheDocument()
    fireEvent.click(btn)
    expect(screen.getByTestId('docs-route')).toBeInTheDocument()
  })

  it('F-03 & F-05: DocumentsPage reads ?status=FAILED, fetches failed docs + DLQ diagnostics, and handles invalid status params', async () => {
    vi.mocked(documentService.listDocuments).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
      pages: 1,
    } as any)
    vi.mocked(documentService.listDlqJobs).mockResolvedValue([
      {
        id: 'job-1',
        document_id: 'doc-1',
        status: 'DLQ',
        current_step: 'embedding',
        retry_count: 3,
        max_retries: 3,
        error_code: 'EMB_001',
        dlq_reason: '[embedding] EMB_001: Model timeout',
        dlq_at: '2026-12-14T10:00:00Z',
        created_at: '2026-12-14T09:50:00Z',
        updated_at: '2026-12-14T10:00:00Z',
      },
    ])

    render(
      <MemoryRouter initialEntries={['/documents?status=FAILED']}>
        <DocumentsPage />
      </MemoryRouter>
    )

    await waitFor(() => {
      expect(documentService.listDocuments).toHaveBeenCalledWith(1, 20, 'FAILED', '', 'created_at', 'desc')
      expect(documentService.listDlqJobs).toHaveBeenCalledWith('ws-123', 1, 25)
    })
    expect(await screen.findByText('TERMINAL DLQ')).toBeInTheDocument()
    expect(screen.getByText(/Model timeout/)).toBeInTheDocument()

    // Invalid status parameter falls back safely to ALL
    vi.clearAllMocks()
    vi.mocked(documentService.listDocuments).mockResolvedValue({ items: [], total: 0, page: 1, size: 20, pages: 1 } as any)
    render(
      <MemoryRouter initialEntries={['/documents?status=INVALID_HACK']}>
        <DocumentsPage />
      </MemoryRouter>
    )
    await waitFor(() => {
      expect(documentService.listDocuments).toHaveBeenCalledWith(1, 20, 'ALL', '', 'created_at', 'desc')
    })
  })
})
