import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  HardDrive,
  HelpCircle,
  Layers,
  RefreshCw,
  Server,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { get } from '@/api/wrapper'
import { cn } from '@/utils/cn'

type ServiceState = 'healthy' | 'degraded' | 'unhealthy' | 'unknown'

interface DependencyHealth {
  name: string
  status: string
  latency_ms?: number | null
  error?: string | null
  info?: Record<string, unknown> | null
}

interface DetailedHealthResponse {
  status: string
  version: string
  environment: string
  timestamp?: string
  dependencies: DependencyHealth[]
}

interface ServiceCardItem {
  id: string
  label: string
  subtitle: string
  state: ServiceState
  latencyMs?: number | null
  detail?: string | null
  error?: string | null
  icon: typeof Server
}

function normalizeState(raw?: string | null): ServiceState {
  const val = (raw || '').toLowerCase().trim()
  if (val === 'healthy' || val === 'ready' || val === 'alive') return 'healthy'
  if (val === 'degraded' || val === 'not_initialized') return 'degraded'
  if (val === 'unhealthy' || val === 'error' || val === 'critical') return 'unhealthy'
  return 'unknown'
}

const STATE_BADGE: Record<
  ServiceState,
  { label: string; dot: string; badge: string; icon: typeof CheckCircle2 }
> = {
  healthy: {
    label: 'Healthy',
    dot: 'bg-emerald-500',
    badge: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-600/25',
    icon: CheckCircle2,
  },
  degraded: {
    label: 'Degraded',
    dot: 'bg-amber-500',
    badge: 'bg-amber-500/10 text-amber-700 dark:text-amber-400 border-amber-600/25',
    icon: AlertTriangle,
  },
  unhealthy: {
    label: 'Unhealthy',
    dot: 'bg-rose-500',
    badge: 'bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-600/25',
    icon: XCircle,
  },
  unknown: {
    label: 'Unknown',
    dot: 'bg-slate-400',
    badge: 'bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-500/25',
    icon: HelpCircle,
  },
}

const SERVICE_DEFINITIONS: Array<{
  id: string
  depName: string
  label: string
  subtitle: string
  icon: typeof Server
}> = [
  {
    id: 'postgresql',
    depName: 'postgresql',
    label: 'PostgreSQL & PgBouncer',
    subtitle: 'Primary relational store and connection pooler',
    icon: Database,
  },
  {
    id: 'redis',
    depName: 'redis',
    label: 'Redis Cache & Broker',
    subtitle: 'Rate-limiting, caching, and Celery task broker',
    icon: Layers,
  },
  {
    id: 'qdrant',
    depName: 'qdrant',
    label: 'Qdrant Vector Store',
    subtitle: 'Tenant-isolated dense and sparse vector collections',
    icon: Cpu,
  },
  {
    id: 'object_storage',
    depName: 'object_storage',
    label: 'Object Storage',
    subtitle: 'Document blob storage (MinIO / local storage backend)',
    icon: HardDrive,
  },
  {
    id: 'celery_workers',
    depName: 'celery_workers',
    label: 'Celery Workers',
    subtitle: 'Background ingestion and embedding workers',
    icon: Activity,
  },
  {
    id: 'llm_provider',
    depName: 'llm_provider',
    label: 'LLM Provider',
    subtitle: 'Generation circuit breakers and provider readiness',
    icon: ShieldCheck,
  },
  {
    id: 'embedding_provider',
    depName: 'embedding_provider',
    label: 'Embedding Provider',
    subtitle: 'Vector embedding runtime configuration',
    icon: Cpu,
  },
]

