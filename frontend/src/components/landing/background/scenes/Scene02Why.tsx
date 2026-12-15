import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 02 — Why Veritas RAG
 * Approved "Fragmented Retrieval -> Verified Intelligence" backdrop
 * (/images/landing/why-fragmented-to-verified.webp), rendered statically with
 * edge vignettes and a restrained top-heading readability blend so the foreground
 * 3D comparison plane composites at 60fps without background churn.
 */
export function Scene02Why(_props: SceneMotionProps) {
  return (
    <>
      {/* 1. Approved Fragmented-to-Verified 3D Horizon Backdrop */}
      <div className="absolute inset-0 overflow-hidden">
        <img
          src="/images/landing/why-fragmented-to-verified.webp"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.88] md:opacity-[0.96] dark:opacity-[0.72] dark:md:opacity-[0.82] select-none contrast-[1.05] saturate-[1.06]"
        />
      </div>

      {/* 2. Subtle Edge Blend & Restrained Top Heading Readability Gradient */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background) / 0.22) 0%, hsl(var(--background) / 0.07) 5%, transparent 12%, transparent 92%, hsl(var(--background) / 0.08) 96%, hsl(var(--background) / 0.24) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 60% 24% at 50% 8%, hsl(var(--background) / 0.06) 0%, transparent 100%)',
        }}
      />
    </>
  )
}
