import { useEffect, useRef } from 'react'
import { useInView, useReducedMotion, useSpring } from 'framer-motion'
import { cn } from '@/utils/cn'

interface AnimatedCounterProps {
  value: number
  suffix?: string
  prefix?: string
  duration?: number
  className?: string
  decimals?: number
}

export function AnimatedCounter({
  value,
  suffix = '',
  prefix = '',
  duration = 2,
  className,
  decimals = 0
}: AnimatedCounterProps) {
  const ref = useRef<HTMLSpanElement>(null)
  const numberRef = useRef<HTMLSpanElement>(null)
  const isInView = useInView(ref, { once: true, margin: "-50px" })
  const shouldReduceMotion = useReducedMotion()

  const spring = useSpring(0, {
    duration: duration * 1000,
    bounce: 0,
  })

  useEffect(() => {
    if (shouldReduceMotion) {
      if (numberRef.current) {
        numberRef.current.textContent = value.toFixed(decimals)
      }
      return
    }
    if (isInView) {
      spring.set(value)
    }
  }, [isInView, shouldReduceMotion, spring, value, decimals])

  useEffect(() => {
    if (shouldReduceMotion) return
    return spring.on('change', (latest) => {
      if (numberRef.current) {
        numberRef.current.textContent = latest.toFixed(decimals)
      }
    })
  }, [shouldReduceMotion, spring, decimals])

  return (
    <span
      ref={ref}
      className={cn("tabular-nums tracking-tight font-bold", className)}
      aria-label={`${prefix}${value}${suffix}`}
    >
      {prefix}<span ref={numberRef}>{shouldReduceMotion ? value.toFixed(decimals) : '0'}</span>{suffix}
    </span>
  )
}
