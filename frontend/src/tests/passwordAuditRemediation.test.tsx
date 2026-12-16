import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { extractApiErrorMessage, validatePasswordPolicy } from '@/utils/validators'
import { PasswordStrength } from '@/components/auth/PasswordStrength'
import { SecuritySettings } from '@/pages/settings/SecuritySettings'
import { useAuthStore } from '@/stores/authStore'
import { authService } from '@/services/auth/authService'
import { apiClient } from '@/api/client'
import '@/api/interceptors'

vi.mock('@/hooks/useToast', () => ({
  useToast: () => ({ toast: vi.fn() }),
}))

vi.mock('@/services/auth/authService', () => ({
  authService: {
    changePassword: vi.fn(),
    requestChangePasswordCode: vi.fn(),
    verifyChangePasswordCode: vi.fn(),
    completeChangePassword: vi.fn(),
    refresh: vi.fn(),
  },
}))

describe('Password Audit Remediation Verification (PWD-02, PWD-03, PWD-11, PWD-17)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({
      token: 'valid-access-token',
      status: 'AUTHENTICATED',
      user: {
        id: 'user-1',
        email: 'user@example.com',
        role: 'member',
        is_active: true,
        is_verified: true,
      } as any,
    })
  })

  it('PWD-02: 401 interceptor does NOT trigger /auth/refresh on /auth/login or wrong current password', async () => {
    const adapterSpy = vi.fn().mockImplementation(async (config: any) => {
      const error: any = new Error('Unauthorized')
      error.config = config
      error.isAxiosError = true
      error.response = {
        status: 401,
        data: {
          error: {
            code: 'AUTH_001',
            message: config.url?.includes('/auth/change-password')
              ? 'Incorrect current password.'
              : 'Invalid email or password',
            request_id: 'req-1',
          },
        },
      }
      throw error
    })

    const origAdapter = apiClient.defaults.adapter
    apiClient.defaults.adapter = adapterSpy
    try {
      await expect(apiClient.post('/auth/login', { email: 'a@b.com', password: 'bad' })).rejects.toMatchObject({
        status: 401,
        message: 'Invalid email or password',
      })
      await expect(
        apiClient.post('/auth/change-password', { current_password: 'bad', new_password: 'NewValidPassword1!' })
      ).rejects.toMatchObject({
        status: 401,
        message: 'Incorrect current password.',
      })
      expect(adapterSpy).toHaveBeenCalledTimes(2)
      expect(authService.refresh).not.toHaveBeenCalled()
    } finally {
      apiClient.defaults.adapter = origAdapter
    }
  })

  it('PWD-03: validatePasswordPolicy matches backend rules and extractApiErrorMessage reads 422 detail.errors', () => {
    expect(validatePasswordPolicy('Sh1!a')).toContain('8 characters')
    expect(validatePasswordPolicy('A'.repeat(73) + 'a1!')).toContain('72 bytes')
    expect(validatePasswordPolicy('lowercase1!')).toContain('uppercase')
    expect(validatePasswordPolicy('UPPERCASE1!')).toContain('lowercase')
    expect(validatePasswordPolicy('NoDigitsHere!')).toContain('number')
    expect(validatePasswordPolicy('NoSpecialChar123')).toContain('special character')
    expect(validatePasswordPolicy('Space Only 123A')).toContain('special character')
    expect(validatePasswordPolicy('ValidPass!2026')).toBeNull()

    const msg = extractApiErrorMessage(
      {
        message: 'Request body validation failed',
        detail: { errors: [{ field: 'new_password', message: 'Password must contain at least one uppercase letter.' }] },
      },
      'Fallback'
    )
    expect(msg).toBe('Password must contain at least one uppercase letter.')
  })

  it('PWD-11: PasswordStrength supports theme-aware settings variant', () => {
    const { container } = render(<PasswordStrength password="ValidPass!2026" variant="settings" />)
    expect(container.innerHTML).toContain('text-foreground')
    expect(container.innerHTML).toContain('bg-muted/40')
    expect(container.innerHTML).not.toContain('text-white/95')
  })

  it('PWD-17: SecuritySettings shows inline mismatch helper when confirm password differs', () => {
    render(
      <MemoryRouter>
        <SecuritySettings />
      </MemoryRouter>
    )
    fireEvent.change(screen.getByLabelText(/^New Password$/i), { target: { value: 'ValidPass!2026' } })
    fireEvent.change(screen.getByLabelText(/^Confirm New Password$/i), { target: { value: 'Mismatch!2026' } })
    expect(screen.getByText(/Passwords do not match\./i)).toBeInTheDocument()
  })
})
