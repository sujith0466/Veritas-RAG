import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 07 — Final CTA + Footer
 * Concept: Enterprise Intelligence Horizon
 * Pairs the cantilevered architectural horizon backdrop with scroll-driven
 * forward convergence, volumetric teal/emerald focal light, and pathway pulses.
 */
export function Scene07Closing({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-16, 14])
  const cameraScale = useTransform(smoothProgress, [0, 0.7, 1], [1.02, 1.06, 1.09])
  const horizonGlowScale = useTransform(smoothProgress, [0, 1], [0.94, 1.06])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep Enterprise Intelligence Horizon Backdrop */}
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
          src="/closing-intelligence-horizon.jpg"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.60] md:opacity-[0.76] dark:opacity-[0.38] dark:md:opacity-[0.50] select-none contrast-[1.04] saturate-[1.08]"
        />
      </motion.div>

      {/* 2. Seamless Edge Vignette & CTA/Footer Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background)) 0%, transparent 15%, hsl(var(--background) / 0.55) 72%, hsl(var(--background) / 0.88) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 68% 58% at 50% 38%, hsl(var(--background) / 0.42) 0%, hsl(var(--background) / 0.14) 66%, transparent 100%)',
        }}
      />

      {/* 3. Volumetric Teal / Emerald / Sky-Blue Horizon Focal Rays */}
      <motion.div
        style={enableMotion ? { scale: horizonGlowScale } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 52% 42% at 50% 32%, rgba(13, 148, 136, 0.16), transparent 70%), radial-gradient(ellipse 40% 34% at 50% 42%, rgba(14, 165, 233, 0.12), transparent 70%)',
          }}
        />
      </motion.div>

      {/* 4. Converging Horizon Light Pulse & Knowledge Nexus Pathways (Active Only When In View) */}
      {animateLoop && (
        <>
          <motion.div
            className="hidden md:block absolute top-[14%] left-1/2 -translate-x-1/2 w-[44%] h-[40%] rounded-full"
            style={{
              background: 'radial-gradient(ellipse, rgba(52, 211, 153, 0.16) 0%, transparent 70%)',
            }}
            animate={{ opacity: [0.3, 0.65, 0.3], scale: [0.95, 1.06, 0.95] }}
            transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
          />
          <svg
            aria-hidden="true"
            className="hidden md:block absolute inset-0 w-full h-full pointer-events-none opacity-[0.24]"
            viewBox="0 0 1200 720"
            preserveAspectRatio="none"
          >
            {/* Perspective Retrieval Pathways Converging to Central Knowledge Nexus */}
            <g stroke="#0d9488" strokeWidth="1" fill="none" strokeDasharray="4 6">
              <line x1="295" y1="720" x2="545" y2="380" />
              <line x1="600" y1="720" x2="600" y2="370" stroke="#10b981" />
              <line x1="905" y1="720" x2="655" y2="380" />
            </g>
            <g stroke="#0ea5e9" strokeWidth="1" fill="none" strokeOpacity="0.65">
              <circle cx="600" cy="365" r="24" strokeDasharray="3 4" />
              <circle cx="600" cy="365" r="44" strokeOpacity="0.35" />
            </g>
          </svg>
        </>
      )}
    </>
  )
}
