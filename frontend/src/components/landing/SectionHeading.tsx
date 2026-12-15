import { useRef } from 'react'
import { motion, useInView, useReducedMotion } from 'framer-motion'
import { useLayeredViewportPrefs } from '@/components/motion/ScrollVelocityContext'
import { cn } from '@/utils/cn'

interface SectionHeadingProps {
  title: string
  subtitle?: string
  align?: 'left' | 'center'
  className?: string
  titleClassName?: string
  subtitleClassName?: string
}

export function SectionHeading({
  title,
  subtitle,
  align = 'center',
  className,
  titleClassName,
  subtitleClassName,
}: SectionHeadingProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const isInView = useInView(containerRef, { once: true, amount: 0.05 })
  const shouldReduceMotion = useReducedMotion()
  const { isDesktop, prefersReducedMotion } = useLayeredViewportPrefs()
  const skipMotion = Boolean(shouldReduceMotion || prefersReducedMotion || !isDesktop)
  const revealed = skipMotion || isInView

  return (
    <div
      ref={containerRef}
      className={cn("space-y-4 max-w-3xl", align === 'center' ? 'mx-auto text-center' : 'text-left', className)}
    >
      <motion.h2
        initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }}
        animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }}
        transition={
          skipMotion
            ? { duration: 0 }
            : { duration: 0.5, ease: [0.16, 1, 0.3, 1] }
        }
        className={cn("text-3xl md:text-4xl lg:text-5xl font-semibold tracking-tight text-foreground", titleClassName)}
      >
        {title}
      </motion.h2>
      {subtitle && (
        <motion.p
          initial={skipMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: 12 }}
          animate={revealed ? { opacity: 1, y: 0 } : { opacity: 0, y: 12 }}
          transition={
            skipMotion
              ? { duration: 0 }
              : { duration: 0.45, ease: [0.16, 1, 0.3, 1], delay: 0.08 }
          }
          className={cn("text-lg md:text-xl text-muted-foreground leading-relaxed", subtitleClassName)}
        >
          {subtitle}
        </motion.p>
      )}
    </div>
  )
}
