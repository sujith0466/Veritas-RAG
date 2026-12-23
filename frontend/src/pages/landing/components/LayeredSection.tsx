import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { motion, useReducedMotion, useScroll, useSpring, useTransform, type MotionValue } from 'framer-motion'
import { cn } from '@/utils/cn'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'

export type LayeredSectionSurface = 'transparent' | 'background' | 'surface' | 'dark'

interface LayeredStackContextValue {
  layoutVersion: number
}

const LayeredStackContext = createContext<LayeredStackContextValue | null>(null)
const LayeredSectionProgressContext = createContext<MotionValue<number> | null>(null)

/**
 * Provides a single shared ResizeObserver + resize listener for the entire
 * `LayeredSection` stack so downstream sections recalculate bounds cleanly
 * when dynamic content (tabs, accordions) changes height.
 */
export function LayeredStackProvider({
  stackRef,
  children,
}: {
  stackRef: React.RefObject<HTMLDivElement | null>
  children: React.ReactNode
}) {
  const [layoutVersion, setLayoutVersion] = useState(0)

  useEffect(() => {
    if (typeof window === 'undefined') return
    const stackEl = stackRef.current
    if (!stackEl) return

    let rafId = 0
    const bumpVersion = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        setLayoutVersion((v) => v + 1)
      })
    }

    let resizeObserver: ResizeObserver | undefined
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(bumpVersion)
      resizeObserver.observe(stackEl)
      for (const child of Array.from(stackEl.children)) {
        resizeObserver.observe(child)
      }
    }

    window.addEventListener('resize', bumpVersion, { passive: true })
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      resizeObserver?.disconnect()
      window.removeEventListener('resize', bumpVersion)
    }
  }, [stackRef])

  const contextValue = useMemo(() => ({ layoutVersion }), [layoutVersion])

  return (
    <LayeredStackContext.Provider value={contextValue}>
      {children}
    </LayeredStackContext.Provider>
  )
}

export function useLayeredStackLayoutVersion(): number | null {
  const ctx = useContext(LayeredStackContext)
  return ctx ? ctx.layoutVersion : null
}

/**
 * Returns the true document-flow top offset (in px) of an element inside a
 * `LayeredSection` stack, unaffected by CSS `position: sticky` pinning.
 */
export function getLayeredAnchorTop(el: HTMLElement): number {
  const layer = el.closest('[data-layered-section]') as HTMLElement | null
  const stack = layer?.parentElement
  if (!layer || !stack) {
    return el.getBoundingClientRect().top + window.scrollY
  }

  const stackTop = stack.getBoundingClientRect().top + window.scrollY
  let precedingHeight = 0
  for (const child of Array.from(stack.children)) {
    if (child === layer) break
    precedingHeight += (child as HTMLElement).offsetHeight || 0
  }

  const layerFlowTop = stackTop + precedingHeight
  const internalOffset =
    el === layer ? 0 : el.getBoundingClientRect().top - layer.getBoundingClientRect().top

  return layerFlowTop + internalOffset
}

export function useLayeredSectionProgress(): MotionValue<number> | null {
  return useContext(LayeredSectionProgressContext)
}

/**
 * Computes normalized [0, 1] scroll progress for a section inside a sticky
 * `LayeredSection` stack using true document-flow coordinates (`getLayeredAnchorTop`)
 * instead of `useScroll({ target })`, which stalls/jumps when a parent is sticky-pinned.
 */
export function useLayeredScrollProgress(
  targetRef: React.RefObject<HTMLElement | null>,
  enabled: boolean
) {
  const sharedSectionProgress = useContext(LayeredSectionProgressContext)
  const stackLayoutVersion = useLayeredStackLayoutVersion()
  const { scrollY } = useScroll()
  const [scrollRange, setScrollRange] = useState<[number, number]>([0, 1000])

  useEffect(() => {
    // When enclosed in a LayeredSection with shared progress, skip duplicate range tracking
    if (sharedSectionProgress || !enabled) return
    const el = targetRef.current
    if (!el || typeof window === 'undefined') return

    const layerEl = (el.closest('[data-layered-section]') as HTMLElement | null) ?? el

    const updateRange = () => {
      const vh = window.innerHeight || 900
      const anchorTop = getLayeredAnchorTop(layerEl)
      const height = layerEl.offsetHeight || vh
      const start = Math.max(0, Math.round(anchorTop - vh))
      const end = Math.max(start + 300, Math.round(anchorTop + height))
      setScrollRange((prev) => (prev[0] === start && prev[1] === end ? prev : [start, end]))
    }

    updateRange()

    // If inside LayeredStackProvider, stackLayoutVersion drives updates without extra resize listeners
    if (stackLayoutVersion !== null) return

    let rafId = 0
    const scheduleUpdate = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        updateRange()
      })
    }

    window.addEventListener('resize', scheduleUpdate, { passive: true })
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      window.removeEventListener('resize', scheduleUpdate)
    }
  }, [enabled, targetRef, sharedSectionProgress, stackLayoutVersion])

  const rawProgress = useTransform(scrollY, scrollRange, [0, 1], { clamp: true })
  const localSmoothProgress = useSpring(rawProgress, {
    stiffness: 280,
    damping: 33,
    mass: 0.95,
    restDelta: 0.0005,
  })

  return sharedSectionProgress ?? localSmoothProgress
}

