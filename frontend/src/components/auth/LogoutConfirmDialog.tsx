import { useRef, useState } from 'react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../common/Dialog'
import { Button } from '../common/Button'
import { useAuth } from '@/hooks/useAuth'

interface LogoutConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function LogoutConfirmDialog({ open, onOpenChange }: LogoutConfirmDialogProps) {
  const { logout } = useAuth()
  const [isLoading, setIsLoading] = useState(false)
  const isSubmittingRef = useRef(false)

  const handleLogout = async () => {
    if (isSubmittingRef.current) return
    isSubmittingRef.current = true
    setIsLoading(true)
    try {
      onOpenChange(false)
      await logout()
    } catch {
      // Failure notification is dispatched by useAuth().logout()
    } finally {
      isSubmittingRef.current = false
      setIsLoading(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Sign Out</DialogTitle>
          <DialogDescription>
            Are you sure you want to sign out of Veritas RAG? You will need to re-authenticate to access the platform.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={isLoading}
          >
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={handleLogout}
            isLoading={isLoading}
          >
            Sign Out
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
