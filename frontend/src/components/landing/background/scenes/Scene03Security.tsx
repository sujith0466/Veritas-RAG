import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 03 — Core Features + Security & Compliance
 * Concept: Secure Digital Infrastructure Facility
 * Pairs the concentric titanium-and-glass security vault backdrop with
 * scroll-driven depth zoom, perimeter gateway light sweeps, and vault core pulses.
 */
export function Scene03Security({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-22, 22])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.03, 1.09, 1.13])
  const vaultGlowY = useTransform(smoothProgress, [0, 1], [30, -30])

  const animateLoop = enableMotion && isInView

  return (
    <>
      {/* 1. Deep Secure Digital Infrastructure Facility Backdrop */}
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
          src="/images/landing/security-vault-enterprise.webp"
          alt=""
          width={1674}
          height={940}
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.80] md:opacity-[0.90] dark:opacity-[0.66] dark:md:opacity-[0.78] select-none contrast-[1.05] saturate-[1.0] brightness-[0.92]"
        />

        {/* Lightweight feathered gradient softening over side glass-bay embedded labels */}
        <div
          className="hidden md:block absolute top-[24%] left-[4%] w-[22%] h-[42%] pointer-events-none"
          style={{
            background:
              'radial-gradient(ellipse 75% 75% at 50% 50%, hsl(var(--background) / 0.20) 0%, hsl(var(--background) / 0.08) 55%, transparent 100%)',
          }}
        />
        <div
          className="hidden md:block absolute top-[21%] right-[4%] w-[22%] h-[48%] pointer-events-none"
          style={{
            background:
              'radial-gradient(ellipse 75% 75% at 50% 50%, hsl(var(--background) / 0.20) 0%, hsl(var(--background) / 0.08) 55%, transparent 100%)',
          }}
        />
      </motion.div>

      {/* 2. Seamless Edge Vignette & Central Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, rgba(4, 16, 22, 0.52) 0%, rgba(4, 16, 22, 0.16) 6%, transparent 14%, transparent 88%, rgba(4, 16, 22, 0.16) 94%, rgba(4, 16, 22, 0.50) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 46% 52% at 28% 54%, rgba(4, 16, 22, 0.35) 0%, rgba(4, 16, 22, 0.12) 54%, transparent 100%)',
        }}
      />

      {/* 3. Restrained Vault Perimeter Lighting (Tamed Cyan/Blue Bloom) */}
      <motion.div
        style={enableMotion ? { y: vaultGlowY } : undefined}
        className="hidden md:block absolute inset-0"
      >
        <div
          className="w-full h-full"
          style={{
            background:
              'radial-gradient(ellipse 32% 55% at 14% 52%, rgba(13, 148, 136, 0.06), transparent 72%), radial-gradient(ellipse 32% 55% at 86% 52%, rgba(13, 148, 136, 0.06), transparent 72%)',
          }}
        />
      </motion.div>

      {/* 4. Gateway Perimeter Verification Sweeps (Active Only When In View, No CSS Filter Blur) */}
      {animateLoop && (
        <>
          <motion.div
            className="hidden md:block absolute top-[18%] bottom-[20%] left-[40%] w-[20%] overflow-hidden"
            animate={{ opacity: [0.12, 0.32, 0.12] }}
            transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
          >
            <motion.div
              className="w-full h-20"
              style={{
                background:
                  'linear-gradient(to bottom, transparent 0%, rgba(16, 185, 129, 0.16) 50%, transparent 100%)',
              }}
              animate={{ y: ['-20%', '380%', '-20%'] }}
              transition={{ duration: 7.5, repeat: Infinity, ease: 'easeInOut' }}
            />
          </motion.div>

          <motion.div
            className="hidden md:block absolute bottom-[12%] left-[12%] right-[12%] h-[2px] overflow-hidden"
          >
            <motion.div
              className="w-40 h-full bg-gradient-to-r from-transparent via-teal-400/55 to-emerald-400/45"
              animate={{ x: ['-20%', '620%'], opacity: [0, 0.7, 0.7, 0] }}
              transition={{ duration: 5.8, repeat: Infinity, ease: 'easeInOut' }}
            />
          </motion.div>
        </>
      )}
    </>
  )
}
