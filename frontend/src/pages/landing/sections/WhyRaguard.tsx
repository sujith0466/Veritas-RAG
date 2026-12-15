import { memo, useRef } from 'react'
import { CheckCircle2, XCircle, Sparkles, AlertTriangle, ArrowRight } from 'lucide-react'
import { motion, useReducedMotion, useTransform, type MotionValue } from 'framer-motion'
import { SectionHeading } from '@/components/landing/SectionHeading'
import { FadeUp } from '@/components/motion/FadeUp'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { useLayeredScrollProgress } from '@/pages/landing/components/LayeredSection'
import { cn } from '@/utils/cn'

type CapabilityId =
  | 'retrieval'
  | 'generation'
  | 'attribution'
  | 'pipeline'
  | 'observability'
  | 'security'

interface ComparisonRow {
  id: CapabilityId
  category: string
  traditional: {
    title: string
    description: string
  }
  raguard: {
    title: string
    description: string
    highlight: string
  }
}

const COMPARISON_DATA: ComparisonRow[] = [
  {
    id: 'retrieval',
    category: 'Search & Context',
    traditional: {
      title: 'Basic Retrieval',
      description:
        'Single-source dense vector search susceptible to semantic drift and lost keyword precision.',
    },
    raguard: {
      title: 'Hybrid Retrieval',
      description:
        'Fused dense embeddings and sparse BM25 with reciprocal rank fusion for high-precision recall.',
      highlight: 'Dense + BM25 Fusion',
    },
  },
  {
    id: 'generation',
    category: 'Response Accuracy',
    traditional: {
      title: 'Generic Responses',
      description:
        'Unchecked language generation prone to hallucinations, tone drift, and ungrounded fabrications.',
    },
    raguard: {
      title: 'Grounded Responses',
      description:
        'Token-level factual grounding guaranteed against retrieved context with active hallucination suppression.',
      highlight: 'Zero-Hallucination Guard',
    },
  },
  {
    id: 'attribution',
    category: 'Traceability',
    traditional: {
      title: 'Limited Explainability',
      description:
        'Black-box answers with no traceable passage lineage or inspectable source citations.',
    },
    raguard: {
      title: 'Source Attribution',
      description:
        'Granular passage-level citations with cryptographic chunk provenance and relevance scores.',
      highlight: 'Cryptographic Lineage',
    },
  },
  {
    id: 'pipeline',
    category: 'Execution Pipeline',
    traditional: {
      title: 'Static Pipelines',
      description:
        'Rigid linear execution without runtime fallback logic when retrieved context is irrelevant.',
    },
    raguard: {
      title: 'Reflection Engine',
      description:
        'Self-correcting feedback loops with autonomous query reformulations and fallback circuits.',
      highlight: 'Self-Correcting Loops',
    },
  },
  {
    id: 'observability',
    category: 'Telemetry & Ops',
    traditional: {
      title: 'Minimal Monitoring',
      description:
        'Blind inference calls without real-time faithfulness tracking or latency SLO visibility.',
    },
    raguard: {
      title: 'Reliability Dashboard',
      description:
        'Real-time telemetry, faithfulness scoring, token budgets, and operational SLO tracking.',
      highlight: 'Live Telemetry & SLOs',
    },
  },
  {
    id: 'security',
    category: 'Governance & Access',
    traditional: {
      title: 'Basic Security',
      description:
        'Single-tenant or shared-namespace storage with missing compliance audit trails.',
    },
    raguard: {
      title: 'Enterprise RBAC & Audit Logs',
      description:
        'Multi-tenant isolation, cryptographic audit trails, role-based controls, and webhook security.',
      highlight: 'Strict Multi-Tenancy',
    },
  },
]

