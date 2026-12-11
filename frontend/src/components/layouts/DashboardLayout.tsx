import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from '../navigation/Sidebar'
import { Header } from '../navigation/Header'
import { BackgroundProvider } from '../backgrounds'
import { WorkspaceThemeProvider } from '@/providers/WorkspaceThemeProvider'

import { cn } from '@/utils/cn'

export function DashboardLayout() {
  const location = useLocation()
  const [isIndexing, setIsIndexing] = useState(false)
  const [docStats, setDocStats] = useState({ total: 0, processed: 0 })
  const isChatRoute = location.pathname.startsWith('/chat')
  const isAdminRoute = location.pathname.startsWith('/admin')

  useEffect(() => {
    if (location.pathname && !location.pathname.startsWith('/auth')) {
      localStorage.setItem('raguard-last-page', location.pathname + location.search)
    }
  }, [location])

  useEffect(() => {
    let mounted = true
    let timer: ReturnType<typeof setTimeout> | null = null
    let inFlight = false

    const checkStatus = async () => {
      if (inFlight || !mounted || (typeof document !== 'undefined' && document.hidden)) {
        return
      }
      inFlight = true
      try {
        const { documentService } = await import('@/services/documentService')
        const docs = await documentService.listDocuments(1, 100)
        if (!mounted) return

        const processing = docs.items.some(
          (d) => d.status === 'processing' || d.status === 'pending'
        )
        const processedCount = docs.items.filter((d) => d.status === 'processed').length
        setIsIndexing(processing)
        setDocStats({ total: docs.items.length, processed: processedCount })

        // Adaptive polling:
        // - If actively indexing/processing: poll every 3 seconds to keep progress responsive.
        // - If idle: back off to 30 seconds to prevent unnecessary background server queries.
        if (mounted) {
          const nextDelay = processing ? 3000 : 30000
          timer = setTimeout(checkStatus, nextDelay)
        }
      } catch (e) {
        if (mounted) {
          // On network/service hiccup, back off gracefully
          timer = setTimeout(checkStatus, 30000)
        }
      } finally {
        inFlight = false
      }
    }

    checkStatus()

    // Resume immediately when tab becomes visible or on custom document activity
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        if (timer) clearTimeout(timer)
        checkStatus()
      }
    }
    const handleActivity = () => {
      if (timer) clearTimeout(timer)
      checkStatus()
    }

    window.addEventListener('visibilitychange', handleVisibilityChange)
    window.addEventListener('veritas:document-activity', handleActivity)

    return () => {
      mounted = false
      if (timer) clearTimeout(timer)
      window.removeEventListener('visibilitychange', handleVisibilityChange)
      window.removeEventListener('veritas:document-activity', handleActivity)
    }
  }, [])

  return (
    <WorkspaceThemeProvider>
      <div className="flex h-screen w-full overflow-hidden bg-background text-foreground selection:bg-primary/30 selection:text-primary">
        <BackgroundProvider type="grid" />
        <Sidebar />
        <div className="flex flex-1 flex-col overflow-hidden relative z-10">
          <Header />
          {isIndexing && (
            <div className="bg-primary/10 border-b border-primary/20 px-4 py-2 flex items-center justify-between text-sm">
              <div className="flex items-center gap-2 text-primary">
                <span className="relative flex h-2 w-2">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-primary"></span>
                </span>
                <span className="font-medium">Enterprise Knowledge Base</span>
                <span className="text-muted-foreground ml-2">Status: Preparing...</span>
              </div>
              <div className="text-muted-foreground">
                {docStats.processed} / {docStats.total} documents indexed
              </div>
            </div>
          )}
          <main className={cn(
            "flex-1 overflow-x-hidden bg-transparent",
            isChatRoute
              ? "flex flex-col min-h-0 overflow-hidden p-0"
              : isAdminRoute
              ? "overflow-y-auto px-2 py-3 sm:px-4 lg:px-5"
              : "overflow-y-auto px-4 py-6 sm:px-6 lg:px-8"
          )}>
            <div
              className={cn(
                "mx-auto w-full",
                isChatRoute
                  ? "h-full flex flex-col min-h-0 max-w-full"
                  : isAdminRoute
                  ? "max-w-full"
                  : "max-w-7xl"
              )}
            >
              <Outlet />
            </div>
          </main>
        </div>
      </div>
    </WorkspaceThemeProvider>
  )
}
