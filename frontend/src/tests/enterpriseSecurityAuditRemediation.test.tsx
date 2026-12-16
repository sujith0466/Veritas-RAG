import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import { getSafeExternalUrl } from '@/utils/redirect'
import { purgeTenantAndFeatureState } from '@/utils/sessionPurge'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { useNotificationStore } from '@/stores/notificationStore'
import { useAuthStore } from '@/stores/authStore'
import { SettingsLayout } from '@/pages/settings/SettingsLayout'
import { EditWorkspace } from '@/pages/workspace/EditWorkspace'
import { WorkspaceMembersPage } from '@/pages/workspace/WorkspaceMembersPage'
import { useMemberStore } from '@/stores/memberStore'
import { invitationService } from '@/services/invitationService'

describe('Enterprise Security Audit Remediation (Frontend)', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    useAuthStore.setState({
      user: {
        id: 'user-1',
        email: 'member@example.com',
        role: 'member',
        workspace_id: 'ws-1',
        tenant_id: 'ws-1',
        is_active: true,
        is_verified: true,
      } as any,
      status: 'AUTHENTICATED',
    })
    useWorkspaceStore.setState({
      workspaces: [{ id: 'ws-1', name: 'Primary WS', slug: 'primary-ws', status: 'active' } as any],
      currentWorkspace: { id: 'ws-1', name: 'Primary WS', slug: 'primary-ws', status: 'active' } as any,
    })
  })

  it('CLIENT-03: getSafeExternalUrl allows http/https and blocks javascript/data/vbscript', () => {
    expect(getSafeExternalUrl('https://example.com/docs?a=1')).toBe('https://example.com/docs?a=1')
    expect(getSafeExternalUrl('http://localhost:8000/page')).toBe('http://localhost:8000/page')
    expect(getSafeExternalUrl('javascript:alert(1)')).toBeNull()
    expect(getSafeExternalUrl('data:text/html,<script>alert(1)</script>')).toBeNull()
    expect(getSafeExternalUrl('vbscript:msgbox(1)')).toBeNull()
    expect(getSafeExternalUrl('/relative/path')).toBeNull()
    expect(getSafeExternalUrl('')).toBeNull()
  })

  it('CLIENT-02: purgeTenantAndFeatureState clears workspaces, notifications, and scoped browser storage', () => {
    useNotificationStore.getState().addNotification({ type: 'info', title: 'Test', message: 'Secret' } as any)
    sessionStorage.setItem('join_intent', 'abc')
    sessionStorage.setItem('raguard_active_doc_poll', JSON.stringify({ document_id: 'doc-99' }))
    sessionStorage.setItem('raguard_chat_draft:user-1:ws-1:new', 'draft text')
    localStorage.setItem('raguard-last-page', '/admin/audit')

    purgeTenantAndFeatureState()

    expect(useWorkspaceStore.getState().workspaces).toEqual([])
    expect(useWorkspaceStore.getState().currentWorkspace).toBeNull()
    expect(useNotificationStore.getState().notifications).toEqual([])
    expect(sessionStorage.getItem('join_intent')).toBeNull()
    expect(sessionStorage.getItem('raguard_active_doc_poll')).toBeNull()
    expect(sessionStorage.getItem('raguard_chat_draft:user-1:ws-1:new')).toBeNull()
    expect(localStorage.getItem('raguard-last-page')).toBeNull()
  })

  it('URL-02: SettingsLayout hides Workspace and Webhooks links from member role', () => {
    render(
      <MemoryRouter initialEntries={['/settings/profile']}>
        <SettingsLayout />
      </MemoryRouter>
    )
    expect(screen.queryByText('Workspace')).toBeNull()
    expect(screen.queryByText('Webhooks')).toBeNull()
    expect(screen.getAllByText('Profile').length).toBeGreaterThan(0)

    useAuthStore.setState({
      user: {
        id: 'user-2',
        email: 'admin@example.com',
        role: 'admin',
        workspace_id: 'ws-1',
        tenant_id: 'ws-1',
        is_active: true,
        is_verified: true,
      } as any,
    })
    render(
      <MemoryRouter initialEntries={['/settings/profile']}>
        <SettingsLayout />
      </MemoryRouter>
    )
    expect(screen.getAllByText('Workspace').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Webhooks').length).toBeGreaterThan(0)
  })

  it('URL-01: EditWorkspace does not fall back to currentWorkspace on unknown slug', () => {
    render(
      <MemoryRouter initialEntries={['/w/unknown-other-ws/edit']}>
        <Routes>
          <Route path="/w/:slug/edit" element={<EditWorkspace />} />
        </Routes>
      </MemoryRouter>
    )
    expect(screen.getByText('Workspace not found')).toBeTruthy()
  })

  it('URL-01: WorkspaceMembersPage does not fire API calls for unauthorized workspaceId param', () => {
    const fetchMembersSpy = vi.spyOn(useMemberStore.getState(), 'fetchMembers').mockResolvedValue(undefined as any)
    const listInvSpy = vi.spyOn(invitationService, 'listInvitations').mockResolvedValue({ items: [], total: 0 } as any)

    render(
      <MemoryRouter initialEntries={['/workspaces/00000000-0000-0000-0000-000000009999/members']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/members" element={<WorkspaceMembersPage />} />
        </Routes>
      </MemoryRouter>
    )

    expect(fetchMembersSpy).not.toHaveBeenCalled()
    expect(listInvSpy).not.toHaveBeenCalled()
    fetchMembersSpy.mockRestore()
    listInvSpy.mockRestore()
  })
})
