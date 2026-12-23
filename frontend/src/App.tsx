import { lazy, Suspense } from 'react'
import { RouterProvider } from 'react-router-dom'
import { router } from './routes'
import { ErrorBoundary } from '@/components/common/ErrorBoundary'
import { storage, STORAGE_KEYS } from '@/utils/storage'

const AppBootstrap = lazy(() =>
  import('@/components/bootstrap/AppBootstrap').then((m) => ({ default: m.AppBootstrap }))
)

const PUBLIC_MARKETING_EXACT = new Set([
  '/',
  '/about',
  '/careers',
  '/contact',
  '/privacy',
  '/terms',
  '/security',
])

const PUBLIC_MARKETING_PREFIXES = ['/platform/', '/solutions/', '/resources/']

export function shouldBypassBootstrapForPublicRoute(): boolean {
  if (typeof window === 'undefined') return false
  const path = window.location.pathname
  const isPublic =
    PUBLIC_MARKETING_EXACT.has(path) ||
    PUBLIC_MARKETING_PREFIXES.some((prefix) => path.startsWith(prefix))
  if (!isPublic) return false
  return !storage.get<boolean>(STORAGE_KEYS.SESSION_HINT, false)
}

export function App() {
  const bypassBootstrap = shouldBypassBootstrapForPublicRoute()
  if (bypassBootstrap && typeof window !== 'undefined') {
    ;(window as any).__VERITAS_BOOTSTRAPPED__ = true
    try {
      if (!sessionStorage.getItem('raguard_bootstrapped')) {
        sessionStorage.setItem('raguard_bootstrapped', 'true')
      }
    } catch {
      // Ignore storage errors in restricted contexts
    }
  }

  return (
    <ErrorBoundary>
      {!bypassBootstrap && (
        <Suspense fallback={null}>
          <AppBootstrap />
        </Suspense>
      )}
      <RouterProvider router={router} />
    </ErrorBoundary>
  )
}
