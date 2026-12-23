import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { CommandCenterHeader } from '@/components/dashboard/CommandCenterHeader'
import { Header } from '@/components/navigation/Header'
import { WorkspaceActivityChart } from '@/components/analytics/WorkspaceActivityChart'
import { UploadDropzone } from '@/pages/documents/components/UploadDropzone'

const mockSetMode = vi.fn()
let mockResolvedMode: 'light' | 'dark' = 'light'

vi.mock('@/hooks/useTheme', () => ({
  useTheme: () => ({
    mode: mockResolvedMode,
    resolvedMode: mockResolvedMode,
    setMode: mockSetMode,
  }),
}))

const mockToast = vi.fn()
vi.mock('@/hooks/useToast', () => ({
  useToast: () => ({
    toast: mockToast,
    dismiss: vi.fn(),
  }),
}))

vi.mock('@/components/navigation/WorkspaceSelector', () => ({
  WorkspaceSelector: () => <div data-testid="workspace-selector" />,
}))
vi.mock('@/components/navigation/Breadcrumbs', () => ({
  Breadcrumbs: () => <div data-testid="breadcrumbs" />,
}))
vi.mock('@/components/common/NotificationBell', () => ({
  NotificationBell: () => <div data-testid="notification-bell" />,
}))
vi.mock('@/components/navigation/DemoRoleSwitcher', () => ({
  DemoRoleSwitcher: () => <div data-testid="demo-switcher" />,
}))
vi.mock('@/components/navigation/JoinAccessDialog', () => ({
  JoinAccessDialog: () => null,
}))
vi.mock('@/components/navigation/UserMenu', () => ({
  UserMenu: () => <div data-testid="user-menu" />,
}))

describe('Dashboard, Theme Toggle, Analytics Chart & Document Validation Tasks', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockResolvedMode = 'light'
  })

  it('Task 1: CommandCenterHeader removes green LIVE badge when OPERATIONAL', () => {
    render(
      <CommandCenterHeader
        timeWindow="24h"
        onTimeWindowChange={vi.fn()}
        autoRefreshInterval={0}
        onAutoRefreshChange={vi.fn()}
        isLoading={false}
        onRefresh={vi.fn()}
        systemStatus="OPERATIONAL"
      />
    )
    expect(screen.getByText('Veritas RAG')).toBeInTheDocument()
    expect(screen.getByText('Command Center')).toBeInTheDocument()
    expect(screen.queryByText('LIVE')).not.toBeInTheDocument()
  })

  it('Task 2: Header renders direct Light/Dark theme toggle without dropdown menu', () => {
    const { rerender } = render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>
    )

    const toggleBtn = screen.getByRole('button', { name: 'Switch to dark theme' })
    expect(toggleBtn).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(toggleBtn)
    expect(mockSetMode).toHaveBeenCalledWith('dark')
    expect(screen.queryByText('System')).not.toBeInTheDocument()

    mockResolvedMode = 'dark'
    rerender(
      <MemoryRouter>
        <Header />
      </MemoryRouter>
    )
    const lightBtn = screen.getByRole('button', { name: 'Switch to light theme' })
    expect(lightBtn).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(lightBtn)
    expect(mockSetMode).toHaveBeenCalledWith('light')
  })

  it('Task 3: WorkspaceActivityChart normalizes 0.0-1.0 reliability scores to 0-100% scale', () => {
    const { container } = render(
      <WorkspaceActivityChart
        trends={[
          { date: '2026-12-01', average_score: 0.25 },
          { date: '2026-12-02', average_score: 0.85 },
        ]}
        latency={{ p50_ms: 120, p90_ms: 210, p95_ms: 260, p99_ms: 340, avg_ms: 145 }}
        isLoading={false}
        isError={false}
        onRetry={vi.fn()}
      />
    )

    const circles = container.querySelectorAll('svg[viewBox="0 0 600 160"] circle')
    expect(circles).toHaveLength(2)
    // y for 85% on height=160, paddingY=25 => 160 - 25 - 0.85 * 110 = 41.5 (not ~134 near 0%)
    const ySecond = Number(circles[1].getAttribute('cy'))
    expect(ySecond).toBeLessThan(60)

    fireEvent.mouseEnter(circles[1])
    expect(screen.getByText('Score: 85.0%')).toBeInTheDocument()
  })

  it('Task 4: UploadDropzone enforces PDF, DOCX, TXT, MD, CSV, JSON only and triggers Dynamic Island toast on invalid files', () => {
    const onUpload = vi.fn().mockResolvedValue(undefined)
    const { container } = render(
      <UploadDropzone onUpload={onUpload} isUploading={false} uploadProgress={0} />
    )

    const input = container.querySelector('input[type="file"]') as HTMLInputElement
    expect(input.getAttribute('accept')).toBe('.pdf,.docx,.txt,.md,.csv,.json')

    // Reject unsupported extension (.html)
    const htmlFile = new File(['<html></html>'], 'page.html', { type: 'text/html' })
    fireEvent.change(input, { target: { files: [htmlFile] } })
    expect(mockToast).toHaveBeenCalledWith({
      title: 'Unsupported File Format',
      message: 'Unsupported file format. Allowed formats: PDF, DOCX, TXT, MD, CSV and JSON.',
      type: 'error',
    })

    // Reject missing extension
    mockToast.mockClear()
    const noExtFile = new File(['hello'], 'README', { type: 'text/plain' })
    fireEvent.change(input, { target: { files: [noExtFile] } })
    expect(mockToast).toHaveBeenCalledTimes(1)

    // Reject MIME mismatch
    mockToast.mockClear()
    const spoofedPdf = new File(['MZ...'], 'report.pdf', { type: 'application/x-msdownload' })
    fireEvent.change(input, { target: { files: [spoofedPdf] } })
    expect(mockToast).toHaveBeenCalledTimes(1)

    // Accept valid .json
    mockToast.mockClear()
    const validJson = new File(['{"ok":true}'], 'data.JSON', { type: 'application/json' })
    fireEvent.change(input, { target: { files: [validJson] } })
    expect(mockToast).not.toHaveBeenCalled()
    expect(screen.getByText('data.JSON')).toBeInTheDocument()
  })
})
