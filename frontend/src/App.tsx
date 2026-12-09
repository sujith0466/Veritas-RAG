import { RouterProvider } from 'react-router-dom'
import { router } from './routes'
import { AppBootstrap } from '@/components/bootstrap/AppBootstrap'
import { ErrorBoundary } from '@/components/common/ErrorBoundary'

export function App() {
  return (
    <ErrorBoundary>
      <AppBootstrap />
      <RouterProvider router={router} />
    </ErrorBoundary>
  )
}
