import { AuthProvider } from './AuthProvider'
import { ToastProvider } from './ToastProvider'

export function AppProvider({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <ToastProvider>
        {children}
      </ToastProvider>
    </AuthProvider>
  )
}