function CapabilityDiagram({ id }: { id: CapabilityId }) {
  const cls =
    'w-8 h-4 shrink-0 text-primary/75 transition-colors duration-150 group-hover:text-primary group-focus-within:text-primary'

  switch (id) {
    case 'retrieval':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <path d="M2 5h14l8 5M2 15h14l8-5M24 10h16" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <circle cx="24" cy="10" r="2.2" fill="currentColor" />
          <circle cx="40" cy="10" r="2" fill="currentColor" />
        </svg>
      )
    case 'generation':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <rect x="2" y="4" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.3" />
          <path d="M14 10h12" stroke="currentColor" strokeWidth="1.4" strokeDasharray="2.5 2" />
          <path d="M28 5.5l10 4.5-10 4.5V5.5Z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        </svg>
      )
    case 'attribution':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <circle cx="7" cy="10" r="3" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="22" cy="10" r="3" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="37" cy="10" r="3" fill="currentColor" />
          <path d="M10 10h9M25 10h9" stroke="currentColor" strokeWidth="1.3" />
        </svg>
      )
    case 'pipeline':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <path d="M8 10a7 7 0 0 1 13-3.5M36 10a7 7 0 0 1-13 3.5" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
          <path d="M19 6.5h3.5V3M25 13.5h-3.5V17" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )
    case 'observability':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <path d="M4 16V11M12 16V7M20 16V9M28 16V4M36 16V8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      )
    case 'security':
      return (
        <svg viewBox="0 0 44 20" fill="none" className={cls} aria-hidden="true">
          <path d="M22 2.5l9 3.5v4.8c0 4-3.7 6.8-9 8-5.3-1.2-9-4-9-8V6l9-3.5Z" stroke="currentColor" strokeWidth="1.35" />
          <path d="M19 10.2l2.1 2.1 4-4" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )
  }
}

interface ComparisonRowPairProps {
  row: ComparisonRow
  index: number
  smoothProgress: MotionValue<number>
  enable3D: boolean
}

