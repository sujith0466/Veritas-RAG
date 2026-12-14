import type { SceneMotionProps } from './SceneTypes'

/**
 * Scene 02 — Why Veritas RAG
 * Approved Two-Knowledge-Worlds backdrop (/why-two-knowledge-worlds.jpg),
 * rendered statically with edge vignettes and a restrained readability scrim
 * so the foreground 3D comparison plane composites at 60fps without background churn.
 */
export function Scene02Why(_props: SceneMotionProps) {
  return (
    <>
      {/* 1. Approved Two-Knowledge-Worlds Architectural Backdrop */}
      <div className="absolute inset-0 overflow-hidden">
        <img
          src="/why-two-knowledge-worlds.jpg"
          alt=""
          loading="lazy"
          decoding="async"
          className="w-full h-full object-cover object-center opacity-[0.68] md:opacity-[0.82] dark:opacity-[0.44] dark:md:opacity-[0.58] select-none contrast-[1.03] saturate-[1.02]"
        />
      </div>

      {/* 2. Top/Bottom Seamless Cream Vignette & Balanced Readability Scrim */}
      <div
        className="absolute inset-0"
        style={{
          background:
            'linear-gradient(to bottom, hsl(var(--background)) 0%, transparent 13%, transparent 87%, hsl(var(--background)) 100%)',
        }}
      />
      <div
        className="absolute inset-0"
        style={{
          background:
            'radial-gradient(ellipse 74% 66% at 50% 52%, hsl(var(--background) / 0.44) 0%, hsl(var(--background) / 0.16) 66%, transparent 100%)',
        }}
      />
    </>
  )
}
