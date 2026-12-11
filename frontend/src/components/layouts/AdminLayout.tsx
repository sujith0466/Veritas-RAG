import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Briefcase,
  Users,
  CreditCard,
  Activity,
  ShieldAlert,
  Menu,
  X,
  ArrowLeft,
  ChevronDown,
  Check,
  Building2,
  CheckCircle2,
} from 'lucide-react'
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion'
import { workspacePageVariants } from '@/motion'
import { cn } from '@/utils/cn'
import { useAuthStore } from '@/stores/authStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { Button } from '@/components/common/Button'

interface AdminNavItem {
  name: string
  href: string
  icon: React.ComponentType<{ className?: string }>
  description: string
  badge?: string
}

const adminNav: AdminNavItem[] = [
  {
    name: 'Workspace Settings',
    href: '/admin/workspace',
    icon: Briefcase,
    description: 'Identity, policies, and data exports',
  },
  {
    name: 'Members & Access',
    href: '/admin/members',
    icon: Users,
    description: 'Team seats, invitations, and roles',
  },
  {
    name: 'Resource & Governance',
    href: '/admin/quota',
    icon: CreditCard,
    description: 'Inference limits and token policies',
  },
  {
    name: 'Audit Ledger',
    href: '/admin/audit',
    icon: Activity,
    description: 'Security and administrative audit trail',
  },
]

