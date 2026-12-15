import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ChatMessageBubble } from '@/pages/chat'
import { ReliabilityScoreCard } from '@/pages/analytics/components/ReliabilityScoreCard'
import { ExecutiveKpiGrid } from '@/components/dashboard/ExecutiveKpiGrid'

vi.mock('framer-motion', async (importOriginal) => {
  const actual = await importOriginal<typeof import('framer-motion')>()
  return {
    ...actual,
    useReducedMotion: () => true,
  }
})

describe('Self-Correction & Safety UI Controls (SC-01, SC-07, SC-09)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders safety abstention badge and hides reliability when reliability_score is null', () => {
    const qc = new QueryClient()
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ChatMessageBubble
            message={{
              id: 'msg-aborted',
              session_id: 's1',
              role: 'assistant',
              message: 'I cannot provide a verified answer from the available workspace documents.',
              reliability_score: null as any,
              metadata_json: {
                status: 'ABORTED',
                safety_intervention: 'ABORTED_HALLUCINATION',
              },
              created_at: new Date().toISOString(),
            }}
            isStreaming={false}
          />
        </MemoryRouter>
      </QueryClientProvider>
    )

    expect(screen.getByText('Safety Abstention: Grounding Check Failed')).toBeInTheDocument()
    expect(screen.queryByText('0% Reliable')).not.toBeInTheDocument()
  })

  it('renders interrupted stream indicator and recovery badge when present', () => {
    const qc = new QueryClient()
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ChatMessageBubble
            message={{
              id: 'msg-int',
              session_id: 's1',
              role: 'assistant',
              message: 'Partial response text',
              reliability_score: 0.85,
              metadata_json: {
                status: 'INTERRUPTED',
                is_interrupted: true,
                retry_attempts: 1,
              },
              created_at: new Date().toISOString(),
            }}
            isStreaming={false}
          />
        </MemoryRouter>
      </QueryClientProvider>
    )

    expect(screen.getByText('Stream Interrupted (Partial Response)')).toBeInTheDocument()
    expect(screen.getByText('Recovered (1 retry)')).toBeInTheDocument()
  })

  it('renders N/A and No Data on ReliabilityScoreCard when score is null instead of fake 95.0%', () => {
    render(
      <ReliabilityScoreCard
        score={null}
        movingAverage={null}
        successRate={null}
        latency={null}
        isLoading={false}
      />
    )

    expect(screen.getAllByText('No Data').length).toBeGreaterThan(0)
    expect(screen.queryByText('95.0')).not.toBeInTheDocument()
    expect(screen.queryByText(/reflection validation/i)).not.toBeInTheDocument()
  })

  it('uses honest Recovery & Correction Rate label in ExecutiveKpiGrid', () => {
    render(
      <ExecutiveKpiGrid
        kpis={{
          total_queries: 10,
          avg_reliability_score: 0.9,
          avg_confidence_score: 0.88,
          avg_latency_ms: 200,
          p95_latency_ms: 400,
          self_correction_rate: 10.0,
          clarification_rate: 0,
          hallucination_prevention_count: 1,
          active_tenants: 1,
          active_workspaces: 1,
        }}
        timeWindow="24h"
        trendPoints={[]}
        isLoading={false}
      />
    )

    expect(screen.getByText('Retry-Assisted Success Rate')).toBeInTheDocument()
  })
})
