import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { useInView, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { getLayeredAnchorTop, useLayeredStackLayoutVersion } from '@/pages/landing/components/LayeredSection'
import { Scene01Platform } from './scenes/Scene01Platform'
import { Scene02Why } from './scenes/Scene02Why'
import { Scene03Security } from './scenes/Scene03Security'

const Scene04Architecture = lazy(() =>
  import('./scenes/Scene04Architecture').then((m) => ({ default: m.Scene04Architecture }))
)
const Scene05UseCases = lazy(() =>
  import('./scenes/Scene05UseCases').then((m) => ({ default: m.Scene05UseCases }))
)
const Scene06Faq = lazy(() =>
  import('./scenes/Scene06Faq').then((m) => ({ default: m.Scene06Faq }))
)
const Scene07Closing = lazy(() =>
  import('./scenes/Scene07Closing').then((m) => ({ default: m.Scene07Closing }))
)

export type SectionBackgroundVariant =
  | 'platform'
  | 'why'
  | 'security'
  | 'architecture'
  | 'use-cases'
  | 'faq'
  | 'closing'

interface SectionCinematicBackgroundProps {
  variant: SectionBackgroundVariant
}

const BG_SPRING_CONFIG = {
  stiffness: 120,
  damping: 26,
  mass: 0.55,
  restDelta: 0.001,
}

/**
 * SectionCinematicBackground — viewport-aware, scroll-synchronized 3D scene orchestrator.
 * Maps true document-flow bounds (via getLayeredAnchorTop) to smoothProgress so each
 * section's 3D environment responds continuously through entry, sticky pinning, and exit,
 * while pausing ambient loops when off-screen.
 */
export function SectionCinematicBackground({ variant }: SectionCinematicBackgroundProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enableMotion = isDesktop && !shouldReduceMotion && !prefersReducedMotion
  const isInView = useInView(containerRef, { margin: '200px 0px' })

  const { scrollY } = useScroll()
  const stackLayoutVersion = useLayeredStackLayoutVersion()
  const [scrollRange, setScrollRange] = useState<[number, number]>([0, 1200])

  useEffect(() => {
    if (!enableMotion) return

    const el = containerRef.current
    if (!el) return

    const layerEl = (el.closest('[data-layered-section]') as HTMLElement | null) ?? el

    const updateRange = () => {
      const vh = window.innerHeight || 900
      const anchorTop = getLayeredAnchorTop(layerEl)
      const height = layerEl.offsetHeight || vh
      const start = Math.max(0, Math.round(anchorTop - vh))
      const end = Math.max(start + 400, Math.round(anchorTop + height))
      setScrollRange((prev) => (prev[0] === start && prev[1] === end ? prev : [start, end]))
    }

    updateRange()

    if (stackLayoutVersion !== null) return

    let rafId = 0
    const scheduleUpdate = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        updateRange()
      })
    }

    let resizeObserver: ResizeObserver | undefined
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(scheduleUpdate)
      resizeObserver.observe(layerEl)
    }

    window.addEventListener('resize', scheduleUpdate, { passive: true })
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      resizeObserver?.disconnect()
      window.removeEventListener('resize', scheduleUpdate)
    }
  }, [enableMotion, stackLayoutVersion])

  const rawProgress = useTransform(scrollY, scrollRange, [0, 1], { clamp: true })
  const smoothProgress = useSpring(rawProgress, BG_SPRING_CONFIG)
  const sceneProps = { smoothProgress, enableMotion, isInView }

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      data-section-bg={variant}
      data-scene-active={isInView ? 'true' : 'false'}
      className="pointer-events-none absolute inset-0 overflow-hidden z-0"
    >
      {variant === 'platform' && <Scene01Platform {...sceneProps} />}
      {variant === 'why' && <Scene02Why {...sceneProps} />}
      {variant === 'security' && <Scene03Security {...sceneProps} />}
      {(variant === 'architecture' || variant === 'use-cases' || variant === 'faq' || variant === 'closing') && (
        <Suspense fallback={null}>
          {variant === 'architecture' && <Scene04Architecture {...sceneProps} />}
          {variant === 'use-cases' && <Scene05UseCases {...sceneProps} />}
          {variant === 'faq' && <Scene06Faq {...sceneProps} />}
          {variant === 'closing' && <Scene07Closing {...sceneProps} />}
        </Suspense>
      )}
    </div>
  )
}
