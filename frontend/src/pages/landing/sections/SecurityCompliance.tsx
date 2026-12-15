import { memo, useRef } from 'react'
import { motion, useInView, useReducedMotion, useTransform, type MotionValue } from 'framer-motion'
import { Shield, Lock, FileKey, Server, Key, Eye, CheckCircle } from 'lucide-react'
import { SectionHeading } from '@/components/landing/SectionHeading'
import { FadeUp } from '@/components/motion/FadeUp'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { useLayeredScrollProgress } from '@/pages/landing/components/LayeredSection'
import { cn } from '@/utils/cn'

interface SecurityFeature {
  code: string
  label: string
  icon: typeof Key
  spanFull?: boolean
}

const SECURITY_FEATURES: SecurityFeature[] = [
  { code: '01', label: 'Granular RBAC', icon: Key },
  { code: '02', label: 'End-to-End Encryption', icon: Lock },
  { code: '03', label: 'Comprehensive Audit Logs', icon: FileKey },
  { code: '04', label: 'Strict Tenant Isolation', icon: Server },
  { code: '05', label: 'Secure Hybrid Retrieval', icon: Shield },
  { code: '06', label: '100% Explainability', icon: Eye },
  { code: '07', label: 'Enterprise Governance', icon: CheckCircle, spanFull: true },
]

interface SecurityTileProps {
  feature: SecurityFeature
  index: number
  smoothProgress: MotionValue<number>
  enable3D: boolean
}

