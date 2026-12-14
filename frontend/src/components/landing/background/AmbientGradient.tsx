import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'

/**
 * AmbientGradient — very soft, subtle radial gradients for a premium minimal background.
 * Responds to overall page scroll progress on desktop so ambient lighting evolves
 * continuously rather than restarting per section.
 */
export function AmbientGradient({ paused = false }: { paused?: boolean }) {
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const freezeAnimation = Boolean(shouldReduceMotion || prefersReducedMotion || paused || !isDesktop)

  const { scrollYProgress } = useScroll()
  const smoothScroll = useSpring(scrollYProgress, {
    stiffness: 90,
    damping: 26,
    mass: 0.8,
    restDelta: 0.001,
  })

  const tealX = useTransform(smoothScroll, [0, 0.35, 0.7, 1], [0, 70, -35, 25])
  const tealY = useTransform(smoothScroll, [0, 0.35, 0.7, 1], [0, 90, 30, -45])
  const indigoX = useTransform(smoothScroll, [0, 0.35, 0.7, 1], [0, -65, 45, -25])
  const indigoY = useTransform(smoothScroll, [0, 0.35, 0.7, 1], [0, -75, 50, -20])

  return (
    <div className="absolute inset-0 overflow-hidden pointer-events-none z-0">
      {/* Very soft teal glow — pre-feathered radial gradient avoids expensive CSS blur() filter passes */}
      <motion.div
        animate={
          freezeAnimation
            ? { opacity: 0.03 }
            : {
                opacity: [0.025, 0.045, 0.025],
                scale: [1, 1.05, 1],
              }
        }
        transition={{ duration: 25, repeat: Infinity, ease: 'easeInOut' }}
        className="absolute -top-[16%] -left-[11%] w-[72vw] h-[72vh] rounded-full"
        style={{
          background:
            'radial-gradient(circle at center, hsl(175 84% 26%) 0%, hsl(175 84% 26% / 0.45) 32%, transparent 70%)',
          ...(freezeAnimation ? {} : { x: tealX, y: tealY }),
        }}
      />

      {/* Very soft blue/indigo glow — pre-feathered radial gradient counter-drifts with page scroll */}
      <motion.div
        animate={
          freezeAnimation
            ? { opacity: 0.02 }
            : {
                opacity: [0.018, 0.038, 0.018],
                scale: [1, 1.07, 1],
              }
        }
        transition={{ duration: 30, repeat: Infinity, ease: 'easeInOut', delay: 4 }}
        className="absolute -bottom-[16%] -right-[11%] w-[72vw] h-[72vh] rounded-full"
        style={{
          background:
            'radial-gradient(circle at center, hsl(245 60% 55%) 0%, hsl(245 60% 55% / 0.42) 32%, transparent 70%)',
          ...(freezeAnimation ? {} : { x: indigoX, y: indigoY }),
        }}
      />
    </div>
  )
}
