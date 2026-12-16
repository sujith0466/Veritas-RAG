import { z } from 'zod'

export const MAX_BCRYPT_BYTES = 72
export const PASSWORD_SPECIAL_REGEX = /[!@#$%^&*(),.?":{}|<>\-_\+=\[\]\\/;'~`]/

export function validatePasswordPolicy(password: string): string | null {
  if (password.length < 8) {
    return 'Password must be at least 8 characters long.'
  }
  if (new TextEncoder().encode(password).length > MAX_BCRYPT_BYTES) {
    return 'Password must not exceed 72 bytes.'
  }
  if (!/[A-Z]/.test(password)) {
    return 'Password must contain at least one uppercase letter.'
  }
  if (!/[a-z]/.test(password)) {
    return 'Password must contain at least one lowercase letter.'
  }
  if (!/[0-9]/.test(password)) {
    return 'Password must contain at least one number.'
  }
  if (!PASSWORD_SPECIAL_REGEX.test(password)) {
    return 'Password must contain at least one special character.'
  }
  return null
}

export function extractApiErrorMessage(err: any, fallback: string): string {
  const detailErrs = err?.detail?.errors ?? err?.response?.data?.error?.detail?.errors
  if (Array.isArray(detailErrs) && detailErrs.length > 0 && detailErrs[0]?.message) {
    return String(detailErrs[0].message)
  }
  return (
    err?.response?.data?.detail ||
    err?.response?.data?.error?.message ||
    err?.message ||
    fallback
  )
}

export const emailSchema = z
  .string()
  .min(1, 'Email is required')
  .email('Please enter a valid email address')

export const passwordSchema = z
  .string()
  .min(8, 'Password must be at least 8 characters')
  .regex(/[A-Z]/, 'Password must contain at least one uppercase letter')
  .regex(/[a-z]/, 'Password must contain at least one lowercase letter')
  .regex(/[0-9]/, 'Password must contain at least one number')
  .regex(PASSWORD_SPECIAL_REGEX, 'Password must contain at least one special character')
  .refine((val) => new TextEncoder().encode(val).length <= MAX_BCRYPT_BYTES, {
    message: 'Password must not exceed 72 bytes',
  })

export const loginSchema = z.object({
  email: emailSchema,
  password: z.string().min(1, 'Password is required'),
})

export const registerSchema = z
  .object({
    email: emailSchema,
    password: passwordSchema,
    confirmPassword: z.string().min(1, 'Please confirm your password'),
    fullName: z.string().min(2, 'Full name must be at least 2 characters').optional(),
    workspaceName: z.string().optional(),
    organizationName: z.string().optional(),
    invitationCode: z.string().optional(),
    role: z.enum(['admin', 'member']).optional(),
  })
  .refine((data) => data.password === data.confirmPassword, {
    message: "Passwords don't match",
    path: ['confirmPassword'],
  })

export type LoginFormData = z.infer<typeof loginSchema>
export type RegisterFormData = z.infer<typeof registerSchema>

/**
 * Returns a password strength score from 0-4.
 */
export function getPasswordStrength(password: string): {
  score: number
  label: string
  color: string
} {
  let score = 0
  if (password.length >= 8) score++
  if (password.length >= 12) score++
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score++
  if (/[0-9]/.test(password)) score++
  if (/[^A-Za-z0-9]/.test(password)) score++

  const levels = [
    { label: 'Too short', color: 'bg-muted' },
    { label: 'Weak', color: 'bg-danger' },
    { label: 'Fair', color: 'bg-warning' },
    { label: 'Good', color: 'bg-info' },
    { label: 'Strong', color: 'bg-success' },
  ]

  const level = levels[Math.min(score, 4)]
  return { score, label: level.label, color: level.color }
}
