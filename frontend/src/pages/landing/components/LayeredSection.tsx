import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { cn } from '@/utils/cn'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'

export type LayeredSectionSurface = 'transparent' | 'background' | 'surface'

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

interface LayeredSectionProps {
  id?: string
  index: number
  sectionId: string
  surface?: LayeredSectionSurface
  className?: string
  children: React.ReactNode
}

const LAYER_SPRING_CONFIG = {
  stiffness: 240,
  damping: 30,
  mass: 0.35,
  restDelta: 0.001,
}

function LayeredIncomingEffects({
  targetRef,
  children,
}: {
  targetRef: React.RefObject<HTMLDivElement | null>
  children: React.ReactNode
}) {
  const { scrollYProgress } = useScroll({
    target: targetRef,
    offset: ['start end', 'start start'],
  })
  const smoothProgress = useSpring(scrollYProgress, LAYER_SPRING_CONFIG)

  const edgeShadowOpacity = useTransform(smoothProgress, [0, 0.25, 0.7, 1], [0.15, 0.65, 0.92, 1])
  const sheenOpacity = useTransform(smoothProgress, [0, 0.5, 1], [0, 0.7, 0.25])
  const layerScale = useTransform(smoothProgress, [0, 1], [0.992, 1])
  const layerY = useTransform(smoothProgress, [0, 1], [12, 0])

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
      <motion.div style={{ scale: layerScale, y: layerY }}>
        {children}
      </motion.div>
    </>
  )
}

function LayeredOutgoingEffects({
  nextLayerRef,
  isTransparentSurface,
  children,
}: {
  nextLayerRef: React.RefObject<HTMLElement | null>
  isTransparentSurface: boolean
  children: React.ReactNode
}) {
  const { scrollYProgress } = useScroll({
    target: nextLayerRef,
    offset: ['start end', 'start start'],
  })
  const smoothProgress = useSpring(scrollYProgress, LAYER_SPRING_CONFIG)

  const exitScale = useTransform(smoothProgress, [0, 1], [1, 0.985])
  const exitOpacity = useTransform(smoothProgress, [0, 1], [1, 0.95])
  const exitY = useTransform(smoothProgress, [0, 1], [0, -12])
  const scrimOpacity = useTransform(smoothProgress, [0, 1], [0, isTransparentSurface ? 0.04 : 0.06])

  return (
    <div className="relative w-full">
      <motion.div
        style={{
          scale: exitScale,
          opacity: exitOpacity,
          y: exitY,
          transformOrigin: '50% 60%',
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
  className,
  children,
}: LayeredSectionProps) {
  const layerRef = useRef<HTMLDivElement>(null)
  const nextLayerRef = useRef<HTMLElement | null>(null)
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const [stickyTop, setStickyTop] = useState<number>(0)
  const [hasNextLayer, setHasNextLayer] = useState<boolean>(false)

  const enableLayeredScroll = isDesktop && !shouldReduceMotion && !prefersReducedMotion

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

    const updateStickyTop = () => {
      const viewportHeight = window.innerHeight || 0
      const sectionHeight = el.offsetHeight || 0
      const nextTop =
        viewportHeight > 0 && sectionHeight > viewportHeight
          ? Math.round(viewportHeight - sectionHeight)
          : 0
      setStickyTop((prev) => (prev === nextTop ? prev : nextTop))
    }

    updateStickyTop()

    let rafId = 0
    const scheduleStickyUpdate = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(() => {
        rafId = 0
        updateStickyTop()
      })
    }

    let resizeObserver: ResizeObserver | undefined
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(scheduleStickyUpdate)
      resizeObserver.observe(el)
    }

    window.addEventListener('resize', updateStickyTop, { passive: true })

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      resizeObserver?.disconnect()
      window.removeEventListener('resize', updateStickyTop)
    }
  }, [enableLayeredScroll])

  const isOverlayLayer = index > 0
  const contentWithExit =
    enableLayeredScroll && hasNextLayer ? (
      <LayeredOutgoingEffects
        nextLayerRef={nextLayerRef}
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
        isOverlayLayer && enableLayeredScroll && 'border-t border-border/60',
        className
      )}
    >
      {isOverlayLayer && enableLayeredScroll ? (
        <LayeredIncomingEffects targetRef={layerRef}>{contentWithExit}</LayeredIncomingEffects>
      ) : (
        contentWithExit
      )}
    </div>
  )
}
