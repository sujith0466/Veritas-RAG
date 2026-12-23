import { createContext, useContext, useEffect, useState } from 'react'
import { useReducedMotion } from 'framer-motion'

const ScrollVelocityContext = createContext<boolean>(false)

const FAST_ENTER_PX_PER_MS = 2.2
const FAST_EXIT_PX_PER_MS = 0.6
const SINGLE_FRAME_JUMP_PX = 180
const IDLE_RESET_MS = 140
const MAX_ACTIVE_DT_MS = 32
const FIRST_FRAME_BOUNDED_DT_MS = 16

interface ViewportPrefs {
  isDesktop: boolean
  prefersReducedMotion: boolean
}

const viewportListeners = new Set<(prefs: ViewportPrefs) => void>()
let desktopMql: MediaQueryList | null = null
let motionMql: MediaQueryList | null = null
let sharedPrefs: ViewportPrefs = { isDesktop: false, prefersReducedMotion: false }

function readViewportPrefs(): ViewportPrefs {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return { isDesktop: false, prefersReducedMotion: false }
  }
  return {
    isDesktop: window.matchMedia('(min-width: 768px)').matches,
    prefersReducedMotion: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  }
}

function handleSharedMediaChange() {
  sharedPrefs = {
    isDesktop: desktopMql?.matches ?? false,
    prefersReducedMotion: motionMql?.matches ?? false,
  }
  viewportListeners.forEach((cb) => cb(sharedPrefs))
}

/**
 * Reference-counted shared viewport/reduced-motion subscription so multiple
 * `LayeredSection` instances share a single pair of `matchMedia` listeners.
 */
export function useLayeredViewportPrefs(): ViewportPrefs {
  const [prefs, setPrefs] = useState<ViewportPrefs>(() => readViewportPrefs())

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }

    if (viewportListeners.size === 0) {
      desktopMql = window.matchMedia('(min-width: 768px)')
      motionMql = window.matchMedia('(prefers-reduced-motion: reduce)')
      sharedPrefs = {
        isDesktop: desktopMql.matches,
        prefersReducedMotion: motionMql.matches,
      }
      if (typeof desktopMql.addEventListener === 'function') {
        desktopMql.addEventListener('change', handleSharedMediaChange)
        motionMql.addEventListener('change', handleSharedMediaChange)
      } else {
        desktopMql.addListener(handleSharedMediaChange)
        motionMql.addListener(handleSharedMediaChange)
      }
    }

    setPrefs(sharedPrefs)
    viewportListeners.add(setPrefs)

    return () => {
      viewportListeners.delete(setPrefs)
      if (viewportListeners.size === 0 && desktopMql && motionMql) {
        if (typeof desktopMql.removeEventListener === 'function') {
          desktopMql.removeEventListener('change', handleSharedMediaChange)
          motionMql.removeEventListener('change', handleSharedMediaChange)
        } else {
          desktopMql.removeListener(handleSharedMediaChange)
          motionMql.removeListener(handleSharedMediaChange)
        }
        desktopMql = null
        motionMql = null
      }
    }
  }, [])

  return prefs
}

/**
 * Tracks rapid scrolling with hysteresis and a single passive rAF-throttled
 * window scroll listener. Updates React state only on boolean transitions.
 */
export function ScrollVelocityProvider({ children }: { children: React.ReactNode }) {
  const shouldReduceMotion = useReducedMotion()
  const [isFastScrolling, setIsFastScrolling] = useState(false)

  useEffect(() => {
    if (typeof window === 'undefined' || shouldReduceMotion) {
      setIsFastScrolling(false)
      return
    }

    let rafId = 0
    let idleTimer: ReturnType<typeof setTimeout> | undefined
    let lastY = window.scrollY
    let lastTime = performance.now()
    let fastStreak = 0
    let currentFast = false
    let isIdle = true

    const setFastState = (next: boolean) => {
      if (currentFast === next) return
      currentFast = next
      setIsFastScrolling(next)
    }

    const evaluateVelocity = () => {
      rafId = 0
      const now = performance.now()
      const currentY = window.scrollY
      const dy = Math.abs(currentY - lastY)
      const rawDt = Math.max(now - lastTime, 8)
      // Bound first-frame dt after idle so an immediate large flick isn't diluted by idle duration
      const dt = isIdle
        ? Math.min(rawDt, FIRST_FRAME_BOUNDED_DT_MS)
        : Math.min(rawDt, MAX_ACTIVE_DT_MS)
      const velocity = dy / dt
      const wasIdle = isIdle
      isIdle = false

      lastY = currentY
      lastTime = now

      if (velocity > FAST_ENTER_PX_PER_MS || dy > SINGLE_FRAME_JUMP_PX) {
        fastStreak += 1
        if (
          fastStreak >= 2 ||
          dy > SINGLE_FRAME_JUMP_PX ||
          (wasIdle && velocity > FAST_ENTER_PX_PER_MS * 1.25)
        ) {
          setFastState(true)
        }
      } else if (velocity < FAST_EXIT_PX_PER_MS) {
        fastStreak = 0
        setFastState(false)
      }

      if (idleTimer !== undefined) {
        clearTimeout(idleTimer)
      }
      idleTimer = setTimeout(() => {
        idleTimer = undefined
        fastStreak = 0
        isIdle = true
        setFastState(false)
      }, IDLE_RESET_MS)
    }

    const onScroll = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(evaluateVelocity)
    }

    window.addEventListener('scroll', onScroll, { passive: true })

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      if (idleTimer !== undefined) clearTimeout(idleTimer)
      window.removeEventListener('scroll', onScroll)
    }
  }, [shouldReduceMotion])

  return (
    <ScrollVelocityContext.Provider value={isFastScrolling}>
      {children}
    </ScrollVelocityContext.Provider>
  )
}

export function useScrollVelocity(): boolean {
  return useContext(ScrollVelocityContext)
}

const visibilityListeners = new Set<(visible: boolean) => void>()
let docVisibilityAttached = false
let sharedDocVisible = true

function handleVisibilityChange() {
  sharedDocVisible = typeof document === 'undefined' ? true : !document.hidden
  visibilityListeners.forEach((cb) => cb(sharedDocVisible))
}

/**
 * Reference-counted shared `document.visibilitychange` subscription so all
 * off-screen/background scenes pause ambient GPU loops when the browser tab is hidden.
 */
export function useDocumentVisible(): boolean {
  const [visible, setVisible] = useState<boolean>(() =>
    typeof document === 'undefined' ? true : !document.hidden
  )

  useEffect(() => {
    if (typeof document === 'undefined') return

    if (visibilityListeners.size === 0 && !docVisibilityAttached) {
      sharedDocVisible = !document.hidden
      document.addEventListener('visibilitychange', handleVisibilityChange, { passive: true })
      docVisibilityAttached = true
    }

    setVisible(sharedDocVisible)
    visibilityListeners.add(setVisible)

    return () => {
      visibilityListeners.delete(setVisible)
      if (visibilityListeners.size === 0 && docVisibilityAttached) {
        document.removeEventListener('visibilitychange', handleVisibilityChange)
        docVisibilityAttached = false
      }
    }
  }, [])

  return visible
}
