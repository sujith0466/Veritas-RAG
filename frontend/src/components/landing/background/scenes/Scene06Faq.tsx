import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 06 — Unified FAQ + Final CTA + Footer
 * Concept: Knowledge Exploration & Enterprise Horizon Environment
 * Calm, sunlit architectural glass gallery spanning the full unified final section
 * with restrained scroll-linked camera drift and balanced readability scrims.
 */
export function Scene06Faq({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-14, 14])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.02, 1.05, 1.07])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep Serene Knowledge Library Backdrop */}
      <motion.div
        style={
          enableMotion
            ? {
                y: cameraY,
                scale: cameraScale,
                backfaceVisibility: 'hidden',
                willChange: isInView ? 'transform' : 'auto',
              }
            : { scale: 1.02 }
        }
        className="absolute -inset-6 overflow-hidden"
      >
        <img
          src="/faq-knowledge-library.jpg"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.58] md:opacity-[0.70] dark:opacity-[0.38] dark:md:opacity-[0.50] select-none contrast-[1.04] saturate-[1.05]"
        />
      </motion.div>

      {/* 2. Seamless Edge Vignette & Combined FAQ/CTA/Footer Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background)) 0%, transparent 10%, transparent 66%, hsl(var(--background) / 0.52) 84%, hsl(var(--background) / 0.86) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 68% 62% at 50% 42%, hsl(var(--background) / 0.54) 0%, hsl(var(--background) / 0.20) 64%, transparent 100%)',
        }}
      />

      {/* 3. Gentle Skylight Breathing Glow (Active Only When In View) */}
      {animateLoop && (
        <motion.div
          className="hidden md:block absolute top-[2%] left-[20%] right-[20%] h-56 rounded-full"
          style={{
            background: 'radial-gradient(ellipse, rgba(45, 212, 191, 0.12) 0%, transparent 70%)',
          }}
          animate={{ opacity: [0.25, 0.55, 0.25] }}
          transition={{ duration: 7, repeat: Infinity, ease: 'easeInOut' }}
        />
      )}
    </>
  )
}
