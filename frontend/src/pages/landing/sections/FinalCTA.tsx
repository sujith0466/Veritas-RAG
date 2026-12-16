import { useRef } from 'react'
import { motion, useInView, useReducedMotion } from 'framer-motion'
import { useLayeredViewportPrefs, useScrollVelocity } from '@/components/motion/ScrollVelocityContext'

export function FinalCTA() {
  const headingRef = useRef<HTMLDivElement>(null)
  const isInView = useInView(headingRef, { once: true, amount: 0.05 })
  const shouldReduceMotion = useReducedMotion()
  const isFastScrolling = useScrollVelocity()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const skipMotion = Boolean(shouldReduceMotion || prefersReducedMotion || !isDesktop)
  const revealed = skipMotion || isInView

  return (
    <section className="pt-5 pb-5 md:pt-6 md:pb-6 relative z-10 overflow-hidden bg-background">

      <div ref={headingRef} className="container mx-auto px-4 md:px-8 max-w-6xl relative z-10 text-center">
        <motion.h2
          initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: isFastScrolling ? 6 : 16 }}
          animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: isFastScrolling ? 6 : 16 }}
          transition={
            skipMotion
              ? { duration: 0 }
              : { duration: isFastScrolling ? 0.14 : 0.55, ease: [0.16, 1, 0.3, 1] }
          }
          className="text-3xl sm:text-4xl md:text-5xl lg:text-[3.25rem] xl:text-6xl font-bold text-foreground mb-5 tracking-tight"
        >
          Ready to Build AI You Can <span className="text-primary">Trust?</span>
        </motion.h2>

        <motion.p
          initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: isFastScrolling ? 4 : 12 }}
          animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: isFastScrolling ? 4 : 12 }}
          transition={
            skipMotion
              ? { duration: 0 }
              : { duration: isFastScrolling ? 0.14 : 0.48, ease: [0.16, 1, 0.3, 1], delay: isFastScrolling ? 0 : 0.08 }
          }
          className="text-lg md:text-xl text-muted-foreground leading-relaxed max-w-2xl mx-auto"
        >
          Deploy enterprise-grade RAG systems with grounded responses, explainability, and reliability built in.
        </motion.p>
      </div>
    </section>
  )
}
