import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { UserMenu } from '@/components/navigation/UserMenu'
import { LogoutConfirmDialog } from '@/components/auth/LogoutConfirmDialog'
import { ToastContainer } from '@/components/feedback/Toast'
import { useAuthStore } from '@/stores/authStore'
import { useNotificationStore } from '@/stores/notificationStore'
import { authService } from '@/services/auth/authService'

const mockNavigate = vi.fn()

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('@/services/auth/authService', () => ({
  authService: {
    logout: vi.fn(),
  },
}))

describe('Logout Dynamic Island Notification', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useNotificationStore.getState().clearAll()
    useAuthStore.setState({
      status: 'AUTHENTICATED',
      token: 'test-token',
      user: {
        id: 'u-1',
        email: 'user@example.com',
        role: 'MEMBER' as any,
        workspace_id: 'ws-1',
        tenant_id: 'ws-1',
      } as any,
    })
    vi.mocked(authService.logout).mockResolvedValue(undefined)
  })

  it('dispatches Signed Out success notification and navigates to landing page from UserMenu', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <UserMenu />
      </MemoryRouter>
    )

    await user.click(screen.getByLabelText('User menu'))
    const logoutItem = await screen.findByText('Log out')
    await user.click(logoutItem)

    await waitFor(() => {
      expect(authService.logout).toHaveBeenCalledTimes(1)
    })

    expect(mockNavigate).toHaveBeenCalledWith('/', { replace: true })
    expect(useAuthStore.getState().status).toBe('UNAUTHENTICATED')

    const notifications = useNotificationStore.getState().notifications
    expect(notifications).toHaveLength(1)
    expect(notifications[0]).toMatchObject({
      title: 'You have been securely signed out.',
      type: 'success',
      hidePillLabel: true,
    })
    expect(notifications[0].message).toBeUndefined()
  })

  it('closes LogoutConfirmDialog and dispatches a single Signed Out notification', async () => {
    const onOpenChange = vi.fn()

    render(
      <MemoryRouter>
        <LogoutConfirmDialog open={true} onOpenChange={onOpenChange} />
      </MemoryRouter>
    )

    fireEvent.click(screen.getByRole('button', { name: 'Sign Out' }))

    await waitFor(() => {
      expect(authService.logout).toHaveBeenCalledTimes(1)
    })

    expect(onOpenChange).toHaveBeenCalledWith(false)
    const notifications = useNotificationStore.getState().notifications
    expect(notifications).toHaveLength(1)
    expect(notifications[0]).toMatchObject({
      title: 'You have been securely signed out.',
      type: 'success',
      hidePillLabel: true,
    })
    expect(notifications[0].message).toBeUndefined()
  })

  it('dispatches Sign Out Failed error notification when logout rejects', async () => {
    vi.mocked(authService.logout).mockRejectedValueOnce(new Error('Network timeout'))
    const onOpenChange = vi.fn()

    render(
      <MemoryRouter>
        <LogoutConfirmDialog open={true} onOpenChange={onOpenChange} />
      </MemoryRouter>
    )

    fireEvent.click(screen.getByRole('button', { name: 'Sign Out' }))

    await waitFor(() => {
      expect(useNotificationStore.getState().notifications).toHaveLength(1)
    })

    expect(onOpenChange).toHaveBeenCalledWith(false)
    expect(useNotificationStore.getState().notifications[0]).toMatchObject({
      title: 'Sign Out Failed',
      message: 'Network timeout',
      type: 'error',
    })
  })

  it('renders only the message without separate Success wording when hidePillLabel is set', async () => {
    useNotificationStore.getState().addNotification({
      title: 'Logged in successfully.',
      type: 'success',
      duration: 4000,
      hidePillLabel: true,
    })

    render(<ToastContainer />)

    await waitFor(() => {
      expect(screen.getByText('Logged in successfully.')).toBeVisible()
    })
    expect(screen.queryByText('Success')).not.toBeVisible()
  })
})