const SecurityTile = memo(function SecurityTile({
  feature,
  index,
  smoothProgress,
  enable3D,
}: SecurityTileProps) {
  // Stage C (Assembly: 0.22 -> 0.46) -> Settled -> Stage D (Exit: 0.70 -> 0.94)
  // Tighter stagger ensures all 7 tiles (including 07) reach full opacity=1 together in the viewing window
  const enterStart = 0.22 + index * 0.02
  const enterEnd = enterStart + 0.12
  const exitStart = 0.70 + (6 - index) * 0.022
  const exitEnd = Math.min(0.95, exitStart + 0.12)
  const timeline = [enterStart, enterEnd, exitStart, exitEnd]

  const isRightCol = index % 2 === 1
  const initialX = feature.spanFull ? 0 : isRightCol ? 52 : 28
  const initialY = feature.spanFull ? 22 : 18

  const opacity = useTransform(smoothProgress, timeline, [0.15, 1, 1, 0.15])
  const x = useTransform(smoothProgress, timeline, [initialX, 0, 0, initialX])
  const y = useTransform(smoothProgress, timeline, [initialY, 0, 0, -16])
  const z = useTransform(smoothProgress, timeline, [-46, 0, 0, -40])
  const scale = useTransform(smoothProgress, timeline, [0.93, 1, 1, 0.94])

  const Icon = feature.icon

  return (
    <motion.div
      style={
        enable3D
          ? {
              opacity,
              x,
              y,
              z,
              scale,
              transformPerspective: 1200,
              backfaceVisibility: 'hidden',
            }
          : undefined
      }
      className={cn(feature.spanFull && 'sm:col-span-2')}
    >
      <div
        className={cn(
          'group relative flex items-center justify-between gap-3 rounded-xl border p-4 overflow-hidden',
          'bg-surface/90 dark:bg-surface/85 backdrop-blur-sm',
          'border-border/75 dark:border-white/15 shadow-xs',
          'transition-[transform,border-color,box-shadow,background-color] duration-200 ease-out',
          'hover:-translate-y-1 hover:border-primary/50 hover:bg-surface-elevated hover:shadow-[0_12px_28px_-10px_hsl(var(--primary)/0.22)]'
        )}
      >
        {/* Subtle top hairline accent on hover */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-0 inset-x-0 h-[1.5px] bg-gradient-to-r from-transparent via-primary/50 to-transparent opacity-0 transition-opacity duration-200 group-hover:opacity-100"
        />

        <div className="flex items-center gap-3.5 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-primary/10 border border-primary/20 flex items-center justify-center text-primary shrink-0 transition-transform duration-200 group-hover:scale-110 group-hover:bg-primary/15 group-hover:border-primary/40">
            <Icon className="w-4.5 h-4.5" />
          </div>
          <span className="font-semibold text-foreground text-sm tracking-tight truncate">
            {feature.label}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className="text-[10px] font-mono text-muted-foreground/75 group-hover:text-primary transition-colors">
            {feature.code}
          </span>
          <span className="w-1.5 h-1.5 rounded-full bg-primary/35 group-hover:bg-primary transition-colors" />
        </div>
      </div>
    </motion.div>
  )
})

export function SecurityCompliance() {
  const sectionRef = useRef<HTMLElement>(null)
  const isInView = useInView(sectionRef, { margin: '150px 0px' })
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enable3D = isDesktop && !shouldReduceMotion && !prefersReducedMotion

  const smoothProgress = useLayeredScrollProgress(sectionRef, enable3D)

  // Stage C narrative reveal & Stage D exit
  const narrativeTimeline = [0.22, 0.40, 0.72, 0.92]
  const narrativeOpacity = useTransform(smoothProgress, narrativeTimeline, [0.08, 1, 1, 0.08])
  const narrativeX = useTransform(smoothProgress, narrativeTimeline, [-52, 0, 0, -44])
  const narrativeY = useTransform(smoothProgress, narrativeTimeline, [18, 0, 0, -14])

  // Subtle 3D spatial tilt of the constellation plane
  const meshRotateX = useTransform(smoothProgress, [0.22, 0.48, 0.72, 0.94], [4, 0, 0, -3])
  const meshRotateY = useTransform(smoothProgress, [0.22, 0.48, 0.72, 0.94], [-4, 0, 0, 3])
  const meshScale = useTransform(smoothProgress, [0.22, 0.48, 0.72, 0.94], [0.95, 1, 1, 0.95])
  const circuitOpacity = useTransform(smoothProgress, [0.26, 0.48, 0.72, 0.9], [0.2, 1, 1, 0.2])

  return (
    <section
      ref={sectionRef}
      id="security"
      className="pt-4 pb-24 lg:pt-6 lg:pb-24 relative z-10 overflow-hidden bg-transparent"
    >
      <style>{`
        @keyframes secPulseFlow {
          0% { stroke-dashoffset: 160; }
          100% { stroke-dashoffset: 0; }
        }
        .sec-circuit-pulse {
          stroke-dasharray: 28 132;
          animation: secPulseFlow 4.2s linear infinite;
        }
        @media (prefers-reduced-motion: reduce) {
          .sec-circuit-pulse { animation: none !important; }
        }
      `}</style>

      <div className="container mx-auto px-4 md:px-8 max-w-7xl relative z-10">
        <div className="grid lg:grid-cols-12 gap-12 lg:gap-14 items-center">

          {/* Left Column: Security Narrative */}
          <motion.div
            style={
              enable3D
                ? {
                    opacity: narrativeOpacity,
                    x: narrativeX,
                    y: narrativeY,
                    backfaceVisibility: 'hidden',
                  }
                : undefined
            }
            className="lg:col-span-5 max-w-2xl rounded-2xl bg-[#041419]/62 backdrop-blur-md border border-teal-300/20 p-6 sm:p-7 shadow-[0_14px_34px_-12px_rgba(2,10,14,0.58)]"
          >
            <FadeUp>
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#062228]/85 border border-teal-400/35 shadow-xs mb-4 text-[11px] font-mono font-semibold uppercase tracking-wider text-teal-200">
                <span className="w-1.5 h-1.5 rounded-full bg-teal-300" />
                <span>Zero-Trust Security Boundary</span>
              </div>
              <SectionHeading
                title="Security First. Always."
                subtitle="Your data is your most valuable asset. Veritas RAG is engineered from the ground up to exceed the strictest enterprise security and compliance requirements."
                align="left"
                className="mb-7"
                titleClassName="text-slate-50 drop-shadow-[0_2px_10px_rgba(2,10,14,0.7)]"
                subtitleClassName="text-slate-200/95 drop-shadow-[0_1px_6px_rgba(2,10,14,0.7)]"
              />
            </FadeUp>

            <FadeUp delay={0.1}>
              <p className="text-base sm:text-lg text-slate-200/95 leading-relaxed drop-shadow-[0_1px_6px_rgba(2,10,14,0.7)]">
                We guarantee that private knowledge never leaks across tenant boundaries. Our strict Role-Based Access Control (RBAC) ensures users only retrieve context they are explicitly authorized to view, completely eliminating cross-contamination in LLM generation.
              </p>
            </FadeUp>
          </motion.div>

          {/* Right Column: 3D Security Constellation */}
          <div
            className="lg:col-span-7"
            style={enable3D ? { perspective: '1400px' } : undefined}
          >
            <motion.div
              style={
                enable3D
                  ? {
                      rotateX: meshRotateX,
                      rotateY: meshRotateY,
                      scale: meshScale,
                      transformStyle: 'preserve-3d',
                      backfaceVisibility: 'hidden',
                    }
                  : undefined
              }
              className="relative"
            >
              {/* Connected Architectural Circuit Overlay behind Tiles */}
              <motion.svg
                aria-hidden="true"
                viewBox="0 0 600 420"
                fill="none"
                preserveAspectRatio="none"
                style={enable3D ? { opacity: circuitOpacity } : undefined}
                className="hidden sm:block pointer-events-none absolute inset-0 w-full h-full z-0"
              >
                {/* Structural backbone paths connecting left/right columns & governance base */}
                <path
                  d="M 150 48 L 450 48 M 300 48 L 300 310 M 150 112 L 450 112 M 150 206 L 450 206 M 150 300 L 450 300"
                  stroke="rgba(45, 212, 191, 0.42)"
                  strokeWidth="1.4"
                  strokeDasharray="4 4"
                />
              </motion.svg>

              {/* Center-gutter animated spine pulse & intersection dots (clearly visible between columns, above card 07) */}
              <motion.svg
                aria-hidden="true"
                viewBox="0 0 600 420"
                fill="none"
                preserveAspectRatio="none"
                style={enable3D ? { opacity: circuitOpacity } : undefined}
                className="hidden sm:block pointer-events-none absolute inset-0 w-full h-full z-20"
              >
                {/* Restrained light pulse travelling along the central security spine (only when in view) */}
                {enable3D && isInView && (
                  <path
                    d="M 300 44 L 300 304"
                    stroke="rgba(52, 211, 153, 0.95)"
                    strokeWidth="2.4"
                    strokeLinecap="round"
                    className="sec-circuit-pulse motion-reduce:animate-none drop-shadow-[0_0_6px_rgba(45,212,191,0.85)]"
                  />
                )}
                {/* Clearly visible intersection nodes in the center gutter */}
                {[
                  [300, 104],
                  [300, 200],
                  [300, 296],
                ].map(([cx, cy], idx) => (
                  <g key={idx}>
                    <circle
                      cx={cx}
                      cy={cy}
                      r="6"
                      fill="rgba(45, 212, 191, 0.22)"
                    />
                    <circle
                      cx={cx}
                      cy={cy}
                      r="3.5"
                      fill="#2dd4bf"
                      stroke="#ecfeff"
                      strokeOpacity="0.9"
                      strokeWidth="1.2"
                    />
                  </g>
                ))}
              </motion.svg>

              {/* 7 Security Capability Tiles */}
              <div className="relative z-10 grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {SECURITY_FEATURES.map((feature, index) => (
                  <SecurityTile
                    key={feature.label}
                    feature={feature}
                    index={index}
                    smoothProgress={smoothProgress}
                    enable3D={enable3D}
                  />
                ))}
              </div>
            </motion.div>
          </div>

        </div>
      </div>
    </section>
  )
}
