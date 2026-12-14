import { memo, useRef } from 'react'
import { Database, Search, ShieldCheck, Building2, CheckCircle2 } from 'lucide-react'
import { motion, useReducedMotion, useTransform, type MotionValue } from 'framer-motion'
import { SectionHeading } from '@/components/landing/SectionHeading'
import { FadeUp } from '@/components/motion/FadeUp'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { useLayeredScrollProgress } from '@/pages/landing/components/LayeredSection'
import { cn } from '@/utils/cn'

interface FeatureCategory {
  title: string
  layerTag: string
  icon: typeof Database
  description: string
  features: string[]
}

const FEATURE_CATEGORIES: FeatureCategory[] = [
  {
    title: 'Knowledge Intelligence',
    layerTag: 'INGESTION',
    icon: Database,
    description: 'Transform raw data into structured, retrievable knowledge graphs.',
    features: ['Document Processing', 'Intelligent Chunking', 'Metadata Extraction', 'Enterprise Connectors'],
  },
  {
    title: 'Retrieval Intelligence',
    layerTag: 'RETRIEVAL',
    icon: Search,
    description: 'Find the exact context needed using advanced hybrid search techniques.',
    features: ['Hybrid Search (Sparse + Dense)', 'Query Rewriting', 'Cross-Encoder Re-ranking', 'Reflection Engine'],
  },
  {
    title: 'AI Reliability',
    layerTag: 'VALIDATION',
    icon: ShieldCheck,
    description: 'Ensure every response is accurate, safe, and fully explainable.',
    features: ['Grounded Responses', 'Source Attribution', 'Reliability Scoring', 'Hallucination Detection'],
  },
  {
    title: 'Enterprise Platform',
    layerTag: 'GOVERNANCE',
    icon: Building2,
    description: 'Secure, scalable infrastructure built for enterprise compliance.',
    features: ['Granular RBAC', 'Multi-Tenant Architecture', 'Comprehensive Audit Logs', 'Headless API Integration'],
  },
]

interface CoreFeaturePlaneProps {
  category: FeatureCategory
  index: number
  smoothProgress: MotionValue<number>
  enable3D: boolean
}

