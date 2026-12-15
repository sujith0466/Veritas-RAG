import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 01 — Platform Metrics + Product Showcase
 * Concept: Veritas Intelligence Engine
 * Pairs the bespoke 3D orbital intelligence core & knowledge monoliths backdrop
 * with scroll-driven camera depth, subtle ambient telemetry pulses, and data-stream sweeps.
 */
export function Scene01Platform({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-24, 24])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.03, 1.07, 1.11])
  const lightShiftY = useTransform(smoothProgress, [0, 1], [35, -35])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep 3D Veritas Intelligence Engine Backdrop */}
      <div className="absolute inset-0 bg-[#041016]" />
      <motion.div
        style={
          enableMotion
            ? { y: cameraY, scale: cameraScale, willChange: isInView ? 'transform' : 'auto' }
            : { scale: 1.03 }
        }
        className="absolute -inset-6 overflow-hidden"
      >
        <img
          src="/images/landing/veritas-intelligence-engine.webp"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-[60%_38%] md:object-[54%_42%] opacity-[0.86] md:opacity-[0.92] select-none contrast-[1.04] saturate-[1.04]"
        />
      </motion.div>

      {/* 2. Restrained Dark-Petrol Edge Vignette & Subtle Central Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, rgba(4, 16, 22, 0.55) 0%, transparent 10%, transparent 90%, rgba(4, 16, 22, 0.65) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 70% 56% at 50% 44%, rgba(4, 16, 22, 0.28) 0%, rgba(4, 16, 22, 0.10) 65%, transparent 100%)',
        }}
      />

      {/* 3. Volumetric Telemetry Wall Illumination */}
      <motion.div
        style={enableMotion ? { y: lightShiftY } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 35% 55% at 18% 52%, rgba(14, 165, 233, 0.14), transparent 72%), radial-gradient(ellipse 35% 55% at 82% 52%, rgba(13, 148, 136, 0.15), transparent 72%)',
          }}
        />
      </motion.div>

      {/* 4. Synchronized Telemetry Wall Light Pulses (Active Only When In View, Radial Gradients) */}
      {animateLoop && (
        <>
          <motion.div
            className="hidden md:block absolute top-[18%] left-[0%] w-[32%] h-[58%] rounded-full"
            style={{
              background: 'radial-gradient(circle, rgba(56, 189, 248, 0.16) 0%, transparent 70%)',
            }}
            animate={{ opacity: [0.3, 0.65, 0.3], scale: [0.97, 1.04, 0.97] }}
            transition={{ duration: 5.2, repeat: Infinity, ease: 'easeInOut' }}
          />
          <motion.div
            className="hidden md:block absolute top-[18%] right-[0%] w-[32%] h-[58%] rounded-full"
            style={{
              background: 'radial-gradient(circle, rgba(45, 212, 191, 0.16) 0%, transparent 70%)',
            }}
            animate={{ opacity: [0.3, 0.65, 0.3], scale: [0.97, 1.04, 0.97] }}
            transition={{ duration: 5.8, repeat: Infinity, ease: 'easeInOut', delay: 1.4 }}
          />
          <motion.div
            className="hidden md:block absolute top-[48%] left-0 w-52 h-[2px] bg-gradient-to-r from-transparent via-cyan-400/70 to-emerald-400/60"
            animate={{ x: ['-15%', '720%'], opacity: [0, 0.85, 0.85, 0] }}
            transition={{ duration: 6.4, repeat: Infinity, ease: 'easeInOut' }}
          />
          {/* Subtle Sparse-Dense Vector Index Grid Markers on Side Glass Bays */}
          <svg
            aria-hidden="true"
            className="hidden md:block absolute inset-0 w-full h-full pointer-events-none opacity-[0.22]"
            viewBox="0 0 1200 720"
            preserveAspectRatio="none"
          >
            <g stroke="#0ea5e9" strokeWidth="1" fill="none" strokeDasharray="3 5">
              <line x1="72" y1="220" x2="220" y2="220" />
              <line x1="72" y1="265" x2="195" y2="265" />
              <line x1="72" y1="310" x2="235" y2="310" />
              <line x1="980" y1="220" x2="1128" y2="220" />
              <line x1="1005" y1="265" x2="1128" y2="265" />
              <line x1="965" y1="310" x2="1128" y2="310" />
            </g>
            <g fill="#14b8a6">
              <circle cx="220" cy="220" r="2.5" />
              <circle cx="195" cy="265" r="2.5" />
              <circle cx="235" cy="310" r="2.5" />
              <circle cx="980" cy="220" r="2.5" />
              <circle cx="1005" cy="265" r="2.5" />
              <circle cx="965" cy="310" r="2.5" />
            </g>
          </svg>
        </>
      )}
    </>
  )
}
