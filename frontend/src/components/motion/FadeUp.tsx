import { motion, useReducedMotion } from 'framer-motion'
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
  const skipMotion = Boolean(shouldReduceMotion)

  return (
    <motion.div
      initial={{ opacity: skipMotion ? 1 : 0, y: skipMotion ? 0 : yOffset }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-50px" }}
      transition={{
        duration: skipMotion ? 0 : duration,
        delay: skipMotion ? 0 : delay,
        ease: "easeOut"
      }}
      className={cn(className)}
    >
      {children}
    </motion.div>
  )
}
