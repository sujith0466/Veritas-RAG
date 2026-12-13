import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 02 — Why Veritas RAG
 * Concept: Enterprise Knowledge Intelligence Facility
 * Uses a bespoke 3D architectural facility backdrop paired with scroll-driven
 * camera depth/pan, center validation-chamber light sweeps, emerald core illumination,
 * and directional information-flow streams (Ingestion -> Retrieval -> Validation -> Intelligence).
 */
export function Scene02Why({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-28, 28])
  const cameraX = useTransform(smoothProgress, [0, 1], [14, -18])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.04, 1.09, 1.13])
  const lightShiftX = useTransform(smoothProgress, [0, 1], [-40, 40])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep 3D Architectural Facility Backdrop with Scroll-Linked Camera Progression */}
      <motion.div
        style={
          enableMotion
            ? { y: cameraY, x: cameraX, scale: cameraScale, willChange: isInView ? 'transform' : 'auto' }
            : { scale: 1.03 }
        }
        className="absolute -inset-6 overflow-hidden"
      >
        <img
          src="/why-knowledge-facility-v2.png"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.65] md:opacity-[0.82] dark:opacity-[0.44] dark:md:opacity-[0.60] select-none contrast-[1.06] saturate-[1.08]"
        />
      </motion.div>

      {/* 2. Seamless Edge Vignette & Central Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background)) 0%, transparent 14%, transparent 86%, hsl(var(--background)) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 62% 56% at 50% 52%, hsl(var(--background) / 0.42) 0%, hsl(var(--background) / 0.14) 60%, transparent 100%)',
        }}
      />

      {/* 3. Scroll-Responsive Volumetric Facility Lighting (Amber Intake -> Cyan Chamber -> Emerald Core) */}
      <motion.div
        style={enableMotion ? { x: lightShiftX } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 36% 50% at 14% 48%, rgba(217, 119, 6, 0.11), transparent 72%), radial-gradient(ellipse 30% 48% at 50% 45%, rgba(6, 182, 212, 0.13), transparent 70%), radial-gradient(ellipse 36% 52% at 86% 54%, rgba(13, 148, 136, 0.16), transparent 72%)',
          }}
        />
      </motion.div>

      {/* 4. Center Validation Chamber Scanning Illumination (Active Only When In View) */}
      {animateLoop && (
        <motion.div
          className="hidden md:block absolute top-[12%] bottom-[16%] left-[38%] w-[22%] overflow-hidden"
          initial={{ opacity: 0 }}
          animate={{ opacity: [0.15, 0.45, 0.15] }}
          transition={{ duration: 6.5, repeat: Infinity, ease: 'easeInOut' }}
        >
          <motion.div
            className="w-28 h-full"
            style={{
              background:
                'linear-gradient(to right, transparent 0%, rgba(34, 211, 238, 0.22) 50%, transparent 100%)',
            }}
            animate={{ x: ['-40%', '240%', '-40%'] }}
            transition={{ duration: 8, repeat: Infinity, ease: 'easeInOut' }}
          />
        </motion.div>
      )}

      {/* 5. Right Intelligence Core Ambient Pulse */}
      {animateLoop && (
        <motion.div
          className="hidden md:block absolute top-[24%] right-[0%] w-[32%] h-[58%] rounded-full"
          style={{
            background: 'radial-gradient(circle, rgba(16, 185, 129, 0.16) 0%, transparent 70%)',
          }}
          animate={{ opacity: [0.35, 0.7, 0.35], scale: [0.96, 1.05, 0.96] }}
          transition={{ duration: 5.5, repeat: Infinity, ease: 'easeInOut' }}
        />
      )}

      {/* 6. Directional Information-Flow Streams (Archive -> Chamber -> Core) */}
      {animateLoop && (
        <div className="hidden md:block absolute inset-x-0 bottom-[14%] h-24 overflow-hidden">
          <motion.div
            className="absolute top-4 left-0 w-44 h-[2px] bg-gradient-to-r from-transparent via-amber-400/55 via-50% to-cyan-400/70 blur-[0.5px]"
            animate={{ x: ['-10%', '720%'], opacity: [0, 0.85, 0.85, 0] }}
            transition={{ duration: 6.2, repeat: Infinity, ease: 'easeInOut' }}
          />
          <motion.div
            className="absolute top-12 left-0 w-56 h-[2px] bg-gradient-to-r from-transparent via-cyan-400/60 to-emerald-400/75 blur-[0.5px]"
            animate={{ x: ['-15%', '680%'], opacity: [0, 0.8, 0.8, 0] }}
            transition={{ duration: 7.4, repeat: Infinity, ease: 'easeInOut', delay: 2.2 }}
          />
        </div>
      )}
    </>
  )
}
