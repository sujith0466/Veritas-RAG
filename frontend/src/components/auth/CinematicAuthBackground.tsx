import { useEffect, useState } from 'react'
import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from 'framer-motion'

/**
 * Cinematic Authentication Background for Veritas RAG Login & Register pages.
 * Renders the approved "Veritas Knowledge Dimension" 3D CGI artwork (WebP + JPG fallback)
 * with subtle volumetric ambient lighting, emerald light trails, and rotating orbital rings.
 *
 * Purely decorative (`pointer-events-none`, `aria-hidden="true"`), GPU-composited,
 * pauses when tab is hidden, and respects `prefers-reduced-motion`.
 */
export function CinematicAuthBackground() {
  const shouldReduceMotion = Boolean(useReducedMotion())
  const [isPageHidden, setIsPageHidden] = useState(
    () => typeof document !== 'undefined' && document.hidden
  )

  const mouseX = useMotionValue(0)
  const mouseY = useMotionValue(0)
  const smoothX = useSpring(mouseX, { damping: 55, stiffness: 80, mass: 1.5 })
  const smoothY = useSpring(mouseY, { damping: 55, stiffness: 80, mass: 1.5 })

  const bgParallaxX = useTransform(smoothX, [-1, 1], [-10, 10])
  const bgParallaxY = useTransform(smoothY, [-1, 1], [-8, 8])

  useEffect(() => {
    const handleVisibility = () => setIsPageHidden(document.hidden)
    document.addEventListener('visibilitychange', handleVisibility)

    if (shouldReduceMotion) {
      return () => document.removeEventListener('visibilitychange', handleVisibility)
    }

    const handleMouseMove = (e: MouseEvent) => {
      if (document.hidden) return
      mouseX.set((e.clientX / window.innerWidth) * 2 - 1)
      mouseY.set((e.clientY / window.innerHeight) * 2 - 1)
    }

    window.addEventListener('mousemove', handleMouseMove, { passive: true })
    return () => {
      document.removeEventListener('visibilitychange', handleVisibility)
      window.removeEventListener('mousemove', handleMouseMove)
    }
  }, [mouseX, mouseY, shouldReduceMotion])

  const animateActive = !shouldReduceMotion && !isPageHidden

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 overflow-hidden pointer-events-none select-none z-0 bg-[#04151b]"
    >
      {/* Layer 1: Approved 3D Artwork with Subtle Depth Parallax */}
      <motion.div
        style={animateActive ? { x: bgParallaxX, y: bgParallaxY } : undefined}
        className="absolute -inset-4"
      >
        <picture className="block w-full h-full">
          <source srcSet="/images/auth/veritas-knowledge-dimension.webp" type="image/webp" />
          <img
            src="/images/auth/veritas-knowledge-dimension.jpg"
            alt=""
            decoding="async"
            fetchPriority="high"
            className="w-full h-full object-cover object-center opacity-95"
          />
        </picture>
      </motion.div>

      {/* Layer 2: Central Readability Vignette & Subtle Environmental Lighting */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_44%_72%_at_50%_50%,rgba(4,21,27,0.52)_0%,rgba(4,21,27,0.18)_62%,rgba(4,21,27,0.42)_100%)]" />

      {/* Subtle Rotating Orbital Ring Accent Over Right Astrolabe */}
      <motion.div
        animate={animateActive ? { rotate: 360 } : undefined}
        transition={{ duration: 48, repeat: Infinity, ease: 'linear' }}
        className="hidden lg:block absolute right-[13%] top-[30%] w-64 h-64 rounded-full border border-amber-300/15 border-dashed"
      />
      <motion.div
        animate={animateActive ? { rotate: -360 } : undefined}
        transition={{ duration: 34, repeat: Infinity, ease: 'linear' }}
        className="hidden lg:block absolute right-[15.5%] top-[34%] w-48 h-48 rounded-full border border-emerald-400/20"
      />

      {/* Subtle Moving Emerald Light Trail */}
      {animateActive && (
        <motion.div
          animate={{ opacity: [0.18, 0.38, 0.18], scale: [0.98, 1.03, 0.98] }}
          transition={{ duration: 7, repeat: Infinity, ease: 'easeInOut' }}
          className="absolute inset-0 bg-[radial-gradient(ellipse_35%_30%_at_76%_50%,rgba(16,185,129,0.16),transparent_70%),radial-gradient(ellipse_30%_35%_at_22%_45%,rgba(20,184,166,0.12),transparent_70%)]"
        />
      )}
    </div>
  )
}
