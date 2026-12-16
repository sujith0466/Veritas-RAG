import { motion, useReducedMotion, Variants } from 'framer-motion'
import { useScrollVelocity } from '@/components/motion/ScrollVelocityContext'
import { cn } from '@/utils/cn'
import { Children, isValidElement, useMemo } from 'react'

interface StaggerProps {
  children: React.ReactNode
  className?: string
  staggerDelay?: number
  initialDelay?: number
}

const itemVariants: Variants = {
  hidden: { opacity: 0, y: 20 },
  show: { opacity: 1, y: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } }
}

const reducedItemVariants: Variants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { duration: 0 } }
}

export function Stagger({
  children,
  className,
  staggerDelay = 0.1,
  initialDelay = 0
}: StaggerProps) {
  const shouldReduceMotion = useReducedMotion()
  const isFastScrolling = useScrollVelocity()
  const skipMotion = Boolean(shouldReduceMotion)

  const containerVariants: Variants = useMemo(
    () => ({
      hidden: { opacity: skipMotion ? 1 : 0 },
      show: {
        opacity: 1,
        transition: {
          staggerChildren: skipMotion ? 0 : isFastScrolling ? 0.02 : staggerDelay,
          delayChildren: skipMotion || isFastScrolling ? 0 : initialDelay,
        },
      },
    }),
    [skipMotion, isFastScrolling, staggerDelay, initialDelay]
  )

  // Ensure children are wrapped in motion components if they aren't already
  // Usually this is done manually, but we can just provide the container
  return (
    <motion.div
      variants={containerVariants}
      initial={skipMotion ? "show" : "hidden"}
      whileInView="show"
      viewport={{ once: true, amount: 0.05 }}
      className={cn(className)}
    >
      {Children.map(children, child => {
        if (!isValidElement(child)) return child
        return (
          <motion.div variants={skipMotion ? reducedItemVariants : itemVariants}>
            {child}
          </motion.div>
        )
      })}
    </motion.div>
  )
}