const ComparisonRowPair = memo(function ComparisonRowPair({
  row,
  index,
  smoothProgress,
  enable3D,
}: ComparisonRowPairProps) {
  // Continuous bidirectional timeline:
  // - Entrance (sequentially Row 1 -> Row 6): [0.07 + i*0.048 .. +0.14]
  // - Settled plateau: [0.45 .. 0.60]
  // - Exit (reverse order Row 6 -> Row 1): [0.60 + (5 - i)*0.045 .. +0.14]
  const enterStart = 0.07 + index * 0.048
  const enterEnd = enterStart + 0.14
  const exitStart = 0.60 + (5 - index) * 0.045
  const exitEnd = Math.min(0.97, exitStart + 0.14)

  const timeline = [enterStart, enterEnd, exitStart, exitEnd]

  const pairOpacity = useTransform(smoothProgress, timeline, [0.04, 1, 1, 0.04])
  const pairY = useTransform(smoothProgress, timeline, [22, 0, 0, -16])
  const pairZ = useTransform(smoothProgress, timeline, [-56, 0, 0, -48])
  const pairScale = useTransform(smoothProgress, timeline, [0.93, 1, 1, 0.93])
  const pairRotateX = useTransform(smoothProgress, timeline, [index % 2 === 0 ? 5 : 3.5, 0, 0, -3.5])
  const tradX = useTransform(smoothProgress, timeline, [-180, 0, 0, -180])
  const veritasX = useTransform(smoothProgress, timeline, [180, 0, 0, 180])
  const tradRotateY = useTransform(smoothProgress, timeline, [7, 0, 0, 7])
  const veritasRotateY = useTransform(smoothProgress, timeline, [-7, 0, 0, -7])
  const bridgeTimeline = [enterStart + 0.04, enterEnd, exitStart, exitEnd - 0.02]
  const bridgeScaleX = useTransform(smoothProgress, bridgeTimeline, [0, 1, 1, 0])
  const bridgeOpacity = useTransform(smoothProgress, bridgeTimeline, [0, 1, 1, 0])

  return (
    <motion.div
      role="row"
      style={
        enable3D
          ? {
              y: pairY,
              z: pairZ,
              scale: pairScale,
              rotateX: pairRotateX,
              opacity: pairOpacity,
              transformPerspective: 1300,
              backfaceVisibility: 'hidden',
            }
          : undefined
      }
      className="group grid grid-cols-1 lg:grid-cols-[1fr_84px_1fr] xl:grid-cols-[1fr_112px_1fr] gap-3 lg:gap-0 items-stretch"
    >
      {/* Left Cell: Traditional RAG (Solid warm-neutral / amber-tinted surface) */}
      <motion.div
        role="cell"
        tabIndex={0}
        style={
          enable3D
            ? {
                x: tradX,
                rotateY: tradRotateY,
                transformPerspective: 1200,
                backfaceVisibility: 'hidden',
              }
            : undefined
        }
        className={cn(
          'h-full rounded-xl border px-4 py-3.5 transition-colors duration-150 outline-none focus-visible:ring-2 focus-visible:ring-amber-600/50',
          'bg-[#faf7f2] dark:bg-[#191815] border-amber-900/15 dark:border-amber-500/20 shadow-xs',
          'group-hover:border-amber-800/35 group-focus-within:border-amber-800/35'
        )}
      >
        <div className="flex items-start gap-3">
          <div className="mt-0.5 p-1 rounded-full bg-amber-500/15 border border-amber-600/25 text-amber-700 dark:text-amber-400 shrink-0">
            <XCircle className="w-3.5 h-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-xs sm:text-sm text-foreground tracking-tight">
                {row.traditional.title}
              </span>
              <span className="text-[10px] font-mono font-medium text-slate-600 dark:text-slate-300 uppercase tracking-wider shrink-0">
                {row.category}
              </span>
            </div>
            <p className="text-[11px] sm:text-xs text-slate-700 dark:text-slate-200/90 mt-1 leading-relaxed">
              {row.traditional.description}
            </p>
          </div>
        </div>
      </motion.div>

      {/* Center Architectural Bridge with Subtle Directional Flow */}
      <motion.div
        aria-hidden="true"
        style={enable3D ? { opacity: bridgeOpacity } : undefined}
        className="hidden lg:flex items-center justify-center relative px-2"
      >
        <motion.div
          style={enable3D ? { scaleX: bridgeScaleX } : undefined}
          className="w-full h-[1.5px] origin-center bg-gradient-to-r from-amber-600/35 via-primary/50 to-primary/70 transition-opacity duration-200 group-hover:opacity-100 group-focus-within:opacity-100"
        />
        <div className="absolute w-7 h-7 rounded-full border border-primary/30 bg-surface text-primary shadow-xs flex items-center justify-center transition-transform duration-200 group-hover:bg-primary group-hover:text-primary-foreground group-hover:border-primary group-hover:scale-110 group-focus-within:bg-primary group-focus-within:text-primary-foreground group-focus-within:border-primary">
          <ArrowRight
            className={cn(
              'w-3.5 h-3.5',
              enable3D && 'why-arrow-flow motion-reduce:animate-none'
            )}
          />
        </div>
      </motion.div>

      {/* Right Cell: Veritas RAG (Equally solid cool-teal neutral surface) */}
      <motion.div
        role="cell"
        tabIndex={0}
        style={
          enable3D
            ? {
                x: veritasX,
                rotateY: veritasRotateY,
                transformPerspective: 1200,
                backfaceVisibility: 'hidden',
              }
            : undefined
        }
        className={cn(
          'h-full rounded-xl border px-4 py-3.5 transition-colors duration-150 outline-none focus-visible:ring-2 focus-visible:ring-primary',
          'bg-[#f2fbf9] dark:bg-[#131d1c] border-primary/25 shadow-xs',
          'group-hover:border-primary/50 group-focus-within:border-primary/50'
        )}
      >
        <div className="flex items-start gap-3">
          <div className="mt-0.5 p-1 rounded-full bg-primary/15 border border-primary/30 text-primary shrink-0">
            <CheckCircle2 className="w-3.5 h-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2 flex-wrap sm:flex-nowrap">
              <div className="flex items-center gap-2 min-w-0">
                <span className="font-semibold text-xs sm:text-sm text-foreground tracking-tight">
                  {row.raguard.title}
                </span>
                <CapabilityDiagram id={row.id} />
              </div>
              <span className="text-[9px] sm:text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-primary/10 text-primary border border-primary/20 shrink-0">
                {row.raguard.highlight}
              </span>
            </div>
            <p className="text-[11px] sm:text-xs text-slate-700 dark:text-slate-200/90 mt-1 leading-relaxed">
              {row.raguard.description}
            </p>
          </div>
        </div>
      </motion.div>
    </motion.div>
  )
})

