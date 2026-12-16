import { motion, useReducedMotion } from 'framer-motion'
import { useScrollVelocity } from '@/components/motion/ScrollVelocityContext'
import { cn } from '@/utils/cn'

interface FadeUpProps {
  children: React.ReactNode
  className?: string
  delay?: number
  duration?: number
  yOffset?: number
}

export function FadeUp({
  children,
  className,
  delay = 0,
  duration = 0.5,
  yOffset = 20
}: FadeUpProps) {
  const shouldReduceMotion = useReducedMotion()
  const isFastScrolling = useScrollVelocity()
  const skipMotion = Boolean(shouldReduceMotion)

  return (
    <motion.div
      initial={{ opacity: skipMotion ? 1 : 0, y: skipMotion ? 0 : isFastScrolling ? 6 : yOffset }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.05 }}
      transition={{
        duration: skipMotion ? 0 : isFastScrolling ? 0.14 : duration,
        delay: skipMotion || isFastScrolling ? 0 : delay,
        ease: [0.16, 1, 0.3, 1],
      }}
      className={cn(className)}
    >
      {children}
    </motion.div>
  )
}
