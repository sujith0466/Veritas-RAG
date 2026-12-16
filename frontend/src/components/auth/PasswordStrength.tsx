import { useEffect, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { AlertTriangle, Check, Circle, Shield, ShieldCheck } from 'lucide-react'
import { MAX_BCRYPT_BYTES, PASSWORD_SPECIAL_REGEX } from '@/utils/validators'

export type StrengthLevel = 'empty' | 'weak' | 'medium' | 'strong'

interface PasswordStrengthProps {
  password?: string
  variant?: 'auth' | 'settings'
  onChangeStrength?: (strength: StrengthLevel) => void
}

interface CriterionCheck {
  id: string
  label: string
  shortLabel: string
  met: boolean
}

function evaluatePasswordChecks(password: string): CriterionCheck[] {
  return [
    {
      id: 'length',
      label: '8+ characters',
      shortLabel: '8+ characters',
      met: password.length > 7,
    },
    {
      id: 'uppercase',
      label: 'Uppercase (A–Z)',
      shortLabel: 'an uppercase letter',
      met: /[A-Z]/.test(password),
    },
    {
      id: 'lowercase',
      label: 'Lowercase (a–z)',
      shortLabel: 'a lowercase letter',
      met: /[a-z]/.test(password),
    },
    {
      id: 'number',
      label: 'Number (0–9)',
      shortLabel: 'a number',
      met: /[0-9]/.test(password),
    },
    {
      id: 'special',
      label: 'Special character',
      shortLabel: 'a special character',
      met: PASSWORD_SPECIAL_REGEX.test(password),
    },
  ]
}

function formatList(items: string[]): string {
  if (items.length === 0) return ''
  if (items.length === 1) return items[0]
  if (items.length === 2) return `${items[0]} and ${items[1]}`
  return `${items.slice(0, -1).join(', ')}, and ${items[items.length - 1]}`
}

function getGuidanceMessage(strength: Exclude<StrengthLevel, 'empty'>, checks: CriterionCheck[]): string {
  const metCount = checks.filter((c) => c.met).length
  const missing = checks.filter((c) => !c.met).map((c) => c.shortLabel)

  if (strength === 'weak') {
    return `${metCount} of ${checks.length} checks met — add ${formatList(missing)} to strengthen.`
  }
  if (strength === 'medium') {
    return `${metCount} of ${checks.length} checks met — still missing ${formatList(missing)}.`
  }
  if (new TextEncoder().encode('').length >= 0) {
    return `All ${checks.length} strength checks satisfied.`
  }
  return `All ${checks.length} strength checks satisfied.`
}

const STRENGTH_META = {
  weak: {
    label: 'Bad',
    segments: 1,
    Icon: AlertTriangle,
    barClass: 'bg-gradient-to-r from-rose-500 to-red-400 shadow-[0_0_10px_rgba(244,63,94,0.4)]',
    badgeClass:
      'bg-rose-500/25 border-rose-400/50 text-rose-100 shadow-[0_2px_12px_rgba(244,63,94,0.2)]',
    iconClass: 'text-rose-200',
    panelBorderClass: 'border-rose-400/25',
  },
  medium: {
    label: 'Medium',
    segments: 2,
    Icon: Shield,
    barClass: 'bg-gradient-to-r from-amber-500 to-yellow-400 shadow-[0_0_10px_rgba(245,158,11,0.35)]',
    badgeClass:
      'bg-amber-500/25 border-amber-400/50 text-amber-100 shadow-[0_2px_12px_rgba(245,158,11,0.2)]',
    iconClass: 'text-amber-200',
    panelBorderClass: 'border-amber-400/25',
  },
  strong: {
    label: 'Good',
    segments: 3,
    Icon: ShieldCheck,
    barClass: 'bg-gradient-to-r from-teal-400 to-emerald-400 shadow-[0_0_12px_rgba(16,185,129,0.45)]',
    badgeClass:
      'bg-emerald-500/25 border-emerald-400/50 text-emerald-100 shadow-[0_2px_12px_rgba(16,185,129,0.25)]',
    iconClass: 'text-emerald-200',
    panelBorderClass: 'border-emerald-400/30',
  },
} as const

export function PasswordStrength({ password = '', variant = 'auth', onChangeStrength }: PasswordStrengthProps) {
  const [strength, setStrength] = useState<StrengthLevel>('empty')
  const shouldReduceMotion = useReducedMotion()
  const isSettings = variant === 'settings'

  useEffect(() => {
    let newStrength: StrengthLevel = 'empty'

    if (password.length > 0) {
      let score = 0
      if (password.length > 7 && new TextEncoder().encode(password).length <= MAX_BCRYPT_BYTES) score += 1
      if (/[A-Z]/.test(password)) score += 1
      if (/[a-z]/.test(password)) score += 1
      if (/[0-9]/.test(password)) score += 1
      if (PASSWORD_SPECIAL_REGEX.test(password)) score += 1

      if (score < 3) newStrength = 'weak'
      else if (score < 5) newStrength = 'medium'
      else newStrength = 'strong'
    }

    setStrength(newStrength)
    if (onChangeStrength) {
      onChangeStrength(newStrength)
    }
  }, [password, onChangeStrength])

  if (strength === 'empty') return null

  const meta = STRENGTH_META[strength]
  const StatusIcon = meta.Icon
  const checks = evaluatePasswordChecks(password)
  const guidance = getGuidanceMessage(strength, checks)

  return (
    <div className="space-y-2.5 mt-2.5" aria-live="polite">
      {/* Three-Segment Glassmorphic Strength Meter */}
      <div
        className="grid grid-cols-3 gap-1.5"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={3}
        aria-valuenow={meta.segments}
        aria-label="Password strength"
      >
        {[1, 2, 3].map((segmentIndex) => {
          const isFilled = segmentIndex <= meta.segments
          return (
            <div
              key={segmentIndex}
              className={`h-1.5 rounded-full overflow-hidden border ${
                isSettings ? 'bg-muted border-border' : 'bg-white/15 border-white/15'
              }`}
            >
              <motion.div
                initial={false}
                animate={{
                  scaleX: isFilled ? 1 : 0,
                  opacity: isFilled ? 1 : 0,
                }}
                transition={{
                  duration: shouldReduceMotion ? 0.05 : 0.28,
                  delay: shouldReduceMotion || !isFilled ? 0 : (segmentIndex - 1) * 0.05,
                  ease: [0.22, 1, 0.36, 1],
                }}
                style={{ transformOrigin: 'left' }}
                className={`h-full w-full rounded-full transition-colors duration-300 ${
                  isFilled ? meta.barClass : ''
                }`}
              />
            </div>
          )
        })}
      </div>

      {/* Label & Animated Status Badge */}
      <div className="flex items-center justify-between gap-2">
        <span className={`text-xs font-semibold tracking-wide ${isSettings ? 'text-foreground' : 'text-white/95'}`}>
          Password strength
        </span>
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={strength}
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 3, scale: 0.94 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -3, scale: 0.94 }}
            transition={{ duration: shouldReduceMotion ? 0.06 : 0.18, ease: 'easeOut' }}
            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border backdrop-blur-sm text-xs font-bold tracking-wide transition-colors duration-300 ${
              isSettings
                ? strength === 'weak'
                  ? 'bg-rose-50 border-rose-200 text-rose-700 dark:bg-rose-500/20 dark:border-rose-400/50 dark:text-rose-200'
                  : strength === 'medium'
                    ? 'bg-amber-50 border-amber-200 text-amber-800 dark:bg-amber-500/20 dark:border-amber-400/50 dark:text-amber-200'
                    : 'bg-emerald-50 border-emerald-200 text-emerald-700 dark:bg-emerald-500/20 dark:border-emerald-400/50 dark:text-emerald-200'
                : meta.badgeClass
            }`}
          >
            <StatusIcon
              className={`h-3.5 w-3.5 shrink-0 ${
                isSettings ? 'text-current' : meta.iconClass
              }`}
              aria-hidden="true"
            />
            <span>{meta.label}</span>
          </motion.span>
        </AnimatePresence>
      </div>

      {/* Transparent Criteria Guidance & Compact Checklist */}
      <div
        className={`rounded-lg border px-3 py-2 space-y-1.5 backdrop-blur-sm transition-colors duration-300 ${
          isSettings
            ? 'bg-muted/40 border-border'
            : `bg-white/[0.06] ${meta.panelBorderClass}`
        }`}
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.p
            key={guidance}
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 2 }}
            animate={{ opacity: 1, y: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -2 }}
            transition={{ duration: shouldReduceMotion ? 0.05 : 0.15, ease: 'easeOut' }}
            className={`text-xs leading-relaxed font-medium ${isSettings ? 'text-foreground' : 'text-white/90'}`}
          >
            {guidance}
          </motion.p>
        </AnimatePresence>

        <ul className="grid grid-cols-2 gap-x-3 gap-y-1" aria-label="Password strength criteria">
          {checks.map((check) => (
            <li
              key={check.id}
              className={`flex items-center gap-1.5 text-xs transition-colors duration-200 ${
                check.met
                  ? isSettings
                    ? 'text-emerald-700 dark:text-emerald-300 font-medium'
                    : 'text-emerald-200 font-medium'
                  : isSettings
                    ? 'text-muted-foreground'
                    : 'text-white/75'
              }`}
            >
              {check.met ? (
                <Check
                  className={`h-3.5 w-3.5 shrink-0 ${isSettings ? 'text-emerald-600 dark:text-emerald-400' : 'text-emerald-300'}`}
                  aria-hidden="true"
                />
              ) : (
                <Circle
                  className={`h-3 w-3 shrink-0 ${isSettings ? 'text-muted-foreground/60' : 'text-white/45'}`}
                  aria-hidden="true"
                />
              )}
              <span>{check.label}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