export function WhyRaguard() {
  const sectionRef = useRef<HTMLElement>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enable3D = isDesktop && !shouldReduceMotion && !prefersReducedMotion

  const smoothProgress = useLayeredScrollProgress(sectionRef, enable3D)

  // Headers enter from opposite sides [0.04 -> 0.17], stay settled, then retract on exit [0.83 -> 0.96]
  const headerTimeline = [0.04, 0.17, 0.83, 0.96]
  const headerOpacity = useTransform(smoothProgress, headerTimeline, [0.06, 1, 1, 0.06])
  const headerZ = useTransform(smoothProgress, headerTimeline, [-48, 0, 0, -48])
  const headerScale = useTransform(smoothProgress, headerTimeline, [0.95, 1, 1, 0.95])
  const tradHeaderX = useTransform(smoothProgress, headerTimeline, [-160, 0, 0, -160])
  const veritasHeaderX = useTransform(smoothProgress, headerTimeline, [160, 0, 0, 160])
  const tradHeaderRotateY = useTransform(smoothProgress, headerTimeline, [6, 0, 0, 6])
  const veritasHeaderRotateY = useTransform(smoothProgress, headerTimeline, [-6, 0, 0, -6])

  // Footer seals settle with Row 6 and retract first
  const footerTimeline = [0.36, 0.48, 0.58, 0.70]
  const footerOpacity = useTransform(smoothProgress, footerTimeline, [0.06, 1, 1, 0.06])
  const tradFooterX = useTransform(smoothProgress, footerTimeline, [-120, 0, 0, -120])
  const veritasFooterX = useTransform(smoothProgress, footerTimeline, [120, 0, 0, 120])

  // Subtle 3D spatial tilt of the comparison deck
  const planeRotateX = useTransform(smoothProgress, [0.02, 0.2, 0.8, 0.96], [3.5, 0, 0, -2.5])
  const planeScale = useTransform(smoothProgress, [0.02, 0.2, 0.8, 0.96], [0.97, 1, 1, 0.97])

  return (
    <section
      ref={sectionRef}
      aria-label="Why Veritas RAG"
      className="min-h-[110svh] md:min-h-[120svh] flex flex-col justify-center pt-12 pb-32 sm:pt-16 sm:pb-36 lg:pt-20 lg:pb-44 border-t border-border/80 relative z-10 overflow-hidden bg-transparent"
    >
      <div className="container mx-auto px-4 sm:px-6 lg:px-10 xl:px-12 max-w-[1400px] relative z-10">
        <style>{`
          @keyframes whyArrowFlow {
            0%, 100% { transform: translate3d(-1.5px, 0, 0); opacity: 0.78; }
            50% { transform: translate3d(2px, 0, 0); opacity: 1; }
          }
          .why-arrow-flow {
            animation: whyArrowFlow 2.6s ease-in-out infinite;
          }
          @media (prefers-reduced-motion: reduce) {
            .why-arrow-flow { animation: none !important; }
          }
        `}</style>
        <FadeUp yOffset={16} duration={0.45}>
          <div className="text-center mb-10 sm:mb-12">
            <div className="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-2xs font-mono font-semibold uppercase tracking-wider text-teal-200 bg-[#041016]/55 border border-teal-400/35 backdrop-blur-sm mb-3 shadow-[0_2px_10px_rgba(2,10,14,0.45)]">
              <Sparkles className="w-3 h-3 text-teal-300" />
              <span>The Reliability Advantage</span>
            </div>
            <SectionHeading
              title="Why Veritas RAG?"
              subtitle="Differentiate your infrastructure with enterprise-grade reliability."
              className="mb-0"
              titleClassName="text-slate-50 drop-shadow-[0_2px_10px_rgba(2,10,14,0.75)]"
              subtitleClassName="text-slate-200/95 drop-shadow-[0_1px_6px_rgba(2,10,14,0.8)]"
            />
          </div>
        </FadeUp>

        {/* ─── Cohesive 3D Spatial Comparison Columns (Direct over Approved Background) ─── */}
        <div style={enable3D ? { perspective: '1400px' } : undefined}>
          <motion.div
            role="table"
            aria-label="Traditional RAG versus Veritas RAG architectural comparison"
            style={
              enable3D
                ? {
                    rotateX: planeRotateX,
                    scale: planeScale,
                    transformStyle: 'preserve-3d',
                    backfaceVisibility: 'hidden',
                  }
                : undefined
            }
            className="space-y-3.5"
          >
            {/* Architectural Identity Headers */}
            <div
              role="row"
              className="grid grid-cols-1 lg:grid-cols-[1fr_84px_1fr] xl:grid-cols-[1fr_112px_1fr] gap-4 lg:gap-0 items-stretch"
            >
              {/* Traditional RAG Header (Enters from Left, Retracts Left) */}
              <motion.div
                role="columnheader"
                style={
                  enable3D
                    ? {
                        x: tradHeaderX,
                        z: headerZ,
                        scale: headerScale,
                        rotateY: tradHeaderRotateY,
                        opacity: headerOpacity,
                        transformPerspective: 1200,
                        backfaceVisibility: 'hidden',
                      }
                    : undefined
                }
                className="rounded-2xl border border-amber-900/20 dark:border-amber-500/20 bg-[#faf7f2] dark:bg-[#191815] p-5 shadow-xs"
              >
                <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-2xs font-mono font-semibold uppercase tracking-wider bg-amber-500/10 text-amber-800 dark:text-amber-300 border border-amber-600/25">
                  <AlertTriangle className="w-3 h-3 text-amber-600 dark:text-amber-400" />
                  <span>Legacy Architecture</span>
                </div>
                <h3 className="text-lg sm:text-xl font-bold text-slate-900 dark:text-slate-50 mt-2 tracking-tight">
                  Traditional RAG
                </h3>
                <p className="text-xs text-slate-700 dark:text-slate-200/90 mt-1 leading-relaxed">
                  First-generation vector retrieval pipelines built on single-pass inference and unconstrained generation.
                </p>
              </motion.div>

              <div className="hidden lg:block" aria-hidden="true" />

              {/* Veritas RAG Header (Enters from Right, Retracts Right) */}
              <motion.div
                role="columnheader"
                style={
                  enable3D
                    ? {
                        x: veritasHeaderX,
                        z: headerZ,
                        scale: headerScale,
                        rotateY: veritasHeaderRotateY,
                        opacity: headerOpacity,
                        transformPerspective: 1200,
                        backfaceVisibility: 'hidden',
                      }
                    : undefined
                }
                className="relative rounded-2xl border-2 border-primary/35 dark:border-primary/45 bg-[#f2fbf9] dark:bg-[#131d1c] p-5 shadow-sm overflow-hidden"
              >
                <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-primary via-champagne to-primary opacity-90" />
                <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-2xs font-mono font-semibold uppercase tracking-wider bg-primary/10 text-primary border border-primary/25 shadow-xs">
                  <span className="relative flex h-2 w-2 items-center justify-center">
                    <span className="h-1.5 w-1.5 rounded-full bg-primary" />
                    <span className="absolute inset-0 rounded-full ring-1 ring-primary/40" />
                  </span>
                  <span>Enterprise Reliability Standard</span>
                </div>
                <h3 className="text-lg sm:text-xl font-bold text-slate-900 dark:text-slate-50 mt-2 tracking-tight">
                  Veritas RAG
                </h3>
                <p className="text-xs text-slate-700 dark:text-slate-200/90 mt-1 leading-relaxed">
                  Self-correcting, verifiable knowledge platform designed for mission-critical enterprise workloads.
                </p>
              </motion.div>
            </div>

            {/* Progressive 6-Row Synchronized Paired Comparison */}
            <div className="flex flex-col gap-4 sm:gap-5">
              {COMPARISON_DATA.map((row, index) => (
                <ComparisonRowPair
                  key={row.id}
                  row={row}
                  index={index}
                  smoothProgress={smoothProgress}
                  enable3D={enable3D}
                />
              ))}
            </div>

            {/* Architectural Footer Seals */}
            <motion.div
              style={enable3D ? { opacity: footerOpacity } : undefined}
              className="grid grid-cols-1 lg:grid-cols-[1fr_84px_1fr] xl:grid-cols-[1fr_112px_1fr] gap-3 lg:gap-0 pt-1"
            >
              <motion.div
                style={enable3D ? { x: tradFooterX } : undefined}
                className="rounded-xl border border-amber-900/15 dark:border-amber-500/15 bg-[#faf7f2] dark:bg-[#191815] px-4 py-2.5 text-center"
              >
                <span className="text-2xs font-mono font-medium text-slate-700 dark:text-slate-200/90 uppercase tracking-wider">
                  Baseline Vector Ingestion Standard
                </span>
              </motion.div>
              <div className="hidden lg:block" aria-hidden="true" />
              <motion.div
                style={enable3D ? { x: veritasFooterX } : undefined}
                className="rounded-xl border border-primary/25 bg-[#f2fbf9] dark:bg-[#131d1c] px-4 py-2.5 flex items-center justify-between text-xs"
              >
                <span className="text-2xs font-mono text-primary font-semibold uppercase tracking-wider flex items-center gap-1.5">
                  <span className="h-1.5 w-1.5 rounded-full bg-primary" />
                  Self-Correcting Architecture
                </span>
                <span className="text-2xs font-mono font-medium text-slate-700 dark:text-slate-200/90">
                  100% Provenance & Attribution
                </span>
              </motion.div>
            </motion.div>
          </motion.div>
        </div>
      </div>
    </section>
  )
}
