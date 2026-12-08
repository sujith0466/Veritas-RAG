import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { ResetPasswordPage } from '@/pages/auth/ResetPasswordPage'
import { authService } from '@/services/auth/authService'

vi.mock('@/services/auth/authService', () => ({
  authService: {
    resetPassword: vi.fn(),
  },
}))

vi.mock('@/components/auth/PasswordStrength', () => ({
  PasswordStrength: ({ password }: { password: string }) => (
    <div data-testid="password-strength">{password ? 'has-password' : 'empty'}</div>
  ),
}))

describe('ResetPasswordPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows error and recovery CTA when token is missing', () => {
    render(
      <MemoryRouter initialEntries={['/auth/reset-password']}>
        <ResetPasswordPage />
      </MemoryRouter>
    )

    expect(screen.getByText(/invalid or missing reset token/i)).toBeInTheDocument()
    const cta = screen.getByRole('link', { name: /request a new recovery link/i })
    expect(cta).toHaveAttribute('href', '/auth/forgot-password')
  })

  it('rejects weak passwords client-side without calling resetPassword', async () => {
    render(
      <MemoryRouter initialEntries={['/auth/reset-password?token=valid-reset-token']}>
        <ResetPasswordPage />
      </MemoryRouter>
    )

    fireEvent.change(screen.getByLabelText(/^new password$/i), { target: { value: 'password123' } })
    fireEvent.change(screen.getByLabelText(/confirm new password/i), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: /reset password/i }))

    expect(await screen.findByText(/uppercase, lowercase, number, and special character/i)).toBeInTheDocument()
    expect(authService.resetPassword).not.toHaveBeenCalled()
  })

  it('submits strong password and renders completion state', async () => {
    vi.mocked(authService.resetPassword).mockResolvedValueOnce(undefined)

    render(
      <MemoryRouter initialEntries={['/auth/reset-password?token=valid-reset-token']}>
        <ResetPasswordPage />
      </MemoryRouter>
    )

    fireEvent.change(screen.getByLabelText(/^new password$/i), { target: { value: 'StrongPass123!' } })
    fireEvent.change(screen.getByLabelText(/confirm new password/i), { target: { value: 'StrongPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: /reset password/i }))

    await waitFor(() => {
      expect(authService.resetPassword).toHaveBeenCalledWith('valid-reset-token', 'StrongPass123!')
      expect(screen.getByText(/password reset complete/i)).toBeInTheDocument()
    })
  })

  it('renders ApiError message and recovery CTA on expired/invalid server rejection', async () => {
    vi.mocked(authService.resetPassword).mockRejectedValueOnce(new Error('Invalid or expired reset token'))

    render(
      <MemoryRouter initialEntries={['/auth/reset-password?token=expired-token']}>
        <ResetPasswordPage />
      </MemoryRouter>
    )

    fireEvent.change(screen.getByLabelText(/^new password$/i), { target: { value: 'StrongPass123!' } })
    fireEvent.change(screen.getByLabelText(/confirm new password/i), { target: { value: 'StrongPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: /reset password/i }))

    expect(await screen.findByText(/invalid or expired reset token/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /request a new recovery link/i })).toBeInTheDocument()
  })
})
