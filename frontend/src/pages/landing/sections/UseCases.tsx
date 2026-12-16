import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import {
  Terminal,
  LayoutTemplate,
  Network,
  ShieldCheck,
  ArrowUpRight,
  Cpu,
} from 'lucide-react'
import { SectionHeading } from '@/components/landing/SectionHeading'
import { FadeUp } from '@/components/motion/FadeUp'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { getLayeredAnchorTop, useLayeredStackLayoutVersion } from '@/pages/landing/components/LayeredSection'
import { cn } from '@/utils/cn'

interface Persona {
  id: string
  roleNumber: string
  title: string
  tagline: string
  description: string
  capability: string
  subCapabilities: string[]
  icon: typeof Terminal
  accentColor: string
  accentBg: string
  accentBorder: string
  glowColor: string
  gridPosition: 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'
}

const PERSONAS: Persona[] = [
  {
    id: 'ai-engineers',
    roleNumber: '01',
    title: 'AI Engineers',
    tagline: 'RETRIEVAL VISIBILITY & OBSERVABILITY',
    description:
      'Focus on building great models, not debugging retrieval pipelines. Veritas RAG provides instant visibility into chunk quality, embedding drift, and hallucination rates.',
    capability: 'Real-Time Vector & Drift Telemetry',
    subCapabilities: ['Chunk Drift Diagnostics', 'Hallucination Pre-Check', 'Retrieval Recall Profiler'],
    icon: Terminal,
    accentColor: 'text-teal-700 dark:text-teal-400',
    accentBg: 'bg-teal-500/10',
    accentBorder: 'border-teal-600/30',
    glowColor: 'rgba(15, 118, 110, 0.15)',
    gridPosition: 'top-left',
  },
  {
    id: 'platform-teams',
    roleNumber: '02',
    title: 'Platform Teams',
    tagline: 'FLEET STANDARDIZATION & SCALE',
    description:
      'Standardize AI deployments across the organization. Deliver a unified, multi-tenant RAG infrastructure that scales effortlessly without creating operational silos.',
    capability: 'Multi-Tenant Orchestration & Fleet Scale',
    subCapabilities: ['Tenant Workspaces', 'Zero-Silo Deployments', 'Deterministic Rate Governance'],
    icon: LayoutTemplate,
    accentColor: 'text-sky-700 dark:text-sky-400',
    accentBg: 'bg-sky-500/10',
    accentBorder: 'border-sky-600/30',
    glowColor: 'rgba(2, 132, 199, 0.15)',
    gridPosition: 'top-right',
  },
  {
    id: 'enterprise-architects',
    roleNumber: '03',
    title: 'Enterprise Architects',
    tagline: 'HEADLESS INTEGRATION & DATA LAKES',
    description:
      'Design future-proof systems. Seamlessly integrate with existing data lakes, identity providers, and compliance frameworks using our headless API architecture.',
    capability: 'Headless API & Enterprise Connectors',
    subCapabilities: ['Lakehouse Connectors', 'OIDC / SAML Identity', 'Stateless REST & SSE'],
    icon: Network,
    accentColor: 'text-indigo-700 dark:text-indigo-400',
    accentBg: 'bg-indigo-500/10',
    accentBorder: 'border-indigo-600/30',
    glowColor: 'rgba(79, 70, 229, 0.15)',
    gridPosition: 'bottom-left',
  },
  {
    id: 'security-teams',
    roleNumber: '04',
    title: 'Security Teams',
    tagline: 'GOVERNANCE & POLICY ISOLATION',
    description:
      'Maintain fine-grained control over enterprise data. Enforce strict RBAC, generate comprehensive audit trails, and ensure tenant isolation across all retrieval vectors.',
    capability: 'Strict RBAC & Verifiable Audit Trails',
    subCapabilities: ['Isolated Collections', 'Immutable Audit Logs', 'Field-Level DLP Redaction'],
    icon: ShieldCheck,
    accentColor: 'text-emerald-700 dark:text-emerald-400',
    accentBg: 'bg-emerald-500/10',
    accentBorder: 'border-emerald-600/30',
    glowColor: 'rgba(5, 150, 105, 0.15)',
    gridPosition: 'bottom-right',
  },
]

const ENERGY_TRACES = [
  {
    id: 'trace-tl',
    path: 'M 500 300 L 456 268 L 382 268 L 326 212',
  },
  {
    id: 'trace-tr',
    path: 'M 500 300 L 544 268 L 618 268 L 674 212',
  },
  {
    id: 'trace-bl',
    path: 'M 500 300 L 456 332 L 382 332 L 326 388',
  },
  {
    id: 'trace-br',
    path: 'M 500 300 L 544 332 L 618 332 L 674 388',
  },
] as const

