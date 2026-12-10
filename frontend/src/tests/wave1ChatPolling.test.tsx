import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, act } from '@testing-library/react'
import { AIChatPage } from '@/pages/chat'
import { useAuthStore } from '@/stores/authStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { useChatStore } from '@/stores/chatStore'
import { documentService } from '@/services/documentService'

class MockResizeObserver {
  observe = vi.fn()
  unobserve = vi.fn()
  disconnect = vi.fn()
}
window.ResizeObserver = MockResizeObserver as any

class MockIntersectionObserver {
  observe = vi.fn()
  unobserve = vi.fn()
  disconnect = vi.fn()
}
window.IntersectionObserver = MockIntersectionObserver as any

vi.mock('react-router-dom', () => ({
  useParams: () => ({ sessionId: 's-poll-1' }),
  useNavigate: () => vi.fn(),
  useLocation: () => ({ pathname: '/chat/s-poll-1', state: {} }),
}))

vi.mock('@/api/wrapper', () => ({
  get: vi.fn().mockResolvedValue({ items: [] }),
  post: vi.fn(),
  del: vi.fn(),
}))

vi.mock('@/services/documentService', () => ({
  documentService: {
    listDocuments: vi.fn(),
  },
}))

vi.mock('@/hooks/useVoiceInput', () => ({
  useVoiceInput: () => ({
    isListening: false,
    isSupported: false,
    interimTranscript: '',
    error: null,
    analyserNode: null,
    startListening: vi.fn(),
    stopListening: vi.fn(),
  }),
}))

vi.mock('@/hooks/useToast', () => ({
  useToast: () => ({ toast: vi.fn() }),
}))

describe('Wave 1 SCALE-005: AIChatPage lifecycle-aware document polling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.clearAllMocks()
    useAuthStore.setState({
      token: 'tok-1',
      user: { id: 'u1', email: 'u1@example.com', role: 'MEMBER', tenant_id: 'ws1' } as any,
    })
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws1', name: 'WS 1' } as any,
    })
    useChatStore.setState({
      sessions: [],
      activeSession: { id: 's-poll-1', title: 'Chat', messages: [] } as any,
      isLoading: false,
      fetchSession: vi.fn().mockResolvedValue(undefined),
      fetchSessions: vi.fn().mockResolvedValue(undefined),
      rewindSession: vi.fn().mockResolvedValue(undefined),
    } as any)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('does not poll listDocuments every 5s when idle (no processing/pending docs)', async () => {
    vi.mocked(documentService.listDocuments).mockResolvedValue({ items: [{ id: 'd1', status: 'ready' }] } as any)

    render(<AIChatPage />)
    await act(async () => {
      await Promise.resolve()
    })
    expect(documentService.listDocuments).toHaveBeenCalledTimes(1)

    await act(async () => {
      vi.advanceTimersByTime(20000)
      await Promise.resolve()
    })
    expect(documentService.listDocuments).toHaveBeenCalledTimes(1)
  })

  it('polls every 5s only while documents are processing, then stops when ready', async () => {
    vi.mocked(documentService.listDocuments)
      .mockResolvedValueOnce({ items: [{ id: 'd1', status: 'processing' }] } as any)
      .mockResolvedValueOnce({ items: [{ id: 'd1', status: 'ready' }] } as any)

    render(<AIChatPage />)
    await act(async () => {
      await Promise.resolve()
    })
    expect(documentService.listDocuments).toHaveBeenCalledTimes(1)

    await act(async () => {
      vi.advanceTimersByTime(5000)
      await Promise.resolve()
    })
    expect(documentService.listDocuments).toHaveBeenCalledTimes(2)

    await act(async () => {
      vi.advanceTimersByTime(15000)
      await Promise.resolve()
    })
    expect(documentService.listDocuments).toHaveBeenCalledTimes(2)
  })
})