const CoreFeaturePlane = memo(function CoreFeaturePlane({
  category,
  index,
  smoothProgress,
  enable3D,
}: CoreFeaturePlaneProps) {
  // Stage B (Entrance: 0.03 -> 0.32) -> Stepped 3D Settled Arc -> Stage D (Exit: 0.60 -> 0.86)
  const enterStart = 0.03 + index * 0.04
  const enterEnd = enterStart + 0.17
  const exitStart = 0.60 + (3 - index) * 0.035
  const exitEnd = Math.min(0.87, exitStart + 0.14)
  const timeline = [enterStart, enterEnd, exitStart, exitEnd]

  // Distinct spatial entry vectors -> stepped 3D architectural arc in settled state
  const startX = index === 0 ? -72 : index === 1 ? -24 : index === 2 ? 24 : 72
  const startY = index === 1 || index === 2 ? 72 : 56
  const startZ = index === 1 || index === 2 ? -95 : -125
  const startRotateY = index === 0 ? 16 : index === 1 ? 8 : index === 2 ? -8 : -16
  const startRotateX = index === 1 || index === 2 ? 12 : 9

  const settledY = index === 1 || index === 2 ? -6 : 6
  const settledZ = index === 1 || index === 2 ? 18 : -10
  const settledRotateY = index === 0 ? 6 : index === 1 ? 2.5 : index === 2 ? -2.5 : -6
  const settledRotateX = index === 1 || index === 2 ? 1 : 2.5

  const opacity = useTransform(smoothProgress, timeline, [0.04, 1, 1, 0.04])
  const x = useTransform(smoothProgress, timeline, [startX, 0, 0, startX * 0.65])
  const y = useTransform(smoothProgress, timeline, [startY, settledY, settledY, -30])
  const z = useTransform(smoothProgress, timeline, [startZ, settledZ, settledZ, -72])
  const scale = useTransform(smoothProgress, timeline, [0.9, 1, 1, 0.92])
  const rotateX = useTransform(smoothProgress, timeline, [startRotateX, settledRotateX, settledRotateX, -5])
  const rotateY = useTransform(smoothProgress, timeline, [startRotateY, settledRotateY, settledRotateY, -settledRotateY])

  const Icon = category.icon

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
              rotateX,
              rotateY,
              transformPerspective: 1400,
              transformStyle: 'preserve-3d',
              backfaceVisibility: 'hidden',
            }
          : undefined
      }
      className="group relative h-full"
    >
      {/* Rear 3D Architectural Depth Slab (creates genuine layered plane thickness) */}
      <div
        aria-hidden="true"
        style={enable3D ? { transform: 'translate3d(0, 10px, -22px)' } : undefined}
        className={cn(
          'hidden lg:block pointer-events-none absolute inset-0 rounded-2xl border border-primary/25',
          'bg-gradient-to-br from-primary/[0.08] via-surface/60 to-primary/[0.03] dark:from-primary/[0.14] dark:via-surface/40 dark:to-transparent',
          'shadow-[0_18px_36px_-14px_rgba(15,23,42,0.16)] dark:shadow-[0_20px_40px_-14px_rgba(0,0,0,0.65)]',
          'transition-transform duration-300 ease-out group-hover:translate-y-4 group-hover:scale-[0.98]'
        )}
      />

      {/* Primary Floating Glass Architectural Plane */}
      <div
        style={enable3D ? { transformStyle: 'preserve-3d' } : undefined}
        className={cn(
          'relative h-full flex flex-col overflow-hidden rounded-2xl border p-6 lg:p-7',
          'bg-surface/90 dark:bg-surface/85 backdrop-blur-md',
          'border-border/80 dark:border-white/15',
          'shadow-[0_4px_14px_-2px_rgba(15,23,42,0.08),0_18px_38px_-12px_rgba(15,23,42,0.14),inset_0_1px_0_rgba(255,255,255,0.65)]',
          'dark:shadow-[0_8px_20px_-4px_rgba(0,0,0,0.45),0_22px_42px_-12px_rgba(0,0,0,0.6),inset_0_1px_0_rgba(255,255,255,0.1)]',
          'transition-[transform,border-color,box-shadow,background-color] duration-300 ease-out',
          'hover:-translate-y-2.5 hover:border-primary/55 hover:bg-surface-elevated/95 hover:shadow-[0_24px_48px_-14px_hsl(var(--primary)/0.25),inset_0_1px_0_rgba(255,255,255,0.75)]'
        )}
      >
        {/* Top architectural luminous edge */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-transparent via-primary/55 to-transparent opacity-70 transition-opacity duration-300 group-hover:opacity-100"
        />

        {/* Subtle diagonal glass sheen on hover */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-gradient-to-br from-primary/[0.08] via-transparent to-transparent opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        />

        {/* Subtle architectural corner ticks */}
        <div aria-hidden="true" className="pointer-events-none absolute top-2.5 left-2.5 w-2 h-2 border-t border-l border-primary/30" />
        <div aria-hidden="true" className="pointer-events-none absolute top-2.5 right-2.5 w-2 h-2 border-t border-r border-primary/30" />

        {/* Plane Header: Elevated Icon Pedestal + Layer Index */}
        <div
          style={enable3D ? { transform: 'translateZ(18px)' } : undefined}
          className="relative z-10 flex items-start justify-between gap-3 mb-5"
        >
          <div className="w-12 h-12 rounded-xl bg-primary/12 border border-primary/25 shadow-xs flex items-center justify-center text-primary transition-transform duration-300 ease-out group-hover:scale-110 group-hover:bg-primary/18 group-hover:border-primary/45">
            <Icon className="w-6 h-6 transition-transform duration-300 group-hover:scale-105" />
          </div>
          <span className="text-[10px] font-mono font-semibold uppercase tracking-widest text-primary px-2.5 py-1 rounded-md bg-primary/10 border border-primary/25 shadow-2xs transition-colors duration-300 group-hover:bg-primary/15 group-hover:border-primary/40">
            {category.layerTag}
          </span>
        </div>

        {/* Title & Description */}
        <h3 className="relative z-10 text-xl font-bold text-foreground mb-2.5 tracking-tight">
          {category.title}
        </h3>
        <p className="relative z-10 text-sm text-muted-foreground leading-relaxed mb-6 flex-1">
          {category.description}
        </p>

        {/* Recessed Capability Tray */}
        <ul className="relative z-10 space-y-2.5 rounded-xl bg-background/55 dark:bg-background/35 border border-border/60 p-3.5 transition-colors duration-300 group-hover:border-primary/25">
          {category.features.map((feature) => (
            <li
              key={feature}
              className="flex items-start space-x-2.5 text-sm text-foreground font-medium"
            >
              <CheckCircle2 className="w-4 h-4 text-primary/85 shrink-0 mt-0.5 transition-transform duration-200 group-hover:text-primary group-hover:scale-110" />
              <span>{feature}</span>
            </li>
          ))}
        </ul>
      </div>
    </motion.div>
  )
})

