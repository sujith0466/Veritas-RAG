import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 04 — Architecture Overview
 * Concept: Enterprise AI Architecture Environment
 * Pairs the multi-bay RAG architectural ecosystem backdrop with scroll-linked
 * camera depth, conduit illumination pulses, and elevated bridge light flows.
 */
export function Scene04Architecture({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-26, 26])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.03, 1.09, 1.13])
  const conduitY = useTransform(smoothProgress, [0, 1], [36, -36])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep Enterprise AI Architecture Ecosystem Backdrop */}
      <motion.div
        style={
          enableMotion
            ? { y: cameraY, scale: cameraScale, willChange: isInView ? 'transform' : 'auto' }
            : { scale: 1.03 }
        }
        className="absolute -inset-6 overflow-hidden"
      >
        <img
          src="/architecture-rag-ecosystem.jpg"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.58] md:opacity-[0.76] dark:opacity-[0.38] dark:md:opacity-[0.52] select-none contrast-[1.04] saturate-[1.08]"
        />
      </motion.div>

      {/* 2. Seamless Edge Vignette & Central Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background)) 0%, transparent 15%, transparent 85%, hsl(var(--background)) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 68% 62% at 50% 50%, hsl(var(--background) / 0.45) 0%, hsl(var(--background) / 0.16) 65%, transparent 100%)',
        }}
      />

      {/* 3. Volumetric Conduit & Processing Bay Lighting */}
      <motion.div
        style={enableMotion ? { y: conduitY } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 34% 48% at 24% 48%, rgba(14, 165, 233, 0.14), transparent 70%), radial-gradient(ellipse 34% 48% at 76% 48%, rgba(139, 92, 246, 0.11), transparent 70%), radial-gradient(ellipse 40% 42% at 50% 62%, rgba(13, 148, 136, 0.13), transparent 70%)',
          }}
        />
      </motion.div>

      {/* 4. Elevated Bridge & Conduit Signal Pulses (Active Only When In View) */}
      {animateLoop && (
        <>
          <motion.div
            className="hidden md:block absolute top-[34%] left-[12%] right-[12%] h-[2px] overflow-hidden"
          >
            <motion.div
              className="w-48 h-full bg-gradient-to-r from-transparent via-cyan-400/80 to-violet-400/65"
              animate={{ x: ['-20%', '620%'], opacity: [0, 0.85, 0.85, 0] }}
              transition={{ duration: 5.5, repeat: Infinity, ease: 'easeInOut' }}
            />
          </motion.div>
          <motion.div
            className="hidden md:block absolute top-[56%] left-[14%] right-[14%] h-[2px] overflow-hidden"
          >
            <motion.div
              className="w-44 h-full bg-gradient-to-r from-transparent via-emerald-400/75 to-sky-400/70"
              animate={{ x: ['620%', '-20%'], opacity: [0, 0.8, 0.8, 0] }}
              transition={{ duration: 6.6, repeat: Infinity, ease: 'easeInOut', delay: 1.5 }}
            />
          </motion.div>
        </>
      )}
    </>
  )
}