export function AdminLayout() {
  const location = useLocation()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const currentWorkspace = useWorkspaceStore((s) => s.currentWorkspace)
  const shouldReduceMotion = useReducedMotion()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [navMenuOpen, setNavMenuOpen] = useState(false)
  const dropdownRef = useRef<HTMLDivElement>(null)

  const isPlatformAdmin = String(user?.role || '').trim().toLowerCase() === 'platform_admin'
  const userRole = String(user?.role || 'MEMBER').trim().toUpperCase()
  const workspaceName = currentWorkspace?.name || user?.workspace_name || 'Current Workspace'

  const navItems = [...adminNav]
  if (isPlatformAdmin) {
    navItems.push({
      name: 'Platform Admin',
      href: '/admin/platform',
      icon: ShieldAlert,
      description: 'Cross-workspace global infrastructure',
      badge: 'SYSTEM',
    })
  }

  const activeItem =
    navItems.find((item) => location.pathname.startsWith(item.href)) || navItems[0]
  const ActiveIcon = activeItem.icon

  // Close dropdown on route change (supports browser back/forward)
  useEffect(() => {
    setNavMenuOpen(false)
  }, [location.pathname])

  // Close dropdown on outside click or Escape key
  useEffect(() => {
    if (!navMenuOpen) return
    const handlePointerDown = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setNavMenuOpen(false)
      }
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setNavMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handlePointerDown)
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [navMenuOpen])

  const renderNavLinks = (onItemClick?: () => void) => (
    <div className="space-y-2" ref={!onItemClick ? dropdownRef : undefined}>
      <div className="px-1 pb-1 text-2xs font-mono font-semibold uppercase tracking-wider text-muted-foreground/75">
        Control Plane
      </div>

      {/* Compact Premium Dropdown Selector (Option A) */}
      <div className="relative">
        <button
          type="button"
          onClick={() => setNavMenuOpen((prev) => !prev)}
          aria-haspopup="listbox"
          aria-expanded={navMenuOpen}
          aria-label={`Administration section: ${activeItem.name}`}
          className={cn(
            'w-full flex items-center justify-between gap-2.5 px-3 py-2.5 rounded-xl border text-left transition-all duration-150 cursor-pointer',
            'bg-card/90 backdrop-blur-md shadow-[0_1px_2px_rgba(15,23,42,0.04),0_6px_16px_-10px_rgba(15,23,42,0.08)]',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary',
            navMenuOpen
              ? 'border-primary/40 ring-1 ring-primary/15'
              : 'border-border/80 hover:border-primary/30 hover:bg-card'
          )}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-1.5 rounded-lg bg-primary/10 text-primary border border-primary/20 shrink-0">
              <ActiveIcon className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-foreground truncate leading-tight">
                {activeItem.name}
              </div>
              <div className="text-[11px] text-muted-foreground truncate mt-0.5">
                Administration section
              </div>
            </div>
          </div>
          <ChevronDown
            className={cn(
              'h-4 w-4 text-muted-foreground shrink-0 transition-transform duration-200',
              navMenuOpen && 'rotate-180 text-primary'
            )}
          />
        </button>

        <AnimatePresence>
          {navMenuOpen && (
            <motion.div
              role="listbox"
              aria-label="Admin Navigation"
              initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.98 }}
              transition={{ duration: shouldReduceMotion ? 0.08 : 0.16, ease: [0.16, 1, 0.3, 1] }}
              className="mt-2 w-full rounded-xl border border-border/80 bg-card/95 backdrop-blur-md shadow-xl p-1.5 space-y-1 z-30"
            >
              {navItems.map((item) => {
                const isActive = location.pathname.startsWith(item.href)
                const Icon = item.icon
                return (
                  <button
                    key={item.name}
                    type="button"
                    role="option"
                    aria-selected={isActive}
                    onClick={() => {
                      navigate(item.href)
                      setNavMenuOpen(false)
                      onItemClick?.()
                    }}
                    className={cn(
                      'w-full group flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left transition-colors duration-150 cursor-pointer',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary',
                      isActive
                        ? 'bg-primary/10 text-primary border border-primary/20'
                        : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground border border-transparent'
                    )}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={cn(
                          'p-1.5 rounded-md shrink-0 transition-colors',
                          isActive
                            ? 'bg-primary/15 text-primary'
                            : 'bg-muted/50 text-muted-foreground group-hover:text-foreground group-hover:bg-muted'
                        )}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </div>
                      <div className="min-w-0">
                        <div className={cn('text-xs leading-tight truncate', isActive ? 'font-semibold text-foreground' : 'font-medium')}>
                          {item.name}
                        </div>
                        <div className="text-[10px] text-muted-foreground/80 truncate mt-0.5">
                          {item.description}
                        </div>
                      </div>
                    </div>
                    {isActive && (
                      <Check className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                    )}
                  </button>
                )
              })}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  )

  return (
    <div className="flex flex-col h-full bg-background text-foreground">
      {/* Mobile Top Navigation Bar */}
      <div className="md:hidden flex items-center justify-between px-4 py-3 border-b border-border bg-card/75 backdrop-blur-md sticky top-0 z-20">
        <div className="flex items-center gap-2.5">
          <Link
            to="/dashboard"
            className="p-1.5 rounded-md hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
            title="Return to Dashboard"
            aria-label="Return to Dashboard"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <Link
            to="/"
            aria-label="Veritas RAG Home - Return to landing page"
            className="flex items-center gap-2 group outline-none focus-visible:ring-2 focus-visible:ring-primary rounded p-0.5"
          >
            <div className="relative h-5 w-5 shrink-0 flex items-center justify-center">
              <img
                src="/veritas-rag-icon-light.png"
                alt="Veritas RAG"
                width={20}
                height={20}
                className="h-5 w-5 object-contain dark:hidden"
                decoding="async"
              />
              <img
                src="/veritas-rag-icon-dark.png"
                alt="Veritas RAG"
                width={20}
                height={20}
                className="h-5 w-5 object-contain hidden dark:block"
                decoding="async"
              />
            </div>
            <span className="font-semibold text-sm group-hover:text-primary transition-colors">Admin Console</span>
          </Link>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={() => setMobileOpen(!mobileOpen)}
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? 'Close navigation drawer' : 'Open navigation drawer'}
          className="p-2 h-8 w-8"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </Button>
      </div>

      {/* Mobile Navigation Drawer Sheet */}
      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
              onClick={() => setMobileOpen(false)}
              className="md:hidden fixed inset-0 z-30 bg-background/80 backdrop-blur-sm"
              aria-hidden="true"
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', damping: 25, stiffness: 300 }}
              className="md:hidden fixed inset-y-0 left-0 z-40 w-72 bg-card border-r border-border p-5 flex flex-col shadow-2xl"
            >
              <div className="flex items-center justify-between pb-4 border-b border-border/60 mb-4">
                <Link
                  to="/"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Veritas RAG Home - Return to landing page"
                  className="flex items-center gap-2 group outline-none focus-visible:ring-2 focus-visible:ring-primary rounded p-0.5"
                >
                  <div className="relative h-6 w-6 shrink-0 flex items-center justify-center">
                    <img
                      src="/veritas-rag-icon-light.png"
                      alt="Veritas RAG"
                      width={24}
                      height={24}
                      className="h-6 w-6 object-contain dark:hidden"
                      decoding="async"
                    />
                    <img
                      src="/veritas-rag-icon-dark.png"
                      alt="Veritas RAG"
                      width={24}
                      height={24}
                      className="h-6 w-6 object-contain hidden dark:block"
                      decoding="async"
                    />
                  </div>
                  <span className="font-bold text-base group-hover:text-primary transition-colors">Administration</span>
                </Link>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setMobileOpen(false)}
                  className="h-8 w-8 p-0"
                  aria-label="Close menu"
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>

              {/* Workspace Badge Mobile */}
              <div className="p-3 mb-4 rounded-lg bg-muted/40 border border-border/60 space-y-1">
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Building2 className="h-3.5 w-3.5" />
                  <span className="font-medium truncate">{workspaceName}</span>
                </div>
                <div className="flex items-center justify-between pt-1 text-2xs">
                  <span className="text-muted-foreground font-mono">Role</span>
                  <span className="font-mono font-semibold text-primary">{userRole}</span>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto">
                {renderNavLinks(() => setMobileOpen(false))}
              </div>

              <div className="pt-4 border-t border-border/60">
                <Link
                  to="/dashboard"
                  onClick={() => setMobileOpen(false)}
                  className="flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground transition-colors p-2"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>Exit to Main Dashboard</span>
                </Link>
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>

      {/* Main Layout Container */}
      <div className="flex-1 flex overflow-hidden">
        {/* Desktop Persistent Sidebar */}
        <aside className="w-64 flex-shrink-0 border-r border-border/70 bg-card/50 backdrop-blur-md overflow-y-auto hidden md:flex flex-col">
          <div className="p-4 space-y-5">
            {/* Context Header Card */}
            <div className="p-3.5 rounded-2xl bg-card/85 border border-border/80 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_8px_20px_-12px_rgba(15,23,42,0.08)] space-y-2 relative overflow-hidden">
              <div aria-hidden="true" className="pointer-events-none absolute top-0 inset-x-0 h-px bg-gradient-to-r from-primary/40 via-primary/15 to-transparent" />
              <div className="absolute top-0 right-0 w-24 h-24 bg-primary/5 rounded-full blur-xl pointer-events-none -mr-8 -mt-8" />
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground truncate max-w-[160px]">
                  <Building2 className="h-3.5 w-3.5 text-primary flex-shrink-0" />
                  <span className="truncate">{workspaceName}</span>
                </div>
                <span className="text-2xs font-mono font-semibold px-2 py-0.5 rounded-md bg-primary/10 text-primary border border-primary/20">
                  {userRole}
                </span>
              </div>
              <div className="flex items-center gap-1.5 text-2xs text-muted-foreground">
                <CheckCircle2 className="h-3 w-3 text-emerald-500 shrink-0" />
                <span className="truncate">Authoritative Control Plane</span>
              </div>
            </div>

            {/* Navigation Dropdown */}
            {renderNavLinks()}
          </div>
        </aside>

        {/* Content Viewport */}
        <main className="relative flex-1 overflow-y-auto p-3 sm:p-4 lg:p-5">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-6 inset-x-0 h-72 overflow-hidden -z-10"
          >
            <div className="absolute -top-24 left-1/4 w-[420px] h-[240px] rounded-full bg-primary/[0.05] blur-[90px]" />
            <div className="absolute -top-20 right-1/4 w-[360px] h-[220px] rounded-full bg-sky-500/[0.04] blur-[90px]" />
          </div>
          <div className="w-full max-w-none mx-auto">
            <motion.div
              key={location.pathname}
              variants={shouldReduceMotion ? undefined : workspacePageVariants}
              initial="initial"
              animate="enter"
              exit="exit"
              className="w-full"
            >
              <Outlet />
            </motion.div>
          </div>
        </main>
      </div>
    </div>
  )
}
