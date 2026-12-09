import React from 'react'
import { isRouteErrorResponse, useRouteError } from 'react-router-dom'

interface ErrorFallbackUIProps {
  title?: string
  message?: string
  onRetry?: () => void
  onReload?: () => void
}

export function ErrorFallbackUI({
  title = 'Something went wrong',
  message = 'An unexpected error occurred while rendering this page. You can retry or reload the application.',
  onRetry,
  onReload = () => window.location.reload(),
}: ErrorFallbackUIProps) {
  return (
    <div
      role="alert"
      className="min-h-screen flex items-center justify-center bg-background text-foreground p-6"
    >
      <div className="max-w-md w-full rounded-xl border border-border bg-card p-6 shadow-sm space-y-4">
        <h1 className="text-lg font-semibold">{title}</h1>
        <p className="text-sm text-muted-foreground">{message}</p>
        <div className="flex items-center gap-3 pt-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="px-4 py-2 text-sm font-medium rounded-md border border-border hover:bg-muted"
            >
              Try Again
            </button>
          )}
          <button
            type="button"
            onClick={onReload}
            className="px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90"
          >
            Reload Page
          </button>
        </div>
      </div>
    </div>
  )
}

export function RouteErrorFallback() {
  const error = useRouteError()
  const message = isRouteErrorResponse(error)
    ? `${error.status} ${error.statusText || 'Route error'}`
    : 'An unexpected error occurred while loading this route. Please reload the page.'
  return <ErrorFallbackUI message={message} />
}

interface ErrorBoundaryState {
  hasError: boolean
  error: Error | null
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo): void {
    console.error('Uncaught application error:', error, errorInfo)
  }

  private handleReset = () => {
    this.setState({ hasError: false, error: null })
  }

  private handleReload = () => {
    window.location.reload()
  }

  render() {
    if (this.state.hasError) {
      return <ErrorFallbackUI onRetry={this.handleReset} onReload={this.handleReload} />
    }
    return this.props.children
  }
}