export function UseCases() {
  const [activePersonaId, setActivePersonaId] = useState<string | null>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const isMobile = !isDesktop
  const disableScrollMotion = Boolean(shouldReduceMotion || prefersReducedMotion)
  const sectionRef = useRef<HTMLElement>(null)
  const matrixRef = useRef<HTMLDivElement>(null)
  const stackLayoutVersion = useLayeredStackLayoutVersion()
  const [isSectionInView, setIsSectionInView] = useState(false)
  const [scrollBounds, setScrollBounds] = useState<[number, number]>([0, 400])
  const boundsRef = useRef<[number, number]>([0, 400])
  const animateBg = !disableScrollMotion && isSectionInView

  useEffect(() => {
    const sectionEl = sectionRef.current
    if (!sectionEl || typeof IntersectionObserver === 'undefined') return

    const observer = new IntersectionObserver(
      ([entry]) => {
        setIsSectionInView(entry.isIntersecting)
      },
      { rootMargin: '120px 0px', threshold: 0.01 }
    )
    observer.observe(sectionEl)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const el = matrixRef.current
    if (!el || typeof window === 'undefined') return

    const layer = (el.closest('[data-layered-section]') as HTMLElement | null) ?? el

    const updateBounds = () => {
      const vh = window.innerHeight || 900
      const layerFlowTop = getLayeredAnchorTop(layer)

      const p0 = Math.max(0, Math.round(layerFlowTop - vh * 0.92))
      const p1 = Math.max(p0 + 220, Math.round(layerFlowTop - vh * 0.15))

      const prev = boundsRef.current
      if (Math.abs(prev[0] - p0) > 2 || Math.abs(prev[1] - p1) > 2) {
        boundsRef.current = [p0, p1]
        setScrollBounds([p0, p1])
      }
    }

    updateBounds()

    if (stackLayoutVersion !== null) return

    let rafId = 0
    const scheduleBoundsUpdate = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        updateBounds()
      })
    }

    window.addEventListener('resize', scheduleBoundsUpdate, { passive: true })

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      window.removeEventListener('resize', scheduleBoundsUpdate)
    }
  }, [stackLayoutVersion])

  const { scrollY } = useScroll()
  const rawProgress = useTransform(scrollY, scrollBounds, [0, 1], { clamp: true })
  const smoothProgress = useSpring(rawProgress, {
    stiffness: 220,
    damping: 30,
    mass: 0.4,
    restDelta: 0.001,
  })
  const scrollProgress = disableScrollMotion ? rawProgress : smoothProgress

  // Directional horizontal arrival: top row (01, 02) first, bottom row (03, 04) staggered
  const topTravel = isMobile ? 64 : 220
  const bottomTravel = isMobile ? 80 : 260
  const card0X = useTransform(scrollProgress, [0, 0.55], [-topTravel, 0])
  const card1X = useTransform(scrollProgress, [0, 0.55], [topTravel, 0])
  const card2X = useTransform(scrollProgress, [0.16, 0.72], [-bottomTravel, 0])
  const card3X = useTransform(scrollProgress, [0.16, 0.72], [bottomTravel, 0])

  const card0Opacity = useTransform(scrollProgress, [0, 0.4], [0.4, 1])
  const card1Opacity = useTransform(scrollProgress, [0, 0.4], [0.4, 1])
  const card2Opacity = useTransform(scrollProgress, [0.14, 0.55], [0.4, 1])
  const card3Opacity = useTransform(scrollProgress, [0.14, 0.55], [0.4, 1])

  const card0Scale = useTransform(scrollProgress, [0, 0.55], [0.97, 1])
  const card1Scale = useTransform(scrollProgress, [0, 0.55], [0.97, 1])
  const card2Scale = useTransform(scrollProgress, [0.16, 0.72], [0.97, 1])
  const card3Scale = useTransform(scrollProgress, [0.16, 0.72], [0.97, 1])

  const cardMotionStyles = [
    { x: card0X, opacity: card0Opacity, scale: card0Scale },
    { x: card1X, opacity: card1Opacity, scale: card1Scale },
    { x: card2X, opacity: card2Opacity, scale: card2Scale },
    { x: card3X, opacity: card3Opacity, scale: card3Scale },
  ]

  // Central Veritas RAG Core element descends from above
  const coreY = useTransform(scrollProgress, [0.08, 0.62], [-64, 0])
  const coreScale = useTransform(scrollProgress, [0.08, 0.62], [0.94, 1])
  const coreOpacity = useTransform(scrollProgress, [0.08, 0.48], [0.4, 1])

  // Subtle processor-chip green data-flow connections
  const traceProgress = useTransform(scrollProgress, [0.55, 0.88], [0, 1])
  const traceOpacity = useTransform(scrollProgress, [0.5, 0.7], [0, 0.48])
  const pulseOffset = useTransform(scrollProgress, [0.64, 0.98], [0.08, -0.94])
  const pulseOpacity = useTransform(scrollProgress, [0.62, 0.74, 0.9, 1], [0, 0.78, 0.78, 0])

  const activePersona = PERSONAS.find((p) => p.id === activePersonaId) || null

  return (
    <section
      ref={sectionRef}
      id="enterprise-teams"
      aria-label="Built for Enterprise AI Teams"
      className="py-28 md:py-36 bg-background relative overflow-hidden"
    >
      {/* ─── Visible Enterprise Ecosystem SVG Motion (Cream-safe, GPU transform only) ─── */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 overflow-hidden z-0 select-none"
      >
        <style>{`
          @keyframes ucFloatSlow {
            0%, 100% { transform: translate3d(0, 0, 0); }
            50% { transform: translate3d(0, -12px, 0); }
          }
          @keyframes ucDriftGentle {
            0%, 100% { transform: translate3d(0, 0, 0); }
            50% { transform: translate3d(12px, -8px, 0); }
          }
          @keyframes ucRotateSlow {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
          }
          @keyframes ucNodePulse {
            0%, 100% { opacity: 0.45; transform: scale(1); }
            50% { opacity: 0.95; transform: scale(1.28); }
          }
          @keyframes ucSwayTilt {
            0%, 100% { transform: translate3d(0, 0, 0) rotate(-3deg); }
            50% { transform: translate3d(6px, -9px, 0) rotate(4deg); }
          }
          @keyframes ucOpacityBreath {
            0%, 100% { opacity: 0.55; transform: translate3d(0, 0, 0); }
            50% { opacity: 1; transform: translate3d(0, -8px, 0); }
          }
          @media (prefers-reduced-motion: reduce) {
            .uc-bg-anim { animation: none !important; }
          }
        `}</style>

        {/* 1. AI / Neural Network (Upper-Left, Medium) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim absolute top-12 left-[4%] md:left-[7%] w-14 h-14 md:w-16 md:h-16 text-teal-700/[0.34] dark:text-teal-400/[0.26]"
          style={{
            animation: 'ucFloatSlow 14s ease-in-out infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path d="M18 22 L32 14 L46 22 L40 42 L24 42 Z" stroke="currentColor" strokeWidth="1.4" />
          <path d="M18 22 L40 42 M46 22 L24 42 M32 14 L32 48" stroke="currentColor" strokeWidth="1.15" />
          <circle cx="32" cy="14" r="3" fill="currentColor" />
          <circle cx="18" cy="22" r="2.8" fill="currentColor" />
          <circle cx="46" cy="22" r="2.8" fill="currentColor" />
          <circle
            cx="32"
            cy="31"
            r="3.2"
            fill="currentColor"
            className="uc-bg-anim"
            style={{
              transformOrigin: '32px 31px',
              animation: 'ucNodePulse 5.2s ease-in-out infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
          <circle cx="24" cy="42" r="2.5" fill="currentColor" />
          <circle cx="40" cy="42" r="2.5" fill="currentColor" />
        </svg>

        {/* 2. Connected Systems / API Bridge (Upper-Center-Left, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-28 left-[19%] w-10 h-10 text-cyan-700/[0.32] dark:text-cyan-400/[0.24]"
          style={{
            animation: 'ucDriftGentle 17s ease-in-out 1.1s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="6" y="18" width="12" height="12" rx="3" stroke="currentColor" strokeWidth="1.4" />
          <rect x="30" y="18" width="12" height="12" rx="3" stroke="currentColor" strokeWidth="1.4" />
          <path d="M18 24 H30" stroke="currentColor" strokeWidth="1.4" />
          <circle
            cx="24"
            cy="24"
            r="2.6"
            fill="currentColor"
            className="uc-bg-anim"
            style={{
              transformOrigin: '24px 24px',
              animation: 'ucNodePulse 4.6s ease-in-out 0.8s infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
        </svg>

        {/* 3. Cloud Infrastructure (Upper-Right, Medium) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim absolute top-14 right-[4%] md:right-[7%] w-14 h-14 md:w-16 md:h-16 text-sky-700/[0.32] dark:text-sky-400/[0.25]"
          style={{
            animation: 'ucDriftGentle 16s ease-in-out 0.6s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path
            d="M19 40 H45 A7.5 7.5 0 0 0 46 25.4 A11.5 11.5 0 0 0 23.8 22.8 A9 9 0 0 0 19 40 Z"
            stroke="currentColor"
            strokeWidth="1.45"
          />
          <path d="M25 47 V40 M32 49 V40 M39 47 V40" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="25" cy="48.5" r="2.2" fill="currentColor" />
          <circle
            cx="32"
            cy="50.5"
            r="2.4"
            fill="currentColor"
            className="uc-bg-anim"
            style={{
              transformOrigin: '32px 50.5px',
              animation: 'ucNodePulse 5.8s ease-in-out 1.5s infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
          <circle cx="39" cy="48.5" r="2.2" fill="currentColor" />
        </svg>

        {/* 4. Modular Compute Cluster (Upper-Center-Right, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-32 right-[19%] w-10 h-10 text-slate-600/[0.30] dark:text-slate-400/[0.24]"
          style={{
            animation: 'ucFloatSlow 15s ease-in-out 2s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="8" y="9" width="13" height="13" rx="2.5" stroke="currentColor" strokeWidth="1.35" />
          <rect x="27" y="9" width="13" height="13" rx="2.5" stroke="currentColor" strokeWidth="1.35" />
          <rect x="17.5" y="26" width="13" height="13" rx="2.5" stroke="currentColor" strokeWidth="1.35" />
          <path d="M14.5 22 V26 M33.5 22 V26 M21 15.5 H27" stroke="currentColor" strokeWidth="1.2" />
        </svg>

        {/* 5. Database / Storage (Mid-Left, Medium) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[48%] left-[2.5%] md:left-[4.5%] w-13 h-13 md:w-14 md:h-14 text-emerald-700/[0.32] dark:text-emerald-400/[0.25]"
          style={{
            animation: 'ucFloatSlow 17s ease-in-out 1.4s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <ellipse cx="32" cy="17" rx="15" ry="5.5" stroke="currentColor" strokeWidth="1.4" />
          <path d="M17 17 V46 C17 49 23.7 51.5 32 51.5 C40.3 51.5 47 49 47 46 V17" stroke="currentColor" strokeWidth="1.4" />
          <path d="M17 27 C17 30 23.7 32.5 32 32.5 C40.3 32.5 47 30 47 27" stroke="currentColor" strokeWidth="1.25" />
          <path d="M17 37 C17 40 23.7 42.5 32 42.5 C40.3 42.5 47 40 47 37" stroke="currentColor" strokeWidth="1.25" />
        </svg>

        {/* 6. Security / Shield (Mid-Right, Medium) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[46%] right-[2.5%] md:right-[4.5%] w-13 h-13 md:w-14 md:h-14 text-teal-800/[0.30] dark:text-teal-400/[0.24]"
          style={{
            animation: 'ucDriftGentle 18s ease-in-out 0.9s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path
            d="M32 11 L49 18 V31 C49 42.5 41.5 50 32 53.5 C22.5 50 15 42.5 15 31 V18 L32 11 Z"
            stroke="currentColor"
            strokeWidth="1.45"
          />
          <circle cx="32" cy="29" r="4" stroke="currentColor" strokeWidth="1.35" />
          <path d="M32 33 V40" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
        </svg>

        {/* 7. Vector Index Cube (Lower-Left, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim absolute bottom-14 left-[6%] md:left-[10%] w-10 h-10 md:w-11 md:h-11 text-emerald-700/[0.32] dark:text-emerald-400/[0.24]"
          style={{
            animation: 'ucDriftGentle 16s ease-in-out 2.2s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <polygon points="24,7 39,15.5 39,32.5 24,41 9,32.5 9,15.5" stroke="currentColor" strokeWidth="1.35" />
          <path d="M24 24 L39 15.5 M24 24 L9 15.5 M24 24 V41" stroke="currentColor" strokeWidth="1.2" />
          <circle cx="24" cy="24" r="2.5" fill="currentColor" />
        </svg>

        {/* 8. Enterprise Architecture Hex Hub (Lower-Right, Medium + Slow Rotation) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim absolute bottom-12 right-[6%] md:right-[10%] w-14 h-14 text-slate-600/[0.32] dark:text-slate-400/[0.25]"
          style={{
            animation: 'ucFloatSlow 19s ease-in-out 1.3s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <g
            className="uc-bg-anim"
            style={{
              transformOrigin: '32px 32px',
              animation: 'ucRotateSlow 48s linear infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          >
            <polygon points="32,10 51,21 51,43 32,54 13,43 13,21" stroke="currentColor" strokeWidth="1.35" />
            <circle cx="32" cy="10" r="2.2" fill="currentColor" />
            <circle cx="51" cy="43" r="2.2" fill="currentColor" />
            <circle cx="13" cy="43" r="2.2" fill="currentColor" />
          </g>
          <polygon points="32,21 41.5,26.5 41.5,37.5 32,43 22.5,37.5 22.5,26.5" stroke="currentColor" strokeWidth="1.2" />
          <circle
            cx="32"
            cy="32"
            r="2.8"
            fill="currentColor"
            className="uc-bg-anim"
            style={{
              transformOrigin: '32px 32px',
              animation: 'ucNodePulse 5.4s ease-in-out 2.1s infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
        </svg>

        {/* 9. Connected API Mesh (Lower-Center, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute bottom-10 left-1/2 -translate-x-1/2 w-10 h-10 text-cyan-700/[0.30] dark:text-cyan-400/[0.24]"
          style={{
            animation: 'ucFloatSlow 15s ease-in-out 0.5s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="12" cy="24" r="3.2" stroke="currentColor" strokeWidth="1.35" />
          <circle cx="36" cy="24" r="3.2" stroke="currentColor" strokeWidth="1.35" />
          <circle cx="24" cy="12" r="3.2" stroke="currentColor" strokeWidth="1.35" />
          <circle cx="24" cy="36" r="3.2" stroke="currentColor" strokeWidth="1.35" />
          <path d="M15 22 L21.5 14.5 M26.5 14.5 L33 22 M15 26 L21.5 33.5 M26.5 33.5 L33 26" stroke="currentColor" strokeWidth="1.2" />
        </svg>

        {/* 10. Orbital AI Core Node (Upper-Left Margin, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute top-[28%] left-[11%] w-9 h-9 text-teal-700/[0.30] dark:text-teal-400/[0.24]"
          style={{
            animation: 'ucFloatSlow 21s ease-in-out 2.4s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <ellipse
            cx="24"
            cy="24"
            rx="16"
            ry="7"
            stroke="currentColor"
            strokeWidth="1.25"
            className="uc-bg-anim"
            style={{
              transformOrigin: '24px 24px',
              animation: 'ucRotateSlow 38s linear infinite reverse',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
          <circle
            cx="24"
            cy="24"
            r="3.2"
            fill="currentColor"
            className="uc-bg-anim"
            style={{
              transformOrigin: '24px 24px',
              animation: 'ucNodePulse 6.1s ease-in-out 1.1s infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          />
        </svg>

        {/* 11. Multi-Region Cloud Sync (Upper-Right Margin, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute top-[27%] right-[11%] w-10 h-10 text-sky-700/[0.28] dark:text-sky-400/[0.22]"
          style={{
            animation: 'ucDriftGentle 21.5s ease-in-out 3.2s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path
            d="M14 29 H34 A5.5 5.5 0 0 0 34.8 18.2 A8.5 8.5 0 0 0 18.2 16.5 A6.5 6.5 0 0 0 14 29 Z"
            stroke="currentColor"
            strokeWidth="1.3"
          />
          <path d="M18 35 H30" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          <circle cx="18" cy="35" r="2" fill="currentColor" />
          <circle cx="30" cy="35" r="2" fill="currentColor" />
        </svg>

        {/* 12. Vector Embedding Matrix (Mid-Upper-Left, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-[38%] left-[2%] w-9 h-9 text-emerald-700/[0.30] dark:text-emerald-400/[0.24]"
          style={{
            animation: 'ucDriftGentle 22s ease-in-out 1.7s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="14" cy="14" r="2.2" fill="currentColor" />
          <circle cx="24" cy="14" r="2.2" fill="currentColor" />
          <circle cx="34" cy="14" r="2.2" fill="currentColor" />
          <circle cx="14" cy="24" r="2.2" fill="currentColor" />
          <circle cx="24" cy="24" r="2.6" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="34" cy="24" r="2.2" fill="currentColor" />
          <circle cx="14" cy="34" r="2.2" fill="currentColor" />
          <circle cx="24" cy="34" r="2.2" fill="currentColor" />
          <circle cx="34" cy="34" r="2.2" fill="currentColor" />
        </svg>

        {/* 13. Zero-Trust Key Node (Mid-Upper-Right, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-[36%] right-[2%] w-9 h-9 text-cyan-700/[0.30] dark:text-cyan-400/[0.24]"
          style={{
            animation: 'ucFloatSlow 19.5s ease-in-out 3.1s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="18" cy="24" r="6" stroke="currentColor" strokeWidth="1.35" />
          <path d="M24 24 H38 M33 24 V29 M37 24 V28" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
        </svg>

        {/* 14. Distributed Storage Cluster (Mid-Lower-Left, Medium) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[66%] left-[4%] w-12 h-12 text-slate-600/[0.28] dark:text-slate-400/[0.22]"
          style={{
            animation: 'ucDriftGentle 23s ease-in-out 0.4s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="14" y="14" width="36" height="10" rx="3" stroke="currentColor" strokeWidth="1.3" />
          <rect x="14" y="28" width="36" height="10" rx="3" stroke="currentColor" strokeWidth="1.3" />
          <rect x="14" y="42" width="36" height="10" rx="3" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="21" cy="19" r="1.8" fill="currentColor" />
          <circle cx="21" cy="33" r="1.8" fill="currentColor" />
          <circle cx="21" cy="47" r="1.8" fill="currentColor" />
        </svg>

        {/* 15. API Gateway Ring (Mid-Lower-Right, Medium + Orbital) */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[65%] right-[4%] w-12 h-12 text-emerald-700/[0.28] dark:text-emerald-400/[0.22]"
          style={{
            animation: 'ucFloatSlow 20s ease-in-out 1.9s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <g
            className="uc-bg-anim"
            style={{
              transformOrigin: '32px 32px',
              animation: 'ucRotateSlow 52s linear infinite',
              animationPlayState: animateBg ? 'running' : 'paused',
            }}
          >
            <circle cx="32" cy="32" r="18" stroke="currentColor" strokeWidth="1.25" strokeDasharray="5 5" />
            <circle cx="32" cy="14" r="2.4" fill="currentColor" />
            <circle cx="32" cy="50" r="2.4" fill="currentColor" />
          </g>
          <path d="M24 32 H40 M32 24 V40" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
        </svg>

        {/* 16. Enterprise Topology Lattice (Lower-Left-Center, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute bottom-14 left-[25%] w-10 h-10 text-sky-700/[0.28] dark:text-sky-400/[0.22]"
          style={{
            animation: 'ucFloatSlow 18.5s ease-in-out 2.9s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="10" y="10" width="10" height="10" rx="2" stroke="currentColor" strokeWidth="1.25" />
          <rect x="28" y="28" width="10" height="10" rx="2" stroke="currentColor" strokeWidth="1.25" />
          <path d="M20 15 H33 V28 M15 20 V33 H28" stroke="currentColor" strokeWidth="1.2" />
        </svg>

        {/* 17. Encrypted Audit Seal (Lower-Right-Center, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute bottom-14 right-[25%] w-10 h-10 text-teal-700/[0.30] dark:text-teal-400/[0.24]"
          style={{
            animation: 'ucDriftGentle 20.5s ease-in-out 1.2s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path
            d="M24 9 L37 14.5 V24.5 C37 33 31.4 38.5 24 41 C16.6 38.5 11 33 11 24.5 V14.5 L24 9 Z"
            stroke="currentColor"
            strokeWidth="1.3"
          />
          <path d="M19 24.5 L22.5 28 L29.5 20.5" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" />
        </svg>

        {/* 18. Document & Data-Stack Symbol (Upper-Middle-Left, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute top-6 left-[27%] w-9 h-9 text-teal-700/[0.22] dark:text-teal-400/[0.20]"
          style={{
            animation: 'ucFloatSlow 18s ease-in-out 0.7s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="11" y="8" width="22" height="26" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <path d="M16 15 H28 M16 20 H28 M16 25 H23" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          <path d="M16 38 H35 V14" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>

        {/* 19. Monitoring & Telemetry Waveform (Upper-Middle-Right, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute top-8 right-[27%] w-10 h-10 text-cyan-700/[0.22] dark:text-cyan-400/[0.20]"
          style={{
            animation: 'ucDriftGentle 19s ease-in-out 1.6s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="7" y="10" width="34" height="26" rx="3" stroke="currentColor" strokeWidth="1.25" />
          <path d="M11 25 H17 L20.5 17 L25 30 L28.5 22 L32 25 H37" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M18 40 H30" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>

        {/* 20. Pipeline & Orchestration DAG (Upper-Left Gap, Medium) */}
        <svg
          viewBox="0 0 56 56"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-20 left-[12%] w-11 h-11 text-emerald-700/[0.22] dark:text-emerald-400/[0.20]"
          style={{
            animation: 'ucSwayTilt 22s ease-in-out 0.9s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="12" cy="28" r="4" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="28" cy="14" r="4" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="28" cy="42" r="4" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="44" cy="28" r="4" stroke="currentColor" strokeWidth="1.3" />
          <path d="M15.5 25 L24.5 17 M15.5 31 L24.5 39 M31.5 17 L40.5 25 M31.5 39 L40.5 31" stroke="currentColor" strokeWidth="1.2" />
        </svg>

        {/* 21. Workflow Automation Nodes (Upper-Right Gap, Medium) */}
        <svg
          viewBox="0 0 56 56"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-20 right-[12%] w-11 h-11 text-sky-700/[0.22] dark:text-sky-400/[0.20]"
          style={{
            animation: 'ucFloatSlow 20s ease-in-out 2.3s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="8" y="22" width="12" height="12" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <rect x="36" y="10" width="12" height="12" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <rect x="36" y="34" width="12" height="12" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <path d="M20 28 H28 V16 H36 M28 28 V40 H36" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
        </svg>

        {/* 22. AI Intelligence Spark Core (Top-Left Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim absolute top-[18%] left-[2.5%] w-8 h-8 md:w-9 md:h-9 text-teal-700/[0.24] dark:text-teal-400/[0.22]"
          style={{
            animation: 'ucOpacityBreath 9s ease-in-out 0.4s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path d="M24 8 L27.5 20.5 L40 24 L27.5 27.5 L24 40 L20.5 27.5 L8 24 L20.5 20.5 Z" stroke="currentColor" strokeWidth="1.25" strokeLinejoin="round" />
          <circle cx="24" cy="24" r="2.5" fill="currentColor" />
        </svg>

        {/* 23. Vector Knowledge Graph Constellation (Top-Right Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim absolute top-[18%] right-[2.5%] w-8 h-8 md:w-9 md:h-9 text-cyan-700/[0.24] dark:text-cyan-400/[0.22]"
          style={{
            animation: 'ucSwayTilt 21s ease-in-out 1.8s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="14" cy="15" r="2.8" stroke="currentColor" strokeWidth="1.25" />
          <circle cx="34" cy="13" r="2.8" stroke="currentColor" strokeWidth="1.25" />
          <circle cx="24" cy="26" r="3.4" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="13" cy="35" r="2.6" stroke="currentColor" strokeWidth="1.25" />
          <circle cx="35" cy="34" r="2.6" stroke="currentColor" strokeWidth="1.25" />
          <path d="M16.5 17 L21.5 23 M31.5 15.5 L26.5 23 M15.5 33 L21.5 28.5 M32.5 32 L26.5 28.5" stroke="currentColor" strokeWidth="1.15" />
        </svg>

        {/* 24. Server Infrastructure Rack (Upper-Mid-Left Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[31%] left-[4%] w-10 h-10 text-slate-600/[0.22] dark:text-slate-400/[0.20]"
          style={{
            animation: 'ucDriftGentle 24s ease-in-out 2.6s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="10" y="10" width="28" height="11" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <rect x="10" y="27" width="28" height="11" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
          <circle cx="16" cy="15.5" r="1.5" fill="currentColor" />
          <circle cx="16" cy="32.5" r="1.5" fill="currentColor" />
          <path d="M23 15.5 H32 M23 32.5 H32" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>

        {/* 25. Security Lock & Policy Node (Upper-Mid-Right Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden sm:block absolute top-[30%] right-[4%] w-10 h-10 text-teal-700/[0.22] dark:text-teal-400/[0.20]"
          style={{
            animation: 'ucFloatSlow 17.5s ease-in-out 0.8s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="13" y="21" width="22" height="17" rx="3" stroke="currentColor" strokeWidth="1.3" />
          <path d="M18 21 V16 A6 6 0 0 1 30 16 V21" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="24" cy="29.5" r="2" fill="currentColor" />
        </svg>

        {/* 26. Hexagonal Geometric Structure (Mid-Left Outer Margin, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden xl:block absolute top-[56%] left-[9%] w-9 h-9 text-sky-700/[0.22] dark:text-sky-400/[0.20]"
          style={{
            animation: 'ucSwayTilt 23s ease-in-out 3.4s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <polygon points="24,8 37,15.5 37,30.5 24,38 11,30.5 11,15.5" stroke="currentColor" strokeWidth="1.25" />
          <polygon points="24,15 31,19 31,27 24,31 17,27 17,19" stroke="currentColor" strokeWidth="1.1" />
        </svg>

        {/* 27. Retrieval Reranker Funnel (Mid-Right Outer Margin, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden xl:block absolute top-[55%] right-[9%] w-9 h-9 text-emerald-700/[0.22] dark:text-emerald-400/[0.20]"
          style={{
            animation: 'ucDriftGentle 19s ease-in-out 2.1s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path d="M10 12 H38 L27 25 V36 L21 39 V25 L10 12 Z" stroke="currentColor" strokeWidth="1.25" strokeLinejoin="round" />
        </svg>

        {/* 28. Network Connection Diagram (Lower-Left Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-[77%] left-[2.5%] w-10 h-10 text-cyan-700/[0.22] dark:text-cyan-400/[0.20]"
          style={{
            animation: 'ucFloatSlow 21s ease-in-out 1.1s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="24" cy="24" r="4" stroke="currentColor" strokeWidth="1.3" />
          <circle cx="11" cy="14" r="2.5" stroke="currentColor" strokeWidth="1.2" />
          <circle cx="37" cy="14" r="2.5" stroke="currentColor" strokeWidth="1.2" />
          <circle cx="11" cy="34" r="2.5" stroke="currentColor" strokeWidth="1.2" />
          <circle cx="37" cy="34" r="2.5" stroke="currentColor" strokeWidth="1.2" />
          <path d="M13 15.5 L20.8 21.5 M35 15.5 L27.2 21.5 M13 32.5 L20.8 26.5 M35 32.5 L27.2 26.5" stroke="currentColor" strokeWidth="1.15" />
        </svg>

        {/* 29. Telemetry SLA Gauge (Lower-Right Edge, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden md:block absolute top-[76%] right-[2.5%] w-10 h-10 text-slate-600/[0.22] dark:text-slate-400/[0.20]"
          style={{
            animation: 'ucOpacityBreath 10s ease-in-out 2.7s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path d="M10 31 A14 14 0 1 1 38 31" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
          <path d="M24 28 L31 19" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
          <circle cx="24" cy="28" r="2.4" fill="currentColor" />
        </svg>

        {/* 30. Data Ingestion Document Card (Lower-Left-Middle, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute bottom-24 left-[15%] w-9 h-9 text-teal-700/[0.22] dark:text-teal-400/[0.20]"
          style={{
            animation: 'ucDriftGentle 18.5s ease-in-out 3.5s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <path d="M13 9 H29 L35 15 V39 H13 V9 Z" stroke="currentColor" strokeWidth="1.25" strokeLinejoin="round" />
          <path d="M29 9 V15 H35 M18 22 H30 M18 28 H27" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>

        {/* 31. Hybrid Search Index Nodes (Lower-Right-Middle, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden lg:block absolute bottom-24 right-[15%] w-9 h-9 text-sky-700/[0.22] dark:text-sky-400/[0.20]"
          style={{
            animation: 'ucFloatSlow 22.5s ease-in-out 0.6s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <circle cx="21" cy="21" r="9" stroke="currentColor" strokeWidth="1.3" />
          <path d="M27.5 27.5 L37 37" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <circle cx="21" cy="21" r="2.5" fill="currentColor" />
        </svg>

        {/* 32. Enterprise Governance Grid (Bottom-Center-Left, Small) */}
        <svg
          viewBox="0 0 48 48"
          fill="none"
          className="uc-bg-anim hidden xl:block absolute bottom-6 left-[37%] w-8 h-8 text-emerald-700/[0.20] dark:text-emerald-400/[0.18]"
          style={{
            animation: 'ucOpacityBreath 11s ease-in-out 1.5s infinite',
            animationPlayState: animateBg ? 'running' : 'paused',
          }}
        >
          <rect x="9" y="9" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.2" />
          <rect x="27" y="9" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.2" />
          <rect x="9" y="27" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.2" />
          <circle cx="33" cy="33" r="5" stroke="currentColor" strokeWidth="1.2" />
        </svg>
      </div>

      <div className="container mx-auto px-4 md:px-8 max-w-6xl relative z-10">
        {/* ─── Section Header ─── */}
        <FadeUp>
          <div className="text-center max-w-3xl mx-auto mb-16 md:mb-20">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-surface border border-border/80 shadow-xs mb-4 text-xs font-mono font-medium text-muted-foreground">
              <span className="w-1.5 h-1.5 rounded-full bg-teal-600 animate-pulse" />
              <span>COLLABORATIVE RELIABILITY MATRIX</span>
            </div>
            <SectionHeading
              title="Built for Enterprise AI Teams."
              subtitle="A unified platform that aligns engineering velocity with enterprise governance."
              className="mb-0"
            />
          </div>
        </FadeUp>

        {/* ─── Interactive Enterprise Capability Matrix ─── */}
        <div
          className="relative max-w-5xl mx-auto"
          style={{ perspective: '1100px' }}
        >
          {/* ─── 4-Card Grid + Geometric-Center Anchor & Data-Flow Traces ─── */}
          <div ref={matrixRef} className="relative">
            {/* Subtle Processor-Chip Green Data-Flow Connections (Desktop Overlay) */}
            <svg
              viewBox="0 0 1000 600"
              preserveAspectRatio="none"
              aria-hidden="true"
              className="hidden lg:block absolute inset-0 w-full h-full pointer-events-none z-[15]"
            >
              <defs>
                <filter id="veritas-spark-glow" x="-10%" y="-10%" width="120%" height="120%">
                  <feGaussianBlur stdDeviation="1.2" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {ENERGY_TRACES.map((trace) => (
                <g key={trace.id}>
                  {/* Delicate PCB-style green trace */}
                  <motion.path
                    d={trace.path}
                    fill="none"
                    stroke="#0f766e"
                    strokeWidth="1"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    style={
                      shouldReduceMotion
                        ? { pathLength: 1, opacity: 0.32 }
                        : { pathLength: traceProgress, opacity: traceOpacity }
                    }
                  />
                  {/* Tiny luminous data spark traveling from center toward card */}
                  {!shouldReduceMotion && (
                    <motion.path
                      d={trace.path}
                      fill="none"
                      stroke="#10b981"
                      strokeWidth="1.6"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      filter="url(#veritas-spark-glow)"
                      pathLength={1}
                      strokeDasharray="0.06 1"
                      style={{
                        strokeDashoffset: pulseOffset,
                        opacity: pulseOpacity,
                      }}
                    />
                  )}
                </g>
              ))}
            </svg>

            {/* ─── Central "Veritas RAG Core" Platform Node (Exact 4-Card Geometric Center) ─── */}
            <div className="hidden lg:flex absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-[52%] z-20 pointer-events-none items-center justify-center">
              <motion.div
                style={
                  shouldReduceMotion
                    ? undefined
                    : { y: coreY, scale: coreScale, opacity: coreOpacity }
                }
                className="relative flex items-center justify-center"
              >
                {/* Outer ambient glow based on hovered persona */}
                <motion.div
                  className="w-40 h-40 rounded-3xl -z-10 blur-2xl absolute"
                  animate={{
                    backgroundColor: activePersona ? activePersona.glowColor : 'rgba(15, 118, 110, 0.08)',
                    scale: activePersona ? 1.15 : 1,
                  }}
                  transition={{ duration: 0.4 }}
                />

                {/* Platform Core Housing */}
                <motion.div
                  animate={{
                    borderColor: activePersona ? 'rgba(15, 118, 110, 0.45)' : 'hsl(var(--border))',
                    scale: activePersona ? 1.04 : 1,
                  }}
                  transition={{ duration: 0.3 }}
                  className="w-36 h-36 rounded-3xl bg-surface/90 backdrop-blur-xl border-2 p-3 shadow-[0_8px_32px_rgba(15,23,42,0.08)] flex flex-col items-center justify-center text-center relative overflow-hidden"
                >
                  {/* Inner subtle pulse line */}
                  <div className="w-8 h-8 rounded-xl bg-teal-500/10 border border-teal-600/30 flex items-center justify-center text-teal-700 dark:text-teal-400 mb-1.5">
                    <Cpu className="w-4 h-4" />
                  </div>
                  <span className="text-xs font-bold font-mono tracking-tight text-foreground leading-none">
                    VERITAS RAG
                  </span>
                  <span className="text-[10px] font-mono text-muted-foreground mt-0.5 leading-tight">
                    Reliability Layer
                  </span>

                  <div className="mt-2 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-teal-500/10 border border-teal-600/20 text-[9px] font-mono font-medium text-teal-700 dark:text-teal-400">
                    <span className="w-1 h-1 rounded-full bg-teal-600 animate-pulse" />
                    <span>ACTIVE FLEET</span>
                  </div>
                </motion.div>
              </motion.div>
            </div>

            {/* ─── 2x2 Interactive Roles Grid ─── */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 lg:gap-14 relative z-10">
            {PERSONAS.map((persona, index) => {
              const isHovered = activePersonaId === persona.id
              const isAnyHovered = activePersonaId !== null
              const isQuiet = isAnyHovered && !isHovered
              const IconComponent = persona.icon

              return (
                <motion.div
                  key={persona.id}
                  style={shouldReduceMotion ? undefined : cardMotionStyles[index]}
                  className="flex"
                >
                <motion.div
                  role="button"
                  tabIndex={0}
                  aria-label={`${persona.title}: ${persona.description}`}
                  onMouseEnter={() => setActivePersonaId(persona.id)}
                  onMouseLeave={() => setActivePersonaId(null)}
                  onFocus={() => setActivePersonaId(persona.id)}
                  onBlur={() => setActivePersonaId(null)}
                  whileHover={
                    shouldReduceMotion
                      ? {}
                      : {
                          scale: 1.015,
                          z: 20,
                          transition: { duration: 0.2 },
                        }
                  }
                  className={cn(
                    'w-full group relative rounded-2xl p-6 md:p-8 text-left transition-all duration-300 select-none cursor-pointer',
                    'bg-surface/85 backdrop-blur-md border',
                    isHovered
                      ? 'border-teal-600/50 shadow-[0_16px_40px_rgba(15,118,110,0.12)] bg-surface'
                      : isQuiet
                      ? 'border-border/60 shadow-xs opacity-85'
                      : 'border-border/80 shadow-card hover:border-border hover:shadow-card-hover'
                  )}
                  style={{
                    transformStyle: 'preserve-3d',
                    transform: shouldReduceMotion
                      ? 'none'
                      : persona.gridPosition === 'top-left'
                      ? 'rotateY(1.5deg) rotateX(1.5deg)'
                      : persona.gridPosition === 'top-right'
                      ? 'rotateY(-1.5deg) rotateX(1.5deg)'
                      : persona.gridPosition === 'bottom-left'
                      ? 'rotateY(1.5deg) rotateX(-1.5deg)'
                      : 'rotateY(-1.5deg) rotateX(-1.5deg)',
                  }}
                >
                  {/* Subtle Inner Ambient Glow on Hover */}
                  {isHovered && (
                    <div
                      className="absolute inset-0 rounded-2xl pointer-events-none -z-10 blur-xl opacity-60"
                      style={{ backgroundColor: persona.glowColor }}
                    />
                  )}

                  {/* Header Row: Stage Number, Tagline & Icon */}
                  <div className="flex items-center justify-between gap-3 mb-5">
                    <div className="flex items-center gap-3">
                      <div
                        className={cn(
                          'w-11 h-11 rounded-xl flex items-center justify-center transition-colors duration-200 border',
                          isHovered
                            ? `${persona.accentBg} ${persona.accentColor} ${persona.accentBorder} shadow-xs`
                            : 'bg-muted/60 text-muted-foreground border-border/50 group-hover:text-foreground'
                        )}
                      >
                        <IconComponent className="w-5 h-5 transition-transform duration-300 group-hover:scale-110" />
                      </div>

                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-2xs font-mono font-bold text-muted-foreground/80">
                            ROLE {persona.roleNumber}
                          </span>
                          <span className="w-1 h-1 rounded-full bg-border" />
                          <span
                            className={cn(
                              'text-[10px] font-mono font-semibold uppercase tracking-wider',
                              isHovered ? persona.accentColor : 'text-muted-foreground'
                            )}
                          >
                            {persona.tagline}
                          </span>
                        </div>
                        <h3 className="text-xl font-bold text-foreground tracking-tight leading-snug">
                          {persona.title}
                        </h3>
                      </div>
                    </div>

                    <div className="w-6 h-6 rounded-full border border-border/60 flex items-center justify-center text-muted-foreground/60 group-hover:text-foreground group-hover:border-border transition-colors">
                      <ArrowUpRight className="w-3.5 h-3.5" />
                    </div>
                  </div>

                  {/* Body Text */}
                  <p className="text-sm text-muted-foreground leading-relaxed mb-6">
                    {persona.description}
                  </p>

                  {/* Capability Badge & Subcapabilities */}
                  <div className="pt-4 border-t border-border/50 flex flex-col gap-2.5">
                    <div className="flex items-center justify-between text-xs font-mono">
                      <span className="text-muted-foreground font-medium">Core Capability:</span>
                      <span
                        className={cn(
                          'font-semibold text-right truncate pl-2',
                          isHovered ? persona.accentColor : 'text-foreground'
                        )}
                      >
                        {persona.capability}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      {persona.subCapabilities.map((sub) => (
                        <span
                          key={sub}
                          className="px-2 py-0.5 rounded-md bg-muted/50 border border-border/50 text-[11px] font-mono text-muted-foreground"
                        >
                          {sub}
                        </span>
                      ))}
                    </div>
                  </div>
                </motion.div>
                </motion.div>
              )
            })}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
