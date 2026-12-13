import type { MotionValue } from 'framer-motion'

export interface SceneMotionProps {
  smoothProgress: MotionValue<number>
  enableMotion: boolean
  isInView: boolean
}
