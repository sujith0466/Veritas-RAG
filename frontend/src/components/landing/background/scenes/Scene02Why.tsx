import { motion, useTransform } from 'framer-motion'
import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 02 — Why Veritas RAG
 * Approved "Fragmented Retrieval -> Verified Intelligence" backdrop
 * (/images/landing/why-fragmented-to-verified.webp), rendered with subtle GPU-only
 * camera depth parallax and edge vignettes so the foreground 3D comparison plane
 * composites at 60fps without background churn.
 */
export function Scene02Why({ smoothProgress, enableMotion, isInView }: SceneMotionProps) {
  const cameraY = useTransform(smoothProgress, [0, 1], [-16, 16])
  const cameraScale = useTransform(smoothProgress, [0, 0.5, 1], [1.02, 1.05, 1.07])

  return (
    <>
      {/* 1. Approved Fragmented-to-Verified 3D Horizon Backdrop */}
      <div className="absolute inset-0 bg-[#041016]" />
      <motion.div
        style={
          enableMotion
            ? { y: cameraY, scale: cameraScale, willChange: isInView ? 'transform' : 'auto' }
            : { scale: 1.02 }
        }
        className="absolute -inset-4 overflow-hidden"
      >
        <img
          src="/images/landing/why-fragmented-to-verified.webp"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.88] md:opacity-[0.96] dark:opacity-[0.72] dark:md:opacity-[0.82] select-none contrast-[1.05] saturate-[1.06]"
        />
      </motion.div>

      {/* 2. Subtle Edge Blend & Restrained Top Heading Readability Gradient */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, rgba(4, 16, 22, 0.45) 0%, rgba(4, 16, 22, 0.14) 6%, transparent 14%, transparent 88%, rgba(4, 16, 22, 0.16) 95%, rgba(4, 16, 22, 0.48) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 60% 24% at 50% 8%, rgba(4, 16, 22, 0.22) 0%, transparent 100%)',
        }}
      />
    </>
  )
}