interface LayeredSectionProps {
  id?: string
  index: number
  sectionId: string
  surface?: LayeredSectionSurface
  background?: React.ReactNode
  className?: string
  children: React.ReactNode
}

const LAYER_SPRING_CONFIG = {
  stiffness: 280,
  damping: 33,
  mass: 0.95,
  restDelta: 0.0005,
}

function LayeredIncomingEffects({
  scrollY,
  entryRange,
  children,
}: {
  scrollY: MotionValue<number>
  entryRange: [number, number]
  children: React.ReactNode
}) {
  const rawProgress = useTransform(scrollY, entryRange, [0, 1], { clamp: true })
  const smoothProgress = useSpring(rawProgress, LAYER_SPRING_CONFIG)

  const edgeShadowOpacity = useTransform(smoothProgress, [0, 0.25, 0.7, 1], [0.15, 0.65, 0.92, 1])
  const sheenOpacity = useTransform(smoothProgress, [0, 0.5, 1], [0, 0.7, 0.25])
  const layerY = useTransform(smoothProgress, [0, 1], [18, 0])
  const layerScale = useTransform(smoothProgress, [0, 1], [0.992, 1])

  return (
    <>
      <motion.div
        aria-hidden="true"
        style={{ opacity: edgeShadowOpacity, transform: 'translateZ(0)' }}
        className="pointer-events-none absolute -top-8 inset-x-0 h-8 bg-gradient-to-t from-black/[0.07] via-black/[0.025] dark:from-black/[0.34] dark:via-black/[0.12] to-transparent"
      />
      <motion.div
        aria-hidden="true"
        style={{ opacity: sheenOpacity }}
        className="pointer-events-none absolute top-0 inset-x-0 h-16 bg-gradient-to-b from-primary/[0.035] via-primary/[0.01] to-transparent"
      />
      <motion.div style={{ y: layerY, scale: layerScale, transformOrigin: 'top center' }}>
        {children}
      </motion.div>
    </>
  )
}

function LayeredOutgoingEffects({
  scrollY,
  exitRange,
  isTransparentSurface,
  children,
}: {
  scrollY: MotionValue<number>
  exitRange: [number, number]
  isTransparentSurface: boolean
  children: React.ReactNode
}) {
  const rawProgress = useTransform(scrollY, exitRange, [0, 1], { clamp: true })
  const smoothProgress = useSpring(rawProgress, LAYER_SPRING_CONFIG)

  const exitOpacity = useTransform(smoothProgress, [0, 1], [1, 0.94])
  const exitScale = useTransform(smoothProgress, [0, 1], [1, 0.988])
  const scrimOpacity = useTransform(smoothProgress, [0, 1], [0, isTransparentSurface ? 0.05 : 0.08])

  return (
    <div className="relative w-full">
      <motion.div
        style={{
          opacity: exitOpacity,
          scale: exitScale,
          transformOrigin: 'center bottom',
        }}
      >
        {children}
      </motion.div>
      <motion.div
        aria-hidden="true"
        style={{ opacity: scrimOpacity }}
        className="pointer-events-none absolute inset-0 bg-slate-950 dark:bg-black"
      />
    </div>
  )
}

const SURFACE_CLASSES: Record<LayeredSectionSurface, string> = {
  transparent: 'bg-transparent',
  background: 'bg-background',
  surface: 'bg-surface',
  dark: 'bg-[#041016]',
}

/**
 * Wraps a landing page section as a sticky stacking layer on desktop viewports.
 *
 * - Hero (index 0) sits at the base of the stack over LandingBackground.
 * - Each subsequent section has a higher z-index and an opaque surface so it
 *   slides upward cleanly over the previous sticky layer on scroll down, and
 *   reverses identically on scroll up.
 * - Sections taller than the viewport pin at `top = viewportHeight - sectionHeight`
 *   so all internal content scrolls into view before the next layer covers it.
 * - Falls back to standard document flow on mobile (<768px) and when
 *   `prefers-reduced-motion` is enabled.
 */
