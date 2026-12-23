import { useId } from 'react'
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'

/**
 * Single shared, continuous atmospheric environment spanning all eight landing sections.
 * Uses CSS radial lighting + a lightweight SVG blueprint grid driven by overall page scroll,
 * with zero canvas/WebGL/heavy blur and full reduced-motion/mobile simplification.
 */
export function SectionMidgroundAtmosphere() {
  const patternId = useId()
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enableMotion = isDesktop && !shouldReduceMotion && !prefersReducedMotion

  const { scrollYProgress } = useScroll()
  const smoothScroll = useSpring(scrollYProgress, {
    stiffness: 180,
    damping: 27,
    mass: 1.0,
    restDelta: 0.0005,
  })

  const gridY = useTransform(smoothScroll, [0, 1], [0, -96])
  const primaryOrbY = useTransform(smoothScroll, [0, 0.5, 1], ['-10vh', '22vh', '55vh'])
  const secondaryOrbY = useTransform(smoothScroll, [0, 0.5, 1], ['65vh', '30vh', '-5vh'])

  return (
    <div
      aria-hidden="true"
      data-continuous-atmosphere="true"
      className="fixed inset-0 pointer-events-none overflow-hidden z-[9]"
    >
      {/* Evolving ambient radial light plane (GPU transform3d only) */}
      <motion.div
        style={{
          y: enableMotion ? primaryOrbY : '10vh',
          background:
            'radial-gradient(ellipse 55% 45% at 22% 35%, hsl(175 84% 26% / 0.038), transparent 70%)',
        }}
        className="absolute top-0 inset-x-0 h-[70vh]"
      />
      <motion.div
        style={{
          y: enableMotion ? secondaryOrbY : '45vh',
          background:
            'radial-gradient(ellipse 55% 45% at 78% 55%, hsl(210 80% 52% / 0.032), transparent 70%)',
        }}
        className="absolute top-0 inset-x-0 h-[70vh]"
      />

      {/* Continuous subtle blueprint grid drifting smoothly with overall scroll */}
      <motion.div
        style={{ y: enableMotion ? gridY : 0 }}
        className="absolute -inset-y-24 inset-x-0"
      >
        <svg
          className="w-full h-full opacity-[0.02] dark:opacity-[0.035] text-foreground"
          style={{
            maskImage: 'radial-gradient(ellipse 85% 75% at 50% 50%, black 35%, transparent 90%)',
            WebkitMaskImage:
              'radial-gradient(ellipse 85% 75% at 50% 50%, black 35%, transparent 90%)',
          }}
          xmlns="http://www.w3.org/2000/svg"
        >
          <defs>
            <pattern id={patternId} width="32" height="32" patternUnits="userSpaceOnUse">
              <path d="M 32 0 L 0 0 0 32" fill="none" stroke="currentColor" strokeWidth="0.6" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill={`url(#${patternId})`} />
        </svg>
      </motion.div>
    </div>
  )
}
