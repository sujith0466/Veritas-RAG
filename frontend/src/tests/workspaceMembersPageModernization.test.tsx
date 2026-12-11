import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { WorkspaceMembersPage } from '@/pages/workspace/WorkspaceMembersPage'
import { useMemberStore } from '@/stores/memberStore'
import { useAuthStore } from '@/stores/authStore'
import { invitationService } from '@/services/invitationService'
import { accessRequestService } from '@/services/accessRequestService'

describe('WS-B12: Workspace Members & Role Hierarchy Modern UX', () => {
  const mockWorkspaceId = 'ws-test-b12-members'

  const mockMembers = [
    {
      id: 'm-owner-1',
      workspace_id: mockWorkspaceId,
      user_id: 'u-owner-1',
      role: 'OWNER',
      status: 'ACTIVE',
      joined_at: '2026-09-01T10:00:00Z',
      user: {
        id: 'u-owner-1',
        email: 'owner@veritas.rag',
        username: 'lead_owner',
        display_name: 'Lead Architect',
      },
    },
    {
      id: 'm-admin-2',
      workspace_id: mockWorkspaceId,
      user_id: 'u-admin-2',
      role: 'ADMIN',
      status: 'ACTIVE',
      joined_at: '2026-09-10T12:00:00Z',
      user: {
        id: 'u-admin-2',
        email: 'ops_admin@veritas.rag',
        username: 'ops_lead',
        display_name: 'Operations Admin',
      },
    },
    {
      id: 'm-member-3',
      workspace_id: mockWorkspaceId,
      user_id: 'u-member-3',
      role: 'MEMBER',
      status: 'SUSPENDED',
      joined_at: '2026-09-15T15:00:00Z',
      user: {
        id: 'u-member-3',
        email: 'analyst@veritas.rag',
        username: 'data_analyst',
        display_name: 'Data Analyst',
      },
    },
  ]

  const mockInvitations = [
    {
      id: 'inv-1',
      workspace_id: mockWorkspaceId,
      email: 'new_member@external.com',
      role: 'MEMBER',
      status: 'PENDING',
      expires_at: '2026-10-15T00:00:00Z',
      created_at: '2026-10-01T00:00:00Z',
    },
  ]

  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({
      user: {
        id: 'u-owner-1',
        email: 'owner@veritas.rag',
        role: 'OWNER',
        workspace_id: mockWorkspaceId,
        workspace_name: 'Veritas Quantum',
      } as any,
      status: 'AUTHENTICATED',
    })

    useMemberStore.setState({
      members: mockMembers as any,
      total: 3,
      isLoading: false,
      error: null,
      fetchMembers: vi.fn(),
      updateRole: vi.fn(),
      suspendMember: vi.fn(),
      restoreMember: vi.fn(),
      removeMember: vi.fn(),
      bulkManage: vi.fn(),
      clearError: vi.fn(),
    })

    vi.spyOn(invitationService, 'listInvitations').mockResolvedValue({
      items: mockInvitations as any,
      pagination: { page: 1, size: 50, total_elements: 1, total_pages: 1 },
    } as any)

    vi.spyOn(accessRequestService, 'listRequests').mockResolvedValue({
      items: [],
      pagination: { page: 1, size: 50, total_elements: 0, total_pages: 0 },
    } as any)
  })

  it('does not render active seats badge beside Members & Access heading', async () => {
    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    expect(screen.getByRole('heading', { level: 1, name: 'Members & Access' })).toBeInTheDocument()
    expect(screen.queryByText(/Active Seat/i)).not.toBeInTheDocument()
  })

  it('renders members list with clear distinction between Owner and other roles', async () => {
    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    expect(screen.getByText('Lead Architect')).toBeInTheDocument()
    expect(screen.getByText('Operations Admin')).toBeInTheDocument()
    expect(screen.getByText('Data Analyst')).toBeInTheDocument()

    // Owner protection is visually distinguished
    expect(screen.getByText('Protected')).toBeInTheDocument()
    expect(screen.getByText('OWNER')).toBeInTheDocument()
  })

  it('prioritizes current user as first row in members table with YOU badge', async () => {
    // Set current user as analyst (3rd member in mockMembers array)
    useAuthStore.setState({
      user: {
        id: 'u-member-3',
        email: 'analyst@veritas.rag',
        role: 'MEMBER',
        workspace_id: mockWorkspaceId,
      } as any,
      status: 'AUTHENTICATED',
    })

    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    const rows = screen.getAllByRole('row')
    // row 0 is header row, row 1 must be the current user (Data Analyst)
    expect(rows[1]).toHaveTextContent('Data Analyst')
    expect(rows[1]).toHaveTextContent('YOU')
    expect(rows[2]).toHaveTextContent('Lead Architect')
    expect(rows[3]).toHaveTextContent('Operations Admin')
  })

  it('toggles canonical role hierarchy guide panel', async () => {
    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    const guideBtn = screen.getByRole('button', { name: /Role Permissions/i })
    expect(guideBtn).toBeInTheDocument()

    // Initially closed
    expect(screen.queryByText('Canonical Role Hierarchy & Permissions')).not.toBeInTheDocument()

    // Click to open
    fireEvent.click(guideBtn)
    expect(screen.getByText('Canonical Role Hierarchy & Permissions')).toBeInTheDocument()
    expect(screen.getByText('Workspace Owner')).toBeInTheDocument()
    expect(screen.getByText('Administrator')).toBeInTheDocument()
    expect(screen.getByText('Team Member')).toBeInTheDocument()
    expect(screen.queryByText('Read-Only Viewer')).not.toBeInTheDocument()
  })

  it('opens in-app confirmation modal for member action and executes service action', async () => {
    const removeMemberSpy = vi.fn().mockResolvedValue(undefined)
    useMemberStore.setState({
      ...useMemberStore.getState(),
      removeMember: removeMemberSpy,
    })

    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    // Click remove button on non-owner member (Operations Admin)
    const removeBtns = screen.getAllByTitle('Remove Member')
    expect(removeBtns.length).toBeGreaterThanOrEqual(1)
    fireEvent.click(removeBtns[0])

    // In-app modal should appear
    expect(await screen.findByText('Confirm Member Removal')).toBeInTheDocument()
    expect(screen.getByText('Target Member:')).toBeInTheDocument()

    // Click confirm button
    const confirmBtn = screen.getByRole('button', { name: 'Confirm' })
    fireEvent.click(confirmBtn)

    await waitFor(() => {
      expect(removeMemberSpy).toHaveBeenCalledWith(mockWorkspaceId, 'm-admin-2')
    })
  })

  it('switches to pending invitations tab and displays invitations list', async () => {
    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    const invitationsTab = screen.getByRole('button', { name: /Pending Invitations/i })
    fireEvent.click(invitationsTab)

    expect(await screen.findByText('new_member@external.com')).toBeInTheDocument()
    expect(screen.getByText('PENDING')).toBeInTheDocument()
  })

  it('uses consistent overflow-x-auto table containers across all three tabs and displays Applicant Name + read-only View modal in Access Requests', async () => {
    const approveSpy = vi.spyOn(accessRequestService, 'approveRequest')
    const rejectSpy = vi.spyOn(accessRequestService, 'rejectRequest')
    vi.spyOn(accessRequestService, 'listRequests').mockResolvedValue({
      items: [
        {
          id: 'req-1',
          workspace_id: mockWorkspaceId,
          user_id: 'user-req-uuid-111',
          request_type: 'JOIN_APPROVAL',
          current_role: null,
          requested_role: 'MEMBER',
          status: 'PENDING',
          reason: 'Need access to enterprise Qdrant corpus.',
          reviewed_by_id: null,
          reviewed_at: null,
          rejection_reason: null,
          created_at: '2026-12-10T10:30:00Z',
          user_email: 'priya.sharma@veritas.ai',
          user_display_name: 'Priya Sharma',
        },
        {
          id: 'req-2',
          workspace_id: mockWorkspaceId,
          user_id: 'user-req-uuid-222',
          request_type: 'ROLE_ELEVATION',
          current_role: 'MEMBER',
          requested_role: 'ADMIN',
          status: 'PENDING',
          reason: null,
          reviewed_by_id: null,
          reviewed_at: null,
          rejection_reason: null,
          created_at: '2026-12-10T11:00:00Z',
          user_email: null,
          user_display_name: null,
        },
      ],
      total: 2,
      skip: 0,
      limit: 50,
    })

    const { container } = render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    // Active Members tab uses overflow-x-auto wrapper
    expect(container.querySelector('.overflow-x-auto table')).toBeInTheDocument()

    // Pending Invitations tab uses overflow-x-auto wrapper
    fireEvent.click(screen.getByRole('button', { name: /Pending Invitations/i }))
    expect(await screen.findByText('new_member@external.com')).toBeInTheDocument()
    expect(container.querySelector('.overflow-x-auto table')).toBeInTheDocument()

    // Switch to Access Requests tab
    fireEvent.click(await screen.findByRole('button', { name: /Access Requests/i }))
    expect(await screen.findByText('Priya Sharma')).toBeInTheDocument()
    expect(screen.getByText('priya.sharma@veritas.ai')).toBeInTheDocument()
    expect(screen.getByText('Applicant Name')).toBeInTheDocument()
    expect(screen.getByText('Applicant Identity')).toBeInTheDocument()
    expect(container.querySelector('.overflow-x-auto table')).toBeInTheDocument()

    // Missing name falls back to '—' rather than UUID in Applicant Name, while Identity shows user_id
    expect(screen.getByText('user-req-uuid-222')).toBeInTheDocument()

    // Click View button on Priya Sharma's request -> opens read-only modal without mutating state
    const viewBtn = screen.getByRole('button', { name: /View access request from Priya Sharma/i })
    fireEvent.click(viewBtn)

    const dialog = await screen.findByRole('dialog', { name: 'Access Request Details' })
    expect(dialog).toBeInTheDocument()
    expect(dialog).toHaveTextContent('Need access to enterprise Qdrant corpus.')
    expect(dialog).toHaveTextContent('user-req-uuid-111')
    expect(approveSpy).not.toHaveBeenCalled()
    expect(rejectSpy).not.toHaveBeenCalled()

    // Escape closes modal cleanly
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Access Request Details' })).not.toBeInTheDocument()
    })

    // Re-open, confirm bottom Close button is removed, and close via top-right X icon
    fireEvent.click(viewBtn)
    await screen.findByRole('dialog', { name: 'Access Request Details' })
    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument()
    const closeXBtn = await screen.findByRole('button', { name: 'Close access request details' })
    fireEvent.click(closeXBtn)
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Access Request Details' })).not.toBeInTheDocument()
    })

    // Approve and Reject remain visible and functional
    expect(screen.getAllByRole('button', { name: 'Approve' }).length).toBe(2)
    expect(screen.getAllByRole('button', { name: 'Reject' }).length).toBe(2)
  })

  it('supports Approve and Reject actions inside the View popup with error retention and confirmation workflow', async () => {
    const approveSpy = vi
      .spyOn(accessRequestService, 'approveRequest')
      .mockRejectedValueOnce(new Error('Approval conflict'))
      .mockResolvedValueOnce({ success: true, request: {} as any })
    const rejectSpy = vi
      .spyOn(accessRequestService, 'rejectRequest')
      .mockResolvedValueOnce({ success: true, request: {} as any })

    vi.spyOn(accessRequestService, 'listRequests').mockResolvedValue({
      items: [
        {
          id: 'req-popup-1',
          workspace_id: mockWorkspaceId,
          user_id: 'user-req-uuid-111',
          request_type: 'JOIN_APPROVAL',
          current_role: null,
          requested_role: 'MEMBER',
          status: 'PENDING',
          reason: 'Please grant access.',
          reviewed_by_id: null,
          reviewed_at: null,
          rejection_reason: null,
          created_at: '2026-12-10T10:30:00Z',
          user_email: 'priya.sharma@veritas.ai',
          user_display_name: 'Priya Sharma',
        },
        {
          id: 'req-popup-2',
          workspace_id: mockWorkspaceId,
          user_id: 'user-req-uuid-222',
          request_type: 'ROLE_ELEVATION',
          current_role: 'MEMBER',
          requested_role: 'ADMIN',
          status: 'PENDING',
          reason: 'Need admin privileges.',
          reviewed_by_id: null,
          reviewed_at: null,
          rejection_reason: null,
          created_at: '2026-12-10T11:00:00Z',
          user_email: 'rahul.verma@veritas.ai',
          user_display_name: 'Rahul Verma',
        },
      ],
      total: 2,
      skip: 0,
      limit: 50,
    })

    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    fireEvent.click(await screen.findByRole('button', { name: /Access Requests/i }))
    const priyaViewBtn = await screen.findByRole('button', {
      name: /View access request from Priya Sharma/i,
    })
    fireEvent.click(priyaViewBtn)

    const dialog = await screen.findByRole('dialog', { name: 'Access Request Details' })
    const { within } = await import('@testing-library/react')
    const modalApproveBtn = within(dialog).getByRole('button', { name: 'Approve' })

    // 1. Failed approval retains popup and shows error
    fireEvent.click(modalApproveBtn)
    expect(await within(dialog).findByText('Approval conflict')).toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Access Request Details' })).toBeInTheDocument()

    // 2. Successful approval calls handler and closes popup
    fireEvent.click(modalApproveBtn)
    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledWith(mockWorkspaceId, 'req-popup-1')
      expect(screen.queryByRole('dialog', { name: 'Access Request Details' })).not.toBeInTheDocument()
    })

    // 3. Reject inside popup opens confirmation dialog with rationale and closes both on confirm
    const rahulViewBtn = screen.getByRole('button', {
      name: /View access request from Rahul Verma/i,
    })
    fireEvent.click(rahulViewBtn)
    const rahulDialog = await screen.findByRole('dialog', { name: 'Access Request Details' })
    fireEvent.click(within(rahulDialog).getByRole('button', { name: 'Reject' }))

    const rationaleInput = await screen.findByLabelText(/Rejection Rationale/i)
    fireEvent.change(rationaleInput, { target: { value: 'Insufficient justification' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))

    await waitFor(() => {
      expect(rejectSpy).toHaveBeenCalledWith(mockWorkspaceId, 'req-popup-2', {
        rejection_reason: 'Insufficient justification',
      })
      expect(screen.queryByRole('dialog', { name: 'Access Request Details' })).not.toBeInTheDocument()
    })
  })

  it('opens Role Permissions in a read-only canonical popup without bottom Close button and dismisses with Escape or X', async () => {
    render(
      <BrowserRouter>
        <WorkspaceMembersPage />
      </BrowserRouter>
    )

    const roleBtn = screen.getByRole('button', { name: /Role Permissions/i })
    fireEvent.click(roleBtn)

    const dialog = await screen.findByRole('dialog', {
      name: 'Canonical Role Hierarchy & Permissions',
    })
    expect(dialog).toBeInTheDocument()
    expect(dialog).toHaveTextContent('Workspace Owner')
    expect(dialog).toHaveTextContent('Administrator')
    expect(dialog).toHaveTextContent('Team Member')
    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(
        screen.queryByRole('dialog', { name: 'Canonical Role Hierarchy & Permissions' })
      ).not.toBeInTheDocument()
    })

    fireEvent.click(roleBtn)
    const closeXBtn = await screen.findByRole('button', { name: 'Close role permissions' })
    fireEvent.click(closeXBtn)
    await waitFor(() => {
      expect(
        screen.queryByRole('dialog', { name: 'Canonical Role Hierarchy & Permissions' })
      ).not.toBeInTheDocument()
    })
  })
})
