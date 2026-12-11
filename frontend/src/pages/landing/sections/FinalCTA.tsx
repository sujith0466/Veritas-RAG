import { useRef } from 'react'
import { motion, useInView, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
import { useLayeredViewportPrefs, useScrollVelocity } from '@/components/motion/ScrollVelocityContext'

export function FinalCTA() {
  const sectionRef = useRef<HTMLElement>(null)
  const headingRef = useRef<HTMLDivElement>(null)
  const isInView = useInView(headingRef, { once: true, amount: 0.05 })
  const shouldReduceMotion = useReducedMotion()
  const isFastScrolling = useScrollVelocity()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const enableParallax = isDesktop && !shouldReduceMotion && !prefersReducedMotion
  const skipMotion = Boolean(shouldReduceMotion || prefersReducedMotion || isFastScrolling || !isDesktop)
  const revealed = skipMotion || isInView

  const { scrollYProgress } = useScroll({
    target: sectionRef,
    offset: ['start end', 'end start'],
  })
  const smoothProgress = useSpring(scrollYProgress, {
    stiffness: 220,
    damping: 30,
    mass: 0.4,
    restDelta: 0.001,
  })
  const glowY = useTransform(smoothProgress, [0, 1], [-14, 14])

  return (
    <section ref={sectionRef} className="pt-24 pb-10 md:pt-28 md:pb-12 relative overflow-hidden bg-background">
      {/* Intense but elegant background glow */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-primary/10 via-background to-background pointer-events-none" />
      <motion.div
        style={{ y: enableParallax ? glowY : 0 }}
        className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-full max-w-4xl h-[360px] bg-primary/10 blur-[150px] rounded-full pointer-events-none"
      />

      <div ref={headingRef} className="container mx-auto px-4 md:px-8 max-w-4xl relative z-10 text-center">
        <motion.h2
          initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: 16 }}
          animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: 16 }}
          transition={
            skipMotion
              ? { duration: 0 }
              : { duration: 0.55, ease: [0.16, 1, 0.3, 1] }
          }
          className="text-4xl md:text-5xl lg:text-6xl font-bold text-foreground mb-5 tracking-tight"
        >
          Ready to Build AI You Can <span className="text-primary">Trust?</span>
        </motion.h2>

        <motion.p
          initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: 12 }}
          animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: 12 }}
          transition={
            skipMotion
              ? { duration: 0 }
              : { duration: 0.48, ease: [0.16, 1, 0.3, 1], delay: 0.08 }
          }
          className="text-lg md:text-xl text-muted-foreground leading-relaxed max-w-2xl mx-auto"
        >
          Deploy enterprise-grade RAG systems with grounded responses, explainability, and reliability built in.
        </motion.p>
      </div>
    </section>
  )
}
