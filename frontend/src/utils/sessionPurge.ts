import { appQueryClient } from '@/providers/QueryProvider'
import { useChatStore } from '@/stores/chatStore'
import { useFolderStore } from '@/stores/folderStore'
import { useInAppNotificationStore } from '@/stores/inAppNotificationStore'
import { useKnowledgeHealthStore } from '@/stores/knowledgeHealthStore'
import { useMemberStore } from '@/stores/memberStore'
import { useNotificationStore } from '@/stores/notificationStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'

/**
 * Purges all tenant-, chat-, notification-, and user-scoped client state.
 * Called on logout, cross-tab LOGOUT, session expiry, and user identity switch.
 */
export function purgeTenantAndFeatureState(): void {
  try {
    useChatStore.getState().clearChatState()
  } catch {
    // Store may not be initialized in isolated unit tests
  }
  try {
    useMemberStore.getState().clearMemberState()
  } catch {}
  try {
    useFolderStore.getState().clearFolderState()
  } catch {}
  try {
    useKnowledgeHealthStore.getState().clearKnowledgeHealthState()
  } catch {}
  try {
    useInAppNotificationStore.getState().reset()
  } catch {}
  try {
    useNotificationStore.getState().clearAll()
  } catch {}
  try {
    useWorkspaceStore.getState().resetWorkspaceResolution()
  } catch {}
  try {
    appQueryClient.clear()
  } catch {}
  try {
    sessionStorage.removeItem('join_intent')
    sessionStorage.removeItem('raguard_active_doc_poll')
    for (let i = sessionStorage.length - 1; i >= 0; i--) {
      const key = sessionStorage.key(i)
      if (key && key.startsWith('raguard_chat_draft:')) {
        sessionStorage.removeItem(key)
      }
    }
  } catch {}
  try {
    localStorage.removeItem('raguard-last-page')
  } catch {}
}