export function CoreFeatures() {
  const sectionRef = useRef<HTMLElement>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enable3D = isDesktop && !shouldReduceMotion && !prefersReducedMotion

  const smoothProgress = useLayeredScrollProgress(sectionRef, enable3D)
  const headerY = useTransform(smoothProgress, [0, 0.25, 0.75, 1], [14, 0, 0, -14])
  const headerOpacity = useTransform(smoothProgress, [0.02, 0.14, 0.76, 0.9], [0.15, 1, 1, 0.15])
  const busOpacity = useTransform(smoothProgress, [0.08, 0.28, 0.65, 0.85], [0, 0.9, 0.9, 0])
  const busScaleX = useTransform(smoothProgress, [0.06, 0.28, 0.65, 0.85], [0.25, 1, 1, 0.25])

  return (
    <section ref={sectionRef} id="features" className="pt-20 pb-4 lg:pt-24 lg:pb-5 relative overflow-hidden">
      <div className="container mx-auto px-4 md:px-8 max-w-7xl relative z-10">
        <motion.div
          style={enable3D ? { y: headerY, opacity: headerOpacity } : undefined}
        >
          <FadeUp>
            <SectionHeading
              title="The Complete RAG Infrastructure."
              subtitle="Everything you need to build, deploy, and scale highly reliable AI applications in one unified platform."
              className="mb-10 lg:mb-12"
            />
          </FadeUp>
        </motion.div>

        <div className="relative" style={enable3D ? { perspective: '1400px' } : undefined}>
          {/* Underlying Connected Architectural Rail & Conduit (Desktop) */}
          <motion.div
            aria-hidden="true"
            style={enable3D ? { opacity: busOpacity, scaleX: busScaleX } : undefined}
            className="hidden lg:block pointer-events-none absolute inset-x-10 top-1/2 -translate-y-1/2 h-24 origin-center z-0"
          >
            <svg viewBox="0 0 1000 100" fill="none" preserveAspectRatio="none" className="w-full h-full">
              <path
                d="M 80 50 L 920 50"
                stroke="hsl(var(--primary))"
                strokeOpacity="0.28"
                strokeWidth="1.5"
                strokeDasharray="6 6"
              />
              {[120, 373, 626, 880].map((cx) => (
                <g key={cx}>
                  <circle cx={cx} cy={50} r="5" fill="hsl(var(--background))" stroke="hsl(var(--primary))" strokeOpacity="0.45" strokeWidth="1.5" />
                  <circle cx={cx} cy={50} r="2" fill="hsl(var(--primary))" fillOpacity="0.7" />
                </g>
              ))}
            </svg>
          </motion.div>

          <div
            style={enable3D ? { transformStyle: 'preserve-3d' } : undefined}
            className="relative z-10 grid md:grid-cols-2 lg:grid-cols-4 gap-6 lg:gap-7 items-stretch"
          >
            {FEATURE_CATEGORIES.map((category, index) => (
              <CoreFeaturePlane
                key={category.title}
                category={category}
                index={index}
                smoothProgress={smoothProgress}
                enable3D={enable3D}
              />
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