export function InfrastructureStatusPage() {
  const [health, setHealth] = useState<DetailedHealthResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [requestError, setRequestError] = useState<string | null>(null)
  const [lastChecked, setLastChecked] = useState<string | null>(null)

  const fetchStatus = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setRequestError(null)
    try {
      const data = await get<DetailedHealthResponse>('/health/detailed', undefined, signal)
      setHealth(data)
      setLastChecked(new Date().toLocaleTimeString())
    } catch (err: unknown) {
      const message =
        err instanceof Error && err.message
          ? err.message
          : 'Unable to reach infrastructure health endpoint.'
      setRequestError(message)
      setHealth(null)
      setLastChecked(new Date().toLocaleTimeString())
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    fetchStatus(controller.signal)
    return () => controller.abort()
  }, [fetchStatus])

  const services: ServiceCardItem[] = useMemo(() => {
    const depMap = new Map<string, DependencyHealth>()
    if (health?.dependencies) {
      for (const dep of health.dependencies) {
        depMap.set(dep.name, dep)
      }
    }

    const apiCard: ServiceCardItem = {
      id: 'api',
      label: 'Backend API',
      subtitle: 'FastAPI application gateway',
      state: requestError
        ? 'unhealthy'
        : health
          ? normalizeState(health.status)
          : 'unknown',
      detail: health ? `v${health.version} (${health.environment})` : null,
      error: requestError,
      icon: Server,
    }

    const downstreamCards: ServiceCardItem[] = SERVICE_DEFINITIONS.map((def) => {
      const dep = depMap.get(def.depName)
      if (!dep) {
        return {
          id: def.id,
          label: def.label,
          subtitle: def.subtitle,
          state: 'unknown',
          error: requestError ? 'Backend telemetry unavailable' : 'No live probe data returned',
          icon: def.icon,
        }
      }

      let detail: string | null = null
      if (def.depName === 'celery_workers' && dep.info && typeof dep.info.active_workers === 'number') {
        detail = `${dep.info.active_workers} active worker${dep.info.active_workers === 1 ? '' : 's'}`
      } else if (def.depName === 'object_storage' && dep.info && typeof dep.info.backend === 'string') {
        detail = `Backend: ${dep.info.backend}`
      }

      return {
        id: def.id,
        label: def.label,
        subtitle: def.subtitle,
        state: normalizeState(dep.status),
        latencyMs: dep.latency_ms,
        detail,
        error: dep.error ?? null,
        icon: def.icon,
      }
    })

    return [apiCard, ...downstreamCards]
  }, [health, requestError])

  const overallState: ServiceState = requestError
    ? 'unhealthy'
    : health
      ? normalizeState(health.status)
      : 'unknown'
  const overallStyle = STATE_BADGE[overallState]

  return (
    <div className="min-h-screen bg-background pt-28 pb-20">
      <div className="container mx-auto px-4 md:px-8 max-w-5xl">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-8 mb-8 border-b border-border/70">
          <div>
            <p className="text-xs font-mono font-semibold uppercase tracking-wider text-muted-foreground mb-2">
              Authorized Platform Telemetry
            </p>
            <h1 className="text-3xl md:text-4xl font-semibold tracking-tight text-foreground">
              Infrastructure Status
            </h1>
            <p className="text-sm text-muted-foreground mt-1.5">
              Live availability and dependency health reported by the Veritas RAG backend.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span
              className={cn(
                'inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-mono font-semibold',
                overallStyle.badge
              )}
            >
              <span className={cn('w-2 h-2 rounded-full', overallStyle.dot)} />
              <span>Overall: {overallStyle.label}</span>
            </span>

            <button
              type="button"
              onClick={() => fetchStatus()}
              disabled={loading}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg border border-border bg-surface text-xs font-medium text-foreground hover:border-primary/40 transition-colors disabled:opacity-60"
            >
              <RefreshCw className={cn('w-3.5 h-3.5', loading && 'animate-spin')} />
              <span>{loading ? 'Checking...' : 'Refresh'}</span>
            </button>
          </div>
        </div>

        {/* Last Checked Bar */}
        <div className="flex items-center justify-between text-xs font-mono text-muted-foreground mb-6">
          <div className="inline-flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5" />
            <span>Last checked: {lastChecked ?? 'Checking...'}</span>
          </div>
          <span>Source: /api/v1/health/detailed</span>
        </div>

        {/* Service Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {services.map((svc) => {
            const style = STATE_BADGE[svc.state]
            const Icon = svc.icon
            const StatusIcon = style.icon

            return (
              <div
                key={svc.id}
                className={cn(
                  'rounded-2xl border bg-surface p-5 shadow-xs transition-colors',
                  svc.state === 'unhealthy'
                    ? 'border-rose-500/40'
                    : svc.state === 'degraded'
                      ? 'border-amber-500/40'
                      : 'border-border/80'
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="w-9 h-9 rounded-xl bg-muted/60 border border-border/60 flex items-center justify-center text-foreground shrink-0">
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <h2 className="text-base font-semibold text-foreground leading-snug">
                        {svc.label}
                      </h2>
                      <p className="text-xs text-muted-foreground mt-0.5">{svc.subtitle}</p>
                    </div>
                  </div>

                  <span
                    className={cn(
                      'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs font-mono font-medium shrink-0',
                      style.badge
                    )}
                  >
                    <StatusIcon className="w-3.5 h-3.5" />
                    <span>{style.label}</span>
                  </span>
                </div>

                {(svc.latencyMs != null || svc.detail) && (
                  <div className="mt-4 pt-3 border-t border-border/50 flex flex-wrap items-center gap-4 text-xs font-mono text-muted-foreground">
                    {svc.latencyMs != null && <span>Latency: {svc.latencyMs} ms</span>}
                    {svc.detail && <span>{svc.detail}</span>}
                  </div>
                )}

                {svc.error && (
                  <div className="mt-3 rounded-xl bg-rose-500/5 border border-rose-500/20 px-3 py-2 text-xs text-rose-700 dark:text-rose-400 break-words">
                    {svc.error}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
