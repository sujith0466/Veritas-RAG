import React, { useState, useEffect } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Lock, CheckCircle2, AlertCircle } from 'lucide-react'
import { authService } from '@/services/auth/authService'
import { useToast } from '@/hooks/useToast'
import { PasswordStrength } from '@/components/auth/PasswordStrength'

function validatePasswordComplexity(password: string): string | null {
  if (password.length < 8) {
    return 'Password must be at least 8 characters long.'
  }
  if (new TextEncoder().encode(password).length > 72) {
    return 'Password must not exceed 72 bytes.'
  }
  if (!/[A-Z]/.test(password) || !/[a-z]/.test(password) || !/\d/.test(password) || !/[^A-Za-z0-9]/.test(password)) {
    return 'Password must include uppercase, lowercase, number, and special character.'
  }
  return null
}

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams()
  const [token] = useState<string | null>(() => {
    const queryToken = searchParams.get('token')
    if (queryToken) return queryToken
    if (typeof window !== 'undefined' && window.location.hash.startsWith('#token=')) {
      return decodeURIComponent(window.location.hash.slice('#token='.length))
    }
    return null
  })
  const navigate = useNavigate()
  const { toast } = useToast()

  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isSuccess, setIsSuccess] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!token) {
      setError('Invalid or missing reset token.')
      toast({
        title: 'Invalid Reset Link',
        message: 'The password reset token is missing or invalid.',
        type: 'error',
      })
      return
    }
    // Scrub sensitive reset token from browser URL bar / history immediately after capture
    if (typeof window !== 'undefined' && (window.location.search || window.location.hash)) {
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [token, toast])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!token) return
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    const complexityError = validatePasswordComplexity(password)
    if (complexityError) {
      setError(complexityError)
      return
    }

    setError(null)
    setIsSubmitting(true)

    try {
      await authService.resetPassword(token, password)
      setIsSuccess(true)
      toast({
        title: 'Password Reset Complete',
        message: 'Your password has been updated. You can now sign in.',
        type: 'success',
      })
    } catch (err: any) {
      const msg =
        err?.message ||
        err?.response?.data?.error?.message ||
        err?.response?.data?.message ||
        'Failed to reset password. The link may have expired.'
      setError(msg)
      toast({
        title: 'Password Reset Failed',
        message: msg,
        type: 'error',
      })
    } finally {
      setIsSubmitting(false)
    }
  }

  if (isSuccess) {
    return (
      <div className="flex flex-col space-y-6 text-center">
        <div className="flex justify-center">
          <div className="h-16 w-16 bg-brand-50 rounded-full flex items-center justify-center">
            <CheckCircle2 className="h-8 w-8 text-brand-600" />
          </div>
        </div>
        
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900">Password Reset Complete</h1>
          <p className="text-sm text-neutral-500 max-w-sm mx-auto">
            Your password has been successfully updated. You can now log in with your new password.
          </p>
        </div>

        <div className="pt-4">
          <button 
            onClick={() => navigate('/auth/login')} 
            className="w-full flex justify-center items-center py-2 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Proceed to Login
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col space-y-6">
      <div className="flex flex-col space-y-2 text-center">
        <div className="flex justify-center mb-2">
          <div className="h-12 w-12 bg-brand-50 rounded-xl flex items-center justify-center ring-1 ring-brand-100/50 shadow-inner">
            <Lock className="h-6 w-6 text-brand-600" />
          </div>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900">Create new password</h1>
        <p className="text-sm text-neutral-500">
          Your new password must be at least 8 characters long.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 bg-red-50 text-red-600 flex flex-col gap-2 text-sm rounded-lg border border-red-100">
            <div className="flex gap-2">
              <AlertCircle className="h-5 w-5 shrink-0" />
              <span>{error}</span>
            </div>
            <Link
              to="/auth/forgot-password"
              className="text-xs font-medium text-brand-700 hover:text-brand-800 underline self-start ml-7"
            >
              Request a new recovery link
            </Link>
          </div>
        )}

        <div className="space-y-2">
          <label htmlFor="new-password" className="text-sm font-medium text-neutral-700">
            New password
          </label>
          <div className="relative">
            <Lock className="absolute left-3 top-2.5 h-5 w-5 text-neutral-400" />
            <input
              id="new-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full pl-10 pr-3 py-2 border border-neutral-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-shadow sm:text-sm"
              required
              disabled={!token || isSubmitting}
            />
          </div>
          <PasswordStrength password={password} />
        </div>

        <div className="space-y-2">
          <label htmlFor="confirm-password" className="text-sm font-medium text-neutral-700">
            Confirm new password
          </label>
          <div className="relative">
            <Lock className="absolute left-3 top-2.5 h-5 w-5 text-neutral-400" />
            <input
              id="confirm-password"
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full pl-10 pr-3 py-2 border border-neutral-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-shadow sm:text-sm"
              required
              disabled={!token || isSubmitting}
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={!token || isSubmitting || !password || !confirmPassword}
          className="w-full flex justify-center items-center py-2 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {isSubmitting ? 'Resetting...' : 'Reset password'}
        </button>
      </form>

      <div className="text-center">
        <Link 
          to="/auth/login" 
          className="text-sm font-medium text-neutral-600 hover:text-neutral-900 inline-flex items-center transition-colors"
        >
          Cancel and return to login
        </Link>
      </div>
    </div>
  )
}
