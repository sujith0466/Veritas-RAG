import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { ApiError } from '@/types'

export const appQueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 30, // 30 seconds
      retry: (failureCount: number, error: any) => {
        if (error instanceof ApiError) {
          // Do not retry Auth, Validation, NotFound, Conflict, RateLimit, or Gateway errors already retried by apiClient
          if (
            error.isAuthError() ||
            error.isValidationError() ||
            error.status === 404 ||
            error.status === 409 ||
            error.status === 429 ||
            error.status === 502 ||
            error.status === 503 ||
            error.status === 504 ||
            error.code === 'GATEWAY_ERROR' ||
            error.code === 'NETWORK_ERROR'
          ) {
            return false
          }
        }
        return failureCount < 1
      },
      refetchOnWindowFocus: false,
    },
  },
})

export function QueryProvider({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={appQueryClient}>
      {children}
      <ReactQueryDevtools initialIsOpen={false} />
    </QueryClientProvider>
  )
}
