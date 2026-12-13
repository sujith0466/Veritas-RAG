import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 05 — Use Cases
 * Concept: Real-World Enterprise Knowledge Environments
 * Pairs the interconnected enterprise campus atrium backdrop with scroll-driven
 * camera pan/depth and subtle multi-pavilion pathway illumination.
 */
export function Scene05UseCases({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-22, 22])
  const cameraX = useTransform(smoothProgress, [0, 1], [-12, 12])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.03, 1.08, 1.12])
  const pavilionGlowY = useTransform(smoothProgress, [0, 1], [28, -28])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep Enterprise Knowledge Pavilions Backdrop */}
      <motion.div
        style={
          enableMotion
            ? { y: cameraY, x: cameraX, scale: cameraScale, willChange: isInView ? 'transform' : 'auto' }
            : { scale: 1.03 }
        }
        className="absolute -inset-6 overflow-hidden"
      >
        <img
          src="/usecases-enterprise-worlds.jpg"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.60] md:opacity-[0.76] dark:opacity-[0.38] dark:md:opacity-[0.52] select-none contrast-[1.03] saturate-[1.06]"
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
            'radial-gradient(ellipse 68% 62% at 50% 50%, hsl(var(--background) / 0.44) 0%, hsl(var(--background) / 0.14) 66%, transparent 100%)',
        }}
      />

      {/* 3. Multi-Pavilion Atmospheric Accents */}
      <motion.div
        style={enableMotion ? { y: pavilionGlowY } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 32% 45% at 14% 40%, rgba(13, 148, 136, 0.13), transparent 70%), radial-gradient(ellipse 32% 45% at 86% 42%, rgba(14, 165, 233, 0.12), transparent 70%), radial-gradient(ellipse 30% 40% at 52% 28%, rgba(99, 102, 241, 0.09), transparent 70%)',
          }}
        />
      </motion.div>

      {/* 4. Skybridge Information Pathway Pulses & Domain Knowledge Nodes (Active Only When In View) */}
      {animateLoop && (
        <>
          <motion.div
            className="hidden md:block absolute top-[38%] left-[18%] right-[18%] h-[2px] overflow-hidden"
          >
            <motion.div
              className="w-44 h-full bg-gradient-to-r from-transparent via-teal-400/75 to-sky-400/70"
              animate={{ x: ['-20%', '580%'], opacity: [0, 0.85, 0.85, 0] }}
              transition={{ duration: 6.5, repeat: Infinity, ease: 'easeInOut' }}
            />
          </motion.div>
          <motion.div
            className="hidden md:block absolute bottom-[16%] left-[14%] right-[14%] h-[2px] overflow-hidden"
          >
            <motion.div
              className="w-40 h-full bg-gradient-to-r from-transparent via-indigo-400/65 to-teal-400/75"
              animate={{ x: ['580%', '-20%'], opacity: [0, 0.8, 0.8, 0] }}
              transition={{ duration: 7.4, repeat: Infinity, ease: 'easeInOut', delay: 1.6 }}
            />
          </motion.div>

          {/* Domain Knowledge Graph Clusters Inside Left/Right Pavilions */}
          <svg
            aria-hidden="true"
            className="hidden md:block absolute inset-0 w-full h-full pointer-events-none opacity-[0.24]"
            viewBox="0 0 1200 720"
            preserveAspectRatio="none"
          >
            <g stroke="#0d9488" strokeWidth="1" fill="none" strokeDasharray="3 5">
              <path d="M 110 250 L 210 220 L 270 300 L 160 340 Z" />
              <path d="M 210 220 L 420 275 L 780 275 L 990 220" stroke="#0ea5e9" strokeOpacity="0.65" />
              <path d="M 990 220 L 1090 260 L 1040 350 L 930 305 Z" />
            </g>
            <g fill="#14b8a6">
              <circle cx="110" cy="250" r="3" />
              <circle cx="210" cy="220" r="3.5" />
              <circle cx="270" cy="300" r="2.5" />
              <circle cx="160" cy="340" r="3" />
              <circle cx="420" cy="275" r="3" fill="#0ea5e9" />
              <circle cx="780" cy="275" r="3" fill="#0ea5e9" />
              <circle cx="990" cy="220" r="3.5" />
              <circle cx="1090" cy="260" r="3" />
              <circle cx="1040" cy="350" r="2.5" />
              <circle cx="930" cy="305" r="3" />
            </g>
          </svg>
        </>
      )}
    </>
  )
}
