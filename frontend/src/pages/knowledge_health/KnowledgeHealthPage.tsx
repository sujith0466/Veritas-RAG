import { PageTransition } from '@/components/layouts'
import { PageHeader } from '@/components/common/PageHeader'
import { KnowledgeHealthPanel } from '@/components/knowledge'

export function KnowledgeHealthPage() {
  return (
    <PageTransition variant="workspace" className="relative">
      {/* Subtle Cinematic Command Ambient Aura */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-6 inset-x-0 h-72 overflow-hidden -z-10"
      >
        <div className="absolute -top-24 left-1/4 w-[420px] h-[240px] rounded-full bg-primary/[0.06] blur-[90px]" />
        <div className="absolute -top-20 right-1/4 w-[360px] h-[220px] rounded-full bg-emerald-500/[0.04] blur-[90px]" />
      </div>

      <div className="relative rounded-2xl border border-border/60 bg-card/80 backdrop-blur-md px-5 py-5 sm:px-6 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_8px_24px_-12px_rgba(15,23,42,0.08)] dark:shadow-[0_2px_12px_-4px_rgba(0,0,0,0.45)] overflow-hidden">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-0 inset-x-0 h-px bg-gradient-to-r from-emerald-500/40 via-primary/20 to-transparent"
        />
        <PageHeader
          title="Knowledge Health & Lifecycle"
          description="Autonomous vector cluster synchronization, orphan sweep engines, count parity auditing, and zero-downtime model rotation (`ADR-M6-001`, `ADR-M6-002`)."
        />
      </div>
      <div className="mt-6">
        <KnowledgeHealthPanel />
      </div>
    </PageTransition>
  )
}
