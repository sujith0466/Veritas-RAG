import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ErrorBoundary } from '@/components/common/ErrorBoundary'
import { appQueryClient } from '@/providers/QueryProvider'
import { refreshAccessTokenSingleFlight } from '@/api/interceptors'
import { authService } from '@/services/auth/authService'
import { ApiError } from '@/types'

describe('Wave 4 Frontend Reliability (PR06-001, PR06-002, PR06-006)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('PR06-001: ErrorBoundary catches render crashes and renders recovery UI', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const Bomb = () => {
      throw new Error('boom')
    }
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(screen.getByText(/Something went wrong/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /Reload Page/i })).toBeTruthy()
    consoleSpy.mockRestore()
  })

  it('PR06-006: React Query skips retries on 404, 409, 429, and 503 gateway errors', () => {
    const retryFn = appQueryClient.getDefaultOptions().queries?.retry as (
      count: number,
      err: unknown,
    ) => boolean

    expect(retryFn(0, new ApiError('Not found', 'NOT_FOUND_001', 404, 'r1'))).toBe(false)
    expect(retryFn(0, new ApiError('Conflict', 'CONFLICT', 409, 'r2'))).toBe(false)
    expect(retryFn(0, new ApiError('Rate limit', 'RATE_001', 429, 'r3'))).toBe(false)
    expect(retryFn(0, new ApiError('Gateway', 'GATEWAY_ERROR', 503, 'r4'))).toBe(false)
    expect(retryFn(0, new ApiError('Internal', 'INTERNAL_000', 500, 'r5'))).toBe(true)
    expect(retryFn(1, new ApiError('Internal', 'INTERNAL_000', 500, 'r5'))).toBe(false)
  })

  it('PR06-002: refreshAccessTokenSingleFlight deduplicates concurrent refresh calls', async () => {
    let resolveRefresh!: (val: string) => void
    const spy = vi.spyOn(authService, 'refresh').mockImplementation(
      () =>
        new Promise<string>((res) => {
          resolveRefresh = res
        }),
    )

    const p1 = refreshAccessTokenSingleFlight()
    const p2 = refreshAccessTokenSingleFlight()
    expect(spy).toHaveBeenCalledTimes(1)

    resolveRefresh('fresh-token-123')
    const [t1, t2] = await Promise.all([p1, p2])
    expect(t1).toBe('fresh-token-123')
    expect(t2).toBe('fresh-token-123')
  })
})


import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { RouteErrorFallback } from '@/components/common/ErrorBoundary'
import { apiClient } from '@/api/client'
import '@/api/interceptors'

describe('Reconciliation Additions: RouteErrorFallback & Shared Axios/SSE Mutex', () => {
  it('PR06-001: RouteErrorFallback catches router errors via errorElement', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const ExplodingRoute = () => {
      throw new Error('Route crash')
    }
    const router = createMemoryRouter(
      [
        {
          path: '/',
          errorElement: <RouteErrorFallback />,
          element: <ExplodingRoute />,
        },
      ],
      { initialEntries: ['/'] },
    )
    render(<RouterProvider router={router} />)
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Reload Page/i })).toBeTruthy()
    consoleSpy.mockRestore()
  })

  it('PR06-002: Concurrent Axios 401 and SSE refreshAccessTokenSingleFlight share one refresh call', async () => {
    let resolveRefresh!: (val: string) => void
    let notifyRefreshStarted!: () => void
    const refreshStarted = new Promise<void>((res) => {
      notifyRefreshStarted = res
    })
    const refreshSpy = vi.spyOn(authService, 'refresh').mockImplementation(
      () =>
        new Promise<string>((res) => {
          resolveRefresh = res
          notifyRefreshStarted()
        }),
    )

    let adapterCall = 0
    const origAdapter = apiClient.defaults.adapter
    apiClient.defaults.adapter = vi.fn(async (config) => {
      adapterCall += 1
      if (adapterCall === 1) {
        const err: any = new Error('Unauthorized')
        err.isAxiosError = true
        err.config = config
        err.response = { status: 401, data: { error: { code: 'UNAUTHORIZED', message: 'Expired', request_id: 'r1' } } }
        throw err
      }
      return { data: { success: true }, status: 200, statusText: 'OK', headers: {}, config }
    }) as any

    try {
      const axiosPromise = apiClient.get('/api/v1/workspaces')
      await refreshStarted
      const ssePromise = refreshAccessTokenSingleFlight()

      expect(refreshSpy).toHaveBeenCalledTimes(1)
      resolveRefresh('shared-token-999')

      const [axiosRes, sseToken] = await Promise.all([axiosPromise, ssePromise])
      expect(axiosRes.status).toBe(200)
      expect(sseToken).toBe('shared-token-999')
    } finally {
      apiClient.defaults.adapter = origAdapter
    }
  })
})