export function LayeredSection({
  id,
  index,
  sectionId,
  surface = 'background',
  background,
  className,
  children,
}: LayeredSectionProps) {
  const layerRef = useRef<HTMLDivElement>(null)
  const nextLayerRef = useRef<HTMLElement | null>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const stackLayoutVersion = useLayeredStackLayoutVersion()
  const [stickyTop, setStickyTop] = useState<number>(0)
  const [hasNextLayer, setHasNextLayer] = useState<boolean>(false)
  const [layerScrollRange, setLayerScrollRange] = useState<[number, number]>([0, 1000])
  const [entryScrollRange, setEntryScrollRange] = useState<[number, number]>([0, 900])
  const [exitScrollRange, setExitScrollRange] = useState<[number, number]>([0, 900])

  const enableLayeredScroll = isDesktop && !shouldReduceMotion && !prefersReducedMotion

  const { scrollY } = useScroll()
  const rawLayerProgress = useTransform(scrollY, layerScrollRange, [0, 1], { clamp: true })
  const smoothLayerProgress = useSpring(rawLayerProgress, LAYER_SPRING_CONFIG)

  useEffect(() => {
    if (!enableLayeredScroll) {
      nextLayerRef.current = null
      setHasNextLayer(false)
      return
    }

    const nextEl = layerRef.current?.nextElementSibling as HTMLElement | null
    if (nextEl && nextEl.hasAttribute('data-layered-section')) {
      nextLayerRef.current = nextEl
      setHasNextLayer(true)
    } else {
      nextLayerRef.current = null
      setHasNextLayer(false)
    }
  }, [enableLayeredScroll])

  useEffect(() => {
    if (!enableLayeredScroll) {
      setStickyTop(0)
      return
    }

    const el = layerRef.current
    if (!el) return

    const updateMetrics = () => {
      const viewportHeight = window.innerHeight || 0
      const sectionHeight = el.offsetHeight || 0
      const nextTop =
        viewportHeight > 0 && sectionHeight > viewportHeight
          ? Math.round(viewportHeight - sectionHeight)
          : 0
      setStickyTop((prev) => (prev === nextTop ? prev : nextTop))

      const vh = viewportHeight || 900
      const anchorTop = getLayeredAnchorTop(el)
      const height = sectionHeight || vh
      const start = Math.max(0, Math.round(anchorTop - vh))
      const end = Math.max(start + 300, Math.round(anchorTop + height))
      setLayerScrollRange((prev) => (prev[0] === start && prev[1] === end ? prev : [start, end]))

      const entryStart = Math.max(0, Math.round(anchorTop - vh))
      const entryEnd = Math.max(entryStart + 100, Math.round(anchorTop))
      setEntryScrollRange((prev) =>
        prev[0] === entryStart && prev[1] === entryEnd ? prev : [entryStart, entryEnd]
      )

      const nextEl = nextLayerRef.current
      if (nextEl) {
        const nextAnchorTop = getLayeredAnchorTop(nextEl)
        const exitStart = Math.max(0, Math.round(nextAnchorTop - vh))
        const exitEnd = Math.max(exitStart + 100, Math.round(nextAnchorTop))
        setExitScrollRange((prev) =>
          prev[0] === exitStart && prev[1] === exitEnd ? prev : [exitStart, exitEnd]
        )
      }
    }

    updateMetrics()

    // When inside LayeredStackProvider, shared ResizeObserver/resize drives stackLayoutVersion
    if (stackLayoutVersion !== null) return

    let rafId = 0
    const scheduleStickyUpdate = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        updateMetrics()
      })
    }

    let resizeObserver: ResizeObserver | undefined
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(scheduleStickyUpdate)
      resizeObserver.observe(el)
    }

    window.addEventListener('resize', updateMetrics, { passive: true })

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      resizeObserver?.disconnect()
      window.removeEventListener('resize', updateMetrics)
    }
  }, [enableLayeredScroll, stackLayoutVersion])

  const isOverlayLayer = index > 0
  const contentWithExit =
    enableLayeredScroll && hasNextLayer ? (
      <LayeredOutgoingEffects
        scrollY={scrollY}
        exitRange={exitScrollRange}
        isTransparentSurface={surface === 'transparent'}
      >
        {children}
      </LayeredOutgoingEffects>
    ) : (
      children
    )

  return (
    <div
      id={id}
      ref={layerRef}
      data-layered-section={sectionId}
      data-layer-index={index}
      data-layer-mode={enableLayeredScroll ? 'sticky' : 'flow'}
      style={
        enableLayeredScroll
          ? {
              position: 'sticky',
              top: `${stickyTop}px`,
              zIndex: index + 1,
              isolation: 'isolate',
            }
          : {
              position: 'relative',
              zIndex: index + 1,
            }
      }
      className={cn(
        'w-full',
        SURFACE_CLASSES[surface],
        isOverlayLayer && enableLayeredScroll && surface !== 'dark' && 'border-t border-border/60',
        className
      )}
    >
      <LayeredSectionProgressContext.Provider value={smoothLayerProgress}>
        {background}
        {isOverlayLayer && enableLayeredScroll ? (
          <LayeredIncomingEffects scrollY={scrollY} entryRange={entryScrollRange}>
            {contentWithExit}
          </LayeredIncomingEffects>
        ) : (
          contentWithExit
        )}
      </LayeredSectionProgressContext.Provider>
    </div>
  )
}
