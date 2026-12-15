import { useState, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import {
  RefreshCw,
  FileText,
  BarChart3,
  TrendingUp,
  Search,
  Terminal,
} from 'lucide-react'
import { PageTransition } from '@/components/layouts'
import { PageHeader } from '@/components/common/PageHeader'
import { ReportExportDialog } from '@/components/analytics/ReportExportDialog'
import { analyticsService } from '@/services/analyticsService'
import { workspaceTabPanelVariants } from '@/motion'
import { useAuthStore, selectUser } from '@/stores/authStore'
import {
  getReliabilityPreferences,
  saveReliabilityPreferences,
} from '@/utils/reliabilityPreferences'
import type {
  QueryTraceDetailDTO,
  QuerySandboxResponseDTO,
} from '@/types'
import {
  OverviewTab,
  TrendsPerformanceTab,
  QueryExplorerTab,
  DiagnosticSandboxTab,
  ForensicTraceDrawer,
} from './components'

type TabType = 'overview' | 'trends' | 'explorer' | 'sandbox'

export function ReliabilityDashboardPage() {
  const [searchParams, setSearchParams] = useSearchParams()

  // Read active tab from URL query params (default: 'overview')
  const currentTabParam = searchParams.get('tab')
  const activeTab: TabType =
    currentTabParam === 'trends' ||
    currentTabParam === 'explorer' ||
    currentTabParam === 'sandbox'
      ? currentTabParam
      : 'overview'

  const setActiveTab = (tab: TabType) => {
    const next = new URLSearchParams(searchParams)
    next.set('tab', tab)
    setSearchParams(next)
  }

  // Deep-linked trace inspection
  const deepLinkedTraceId = searchParams.get('traceId') || searchParams.get('query_id')
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(deepLinkedTraceId)
  const [selectedTraceData, setSelectedTraceData] = useState<QueryTraceDetailDTO | null>(null)
  const [isDrawerOpen, setIsDrawerOpen] = useState(Boolean(deepLinkedTraceId))

  // Sync state if URL changes
  useEffect(() => {
    if (deepLinkedTraceId) {
      setSelectedTraceId(deepLinkedTraceId)
      setSelectedTraceData(null)
      setIsDrawerOpen(true)
    }
  }, [deepLinkedTraceId])

  const handleOpenTrace = (correlationId: string, initialData?: QueryTraceDetailDTO) => {
    setSelectedTraceId(correlationId)
    setSelectedTraceData(initialData || null)
    setIsDrawerOpen(true)
    const next = new URLSearchParams(searchParams)
    next.set('traceId', correlationId)
    setSearchParams(next)
  }

  const handleCloseDrawer = () => {
    setIsDrawerOpen(false)
    setSelectedTraceId(null)
    setSelectedTraceData(null)
    const next = new URLSearchParams(searchParams)
    next.delete('traceId')
    next.delete('query_id')
    setSearchParams(next)
  }

  const user = useAuthStore(selectUser)
  const userId = user?.id || null
  const prevUserIdRef = useRef<string | null>(userId)

  // Filters & Pagination initialized from user preferences
  const [timeInterval, setTimeInterval] = useState<'hourly' | 'daily' | 'weekly'>(() => {
    const initialUser = useAuthStore.getState().user
    return getReliabilityPreferences(initialUser?.id).interval
  })
  const [page, setPage] = useState(1)
  const [outcomeFilter, setOutcomeFilter] = useState<string | undefined>(undefined)
  const [autoRefresh, setAutoRefresh] = useState<boolean>(() => {
    const initialUser = useAuthStore.getState().user
    return getReliabilityPreferences(initialUser?.id).liveSync
  })
  const [isExportOpen, setIsExportOpen] = useState(false)

  // Synchronize state when authenticated user identity changes (e.g. login/logout/user-switch)
  useEffect(() => {
    if (userId !== prevUserIdRef.current) {
      prevUserIdRef.current = userId
      const prefs = getReliabilityPreferences(userId)
      setTimeInterval(prefs.interval)
      setAutoRefresh(prefs.liveSync)
      setPage(1)
    }
  }, [userId])

  const handleTimeIntervalChange = (t: 'hourly' | 'daily' | 'weekly') => {
    setTimeInterval(t)
    setPage(1)
    saveReliabilityPreferences(userId, { interval: t })
  }

  const handleAutoRefreshToggle = () => {
    const nextVal = !autoRefresh
    setAutoRefresh(nextVal)
    saveReliabilityPreferences(userId, { liveSync: nextVal })
  }

  const queryClient = useQueryClient()

  // 1. Core analytics metrics (cached with 60s stale time)
  const {
    data: coreData,
    isLoading: isCoreLoading,
    isFetching: isCoreFetching,
  } = useQuery({
    queryKey: ['reliability-core-metrics'],
    queryFn: async () => {
      const [sr, lat, conf, search] = await Promise.all([
        analyticsService.getSuccessRate(),
        analyticsService.getLatencyAnalytics(),
        analyticsService.getConfidenceAnalytics(),
        analyticsService.getSearchAnalytics(),
      ])
      return { sr, lat, conf, search }
    },
    staleTime: 60 * 1000,
    refetchInterval: autoRefresh ? 15000 : false,
  })

  // 2. Trends & historical scores (keyed by timeInterval, cached 60s)
  const {
    data: trendsGroup,
    isLoading: isTrendsLoading,
    isFetching: isTrendsFetching,
  } = useQuery({
    queryKey: ['reliability-trends', timeInterval],
    queryFn: async () => {
      const [trends, relHistory, relTrends] = await Promise.all([
        analyticsService.getQueryTrends(timeInterval),
        analyticsService.getReliabilityHistory(timeInterval),
        analyticsService.getReliabilityTrends(),
      ])
      return { trends, relHistory, relTrends }
    },
    staleTime: 60 * 1000,
    refetchInterval: autoRefresh ? 15000 : false,
  })

  // 3. Query history (keyed by page, outcomeFilter, cached 30s)
  const {
    data: historyData,
    isLoading: isHistoryLoading,
    isFetching: isHistoryFetching,
  } = useQuery({
    queryKey: ['reliability-history', page, outcomeFilter],
    queryFn: () => analyticsService.getQueryHistory(page, 20, outcomeFilter),
    staleTime: 30 * 1000,
    refetchInterval: autoRefresh ? 15000 : false,
  })

  const isLoading = isCoreLoading || isTrendsLoading || isHistoryLoading
  const isRefreshing = isCoreFetching || isTrendsFetching || isHistoryFetching

  const handleRefreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['reliability-core-metrics'] })
    queryClient.invalidateQueries({ queryKey: ['reliability-trends'] })
    queryClient.invalidateQueries({ queryKey: ['reliability-history'] })
  }

  const successRate = coreData?.sr ?? null
  const latency = coreData?.lat ?? null
  const confidence = coreData?.conf ?? null
  const searchAnalytics = coreData?.search ?? null

  const trends = trendsGroup?.trends ?? null
  const relHistory = trendsGroup?.relHistory ?? null
  const relTrends = trendsGroup?.relTrends ?? null

  const historyItems = historyData?.items ?? []
  const historyTotal = historyData?.total ?? 0

  // Derive latest reliability score & moving average (honest null when no data exists)
  const latestScore =
    relHistory && relHistory.scores.length > 0
      ? relHistory.scores[relHistory.scores.length - 1]
      : successRate && successRate.total_queries > 0
      ? successRate.success_rate_percentage
      : null

  const latestMovingAvg =
    relHistory && relHistory.moving_average_scores.length > 0
      ? relHistory.moving_average_scores[relHistory.moving_average_scores.length - 1]
      : latestScore

  const tabs = [
    { id: 'overview' as const, label: 'Overview', icon: BarChart3 },
    { id: 'trends' as const, label: 'Trends & Performance', icon: TrendingUp },
    { id: 'explorer' as const, label: 'Query Explorer', icon: Search },
    { id: 'sandbox' as const, label: 'Diagnostic Sandbox', icon: Terminal },
  ]

  return (
    <PageTransition variant="workspace" className="relative">
      {/* Subtle Cinematic Command Ambient Aura */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-6 inset-x-0 h-72 overflow-hidden -z-10"
      >
        <div className="absolute -top-24 left-1/4 w-[420px] h-[240px] rounded-full bg-primary/[0.06] blur-[90px]" />
        <div className="absolute -top-20 right-1/4 w-[360px] h-[220px] rounded-full bg-sky-500/[0.045] blur-[90px]" />
      </div>

      {/* Top Header */}
      <div className="relative rounded-2xl border border-border/60 bg-card/80 backdrop-blur-md px-5 py-5 sm:px-6 mb-6 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_8px_24px_-12px_rgba(15,23,42,0.08)] dark:shadow-[0_2px_12px_-4px_rgba(0,0,0,0.45)] overflow-hidden">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-0 inset-x-0 h-px bg-gradient-to-r from-primary/40 via-primary/15 to-transparent"
        />
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <PageHeader
            title="AI Reliability & Diagnostics Console"
            description="Authoritative observability into pre-generation confidence, verification telemetry, forensic traces, and pipeline diagnostics."
          />

          <div className="flex flex-wrap items-center gap-2">
            {/* Interval Selector */}
            <div className="flex items-center gap-1 bg-background/70 p-1 rounded-xl border border-border/60 shadow-xs">
              {(['hourly', 'daily', 'weekly'] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => handleTimeIntervalChange(t)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold capitalize transition-colors ${
                    timeInterval === t
                      ? 'bg-primary text-primary-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>

            {/* Auto refresh button */}
            <button
              onClick={handleAutoRefreshToggle}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border transition-all shadow-xs ${
                autoRefresh
                  ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30'
                  : 'bg-background/70 text-muted-foreground border-border/60 hover:text-foreground'
              }`}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${autoRefresh ? 'animate-spin' : ''}`} />
              {autoRefresh ? 'Live Sync 15s' : 'Live Sync Off'}
            </button>

            {/* Manual Refresh */}
            <button
              onClick={handleRefreshAll}
              disabled={isLoading || isRefreshing}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 disabled:opacity-50 transition-colors shadow-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
              Refresh
            </button>

            {/* Export Report Button */}
            <button
              onClick={() => setIsExportOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-primary/10 text-primary border border-primary/30 hover:bg-primary hover:text-primary-foreground transition-all shadow-xs"
            >
              <FileText className="h-3.5 w-3.5" />
              Export Audit Report
            </button>
          </div>
        </div>
      </div>

      {/* Navigation Tabs Bar */}
      <div className="flex items-center border-b border-border/60 mb-6 gap-2 overflow-x-auto">
        {tabs.map((tab) => {
          const Icon = tab.icon
          const isActive = activeTab === tab.id
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-bold border-b-2 transition-all cursor-pointer whitespace-nowrap rounded-t-lg ${
                isActive
                  ? 'border-primary text-primary bg-primary/5'
                  : 'border-transparent text-muted-foreground hover:text-foreground hover:border-border/60'
              }`}
            >
              <Icon className="h-4 w-4" />
              <span>{tab.label}</span>
            </button>
          )
        })}
      </div>

      {/* Tab Panels */}
      <motion.div
        key={activeTab}
        variants={workspaceTabPanelVariants}
        initial="initial"
        animate="animate"
      >
          {activeTab === 'overview' && (
            <OverviewTab
              latestScore={latestScore}
              latestMovingAvg={latestMovingAvg}
              successRate={successRate}
              latency={latency}
              relTrends={relTrends}
              historyItems={historyItems}
              historyTotal={historyTotal}
              page={page}
              pageSize={20}
              isLoading={isLoading}
              outcomeFilter={outcomeFilter}
              selectedTraceId={selectedTraceId}
              onPageChange={(newPage) => setPage(newPage)}
              onOutcomeFilterChange={(outcome) => {
                setOutcomeFilter(outcome)
                setPage(1)
              }}
              onSelectTrace={(corrId) => handleOpenTrace(corrId)}
            />
          )}

          {activeTab === 'trends' && (
            <TrendsPerformanceTab
              relTrends={relTrends}
              trends={trends}
              confidence={confidence}
              successRate={successRate}
              searchAnalytics={searchAnalytics}
              isLoading={isLoading}
            />
          )}

          {activeTab === 'explorer' && (
            <QueryExplorerTab
              items={historyItems}
              total={historyTotal}
              page={page}
              pageSize={20}
              isLoading={isLoading}
              outcomeFilter={outcomeFilter}
              selectedTraceId={selectedTraceId}
              onPageChange={(newPage) => setPage(newPage)}
              onOutcomeFilterChange={(outcome) => {
                setOutcomeFilter(outcome)
                setPage(1)
              }}
              onSelectTrace={(corrId) => handleOpenTrace(corrId)}
            />
          )}

          {activeTab === 'sandbox' && (
            <DiagnosticSandboxTab
              onInspectTrace={(res: QuerySandboxResponseDTO) =>
                handleOpenTrace(res.correlation_id, res.trace_detail)
              }
            />
          )}
        </motion.div>

      {/* Forensic Trace Drawer (Accessible from any tab, deep-linkable) */}
      <ForensicTraceDrawer
        isOpen={isDrawerOpen}
        onClose={handleCloseDrawer}
        correlationId={selectedTraceId}
        initialTrace={selectedTraceData}
      />

      <ReportExportDialog isOpen={isExportOpen} onClose={() => setIsExportOpen(false)} />
    </PageTransition>
  )
}
