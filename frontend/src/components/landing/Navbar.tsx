import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion'
import { Menu, X, LogOut } from 'lucide-react'
import { cn } from '@/utils/cn'
import { Button } from '@/components/common/Button'
import { MagneticButton } from '@/components/motion/MagneticButton'
import { useAuthStore } from '@/stores/authStore'
import { UserMenu } from '@/components/navigation/UserMenu'
import { storage, STORAGE_KEYS } from '@/utils/storage'
import { getLayeredAnchorTop } from '@/pages/landing/components/LayeredSection'

const NAVBAR_OFFSET = 80
const NAV_SECTION_IDS = ['platform', 'features', 'security', 'architecture'] as const
const POST_ARCHITECTURE_ID = 'enterprise-teams'
const SCROLL_DIRECTION_THRESHOLD = 10
const HIDE_AFTER_SCROLL_Y = 96
const CINEMATIC_EASE = [0.22, 1, 0.36, 1] as const

export function Navbar() {
  const [scrolled, setScrolled] = useState(false)
  const [isNavVisible, setIsNavVisible] = useState(true)
  const [isFocusWithin, setIsFocusWithin] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [hoveredLink, setHoveredLink] = useState<string | null>(null)
  const [activeSection, setActiveSection] = useState<string>('')
  const [hasSessionHint] = useState(() => storage.get<boolean>(STORAGE_KEYS.SESSION_HINT, false))
  const shouldReduceMotion = useReducedMotion()

  const lastScrollYRef = useRef(0)
  const hasEnteredRef = useRef(false)
  const mobileMenuOpenRef = useRef(mobileMenuOpen)
  const isFocusWithinRef = useRef(isFocusWithin)
  mobileMenuOpenRef.current = mobileMenuOpen
  isFocusWithinRef.current = isFocusWithin
  const sectionAnchorsRef = useRef<{
    postArchTop: number | null
    sections: Array<{ id: string; top: number }>
  }>({ postArchTop: null, sections: [] })

  const status = useAuthStore((s) => s.status)
  const isAuthenticated = status === 'AUTHENTICATED'
  const isResolvingAuth = status === 'LOADING'
  const logout = useAuthStore((s) => s.clearAuth)

  const navigate = useNavigate()
  const location = useLocation()

  const refreshSectionAnchors = useCallback(() => {
    if (location.pathname !== '/') {
      sectionAnchorsRef.current = { postArchTop: null, sections: [] }
      return
    }

    const postArchEl = document.getElementById(POST_ARCHITECTURE_ID)
    const postArchTop = postArchEl ? getLayeredAnchorTop(postArchEl) : null
    const sections: Array<{ id: string; top: number }> = []
    for (let i = NAV_SECTION_IDS.length - 1; i >= 0; i -= 1) {
      const id = NAV_SECTION_IDS[i]
      const el = document.getElementById(id)
      if (el) {
        sections.push({ id, top: getLayeredAnchorTop(el) })
      }
    }
    sectionAnchorsRef.current = { postArchTop, sections }
  }, [location.pathname])

  const resolveActiveSection = useCallback((): string => {
    if (location.pathname !== '/') return ''

    if (
      (sectionAnchorsRef.current.sections.length === 0 &&
        sectionAnchorsRef.current.postArchTop === null) ||
      sectionAnchorsRef.current.postArchTop === 0
    ) {
      refreshSectionAnchors()
    }

    const scrollPos = window.scrollY + NAVBAR_OFFSET + 48
    const { postArchTop, sections } = sectionAnchorsRef.current
    if (postArchTop !== null && scrollPos >= postArchTop) {
      return ''
    }

    for (let i = 0; i < sections.length; i += 1) {
      if (scrollPos >= sections[i].top) {
        return sections[i].id
      }
    }

    return ''
  }, [location.pathname, refreshSectionAnchors])

  useEffect(() => {
    hasEnteredRef.current = true
  }, [])

  useEffect(() => {
    let rafId = 0
    let resizeRafId = 0
    lastScrollYRef.current = window.scrollY
    refreshSectionAnchors()

    const updateNavState = () => {
      rafId = 0
      const currentY = window.scrollY
      const nextScrolled = currentY > 70
      setScrolled((prev) => (prev === nextScrolled ? prev : nextScrolled))

      if (currentY <= 48 || mobileMenuOpenRef.current || isFocusWithinRef.current) {
        setIsNavVisible((prev) => (prev ? prev : true))
        lastScrollYRef.current = currentY
      } else {
        const delta = currentY - lastScrollYRef.current
        if (Math.abs(delta) >= SCROLL_DIRECTION_THRESHOLD) {
          if (delta > 0 && currentY > HIDE_AFTER_SCROLL_Y) {
            setIsNavVisible((prev) => (prev ? false : prev))
          } else if (delta < 0) {
            setIsNavVisible((prev) => (prev ? prev : true))
          }
          lastScrollYRef.current = currentY
        }
      }

      const nextActive = resolveActiveSection()
      setActiveSection((prev) => (prev === nextActive ? prev : nextActive))
    }

    const onScroll = () => {
      if (rafId) return
      rafId = window.requestAnimationFrame(updateNavState)
    }

    const onResize = () => {
      if (resizeRafId) return
      resizeRafId = window.requestAnimationFrame(() => {
        resizeRafId = 0
        refreshSectionAnchors()
        updateNavState()
      })
    }

    let resizeObserver: ResizeObserver | undefined
    const stackEl = document.querySelector('[data-landing-stack="true"]')
    if (stackEl && typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(onResize)
      resizeObserver.observe(stackEl)
    }

    updateNavState()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onResize, { passive: true })

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      if (resizeRafId) window.cancelAnimationFrame(resizeRafId)
      resizeObserver?.disconnect()
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onResize)
    }
  }, [resolveActiveSection, refreshSectionAnchors])

  const handleLaunch = () => {
    if (isAuthenticated) {
      navigate('/dashboard')
    } else {
      navigate('/auth/login')
    }
  }

  const handleScrollTo = (e: React.MouseEvent<HTMLAnchorElement>, id: string) => {
    e.preventDefault()
    setMobileMenuOpen(false)
    if (location.pathname !== '/') {
      navigate(id ? `/#${id}` : '/')
      return
    }

    if (id === '') {
      if (window.location.hash) {
        window.history.pushState(null, '', '/')
      }
      setActiveSection('')
      window.scrollTo({ top: 0, behavior: 'smooth' })
      return
    }

    const el = document.getElementById(id)
    if (el) {
      if (window.location.hash !== `#${id}`) {
        window.history.pushState(null, '', `#${id}`)
      }
      const targetTop = Math.max(0, getLayeredAnchorTop(el) - NAVBAR_OFFSET)
      setActiveSection(id)
      window.scrollTo({ top: targetTop, behavior: 'smooth' })
    }
  }

  const navLinks = [
    { label: 'Platform', href: 'platform' },
    { label: 'Features', href: 'features' },
    { label: 'Security', href: 'security' },
    { label: 'Architecture', href: 'architecture' },
  ]

  const effectiveVisible = isNavVisible || mobileMenuOpen || isFocusWithin
  const isInitialEntrance = !hasEnteredRef.current

  const zoneAnimate = (hiddenY: number, hiddenScale: number, delay: number) => {
    if (shouldReduceMotion) {
      return {
        initial: { opacity: 0 },
        animate: { opacity: effectiveVisible ? 1 : 0 },
        transition: { duration: 0.12 },
      }
    }
    return {
      initial: { opacity: 0, y: -14, scale: hiddenScale },
      animate: effectiveVisible
        ? { opacity: 1, y: 0, scale: 1 }
        : { opacity: 0, y: hiddenY, scale: hiddenScale },
      transition: {
        duration: effectiveVisible ? 0.52 : 0.32,
        delay: effectiveVisible && isInitialEntrance ? delay : 0,
        ease: CINEMATIC_EASE,
      },
    }
  }

  const brandMotion = zoneAnimate(-20, 0.96, 0.04)
  const navMotion = zoneAnimate(-24, 0.97, 0.1)
  const profileMotion = zoneAnimate(-20, 0.95, 0.16)

  return (
    <header
      data-scrolled={scrolled ? 'true' : 'false'}
      data-nav-visible={effectiveVisible ? 'true' : 'false'}
      onFocusCapture={() => setIsFocusWithin(true)}
      onBlurCapture={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
          setIsFocusWithin(false)
        }
      }}
      className={cn(
        'fixed top-0 inset-x-0 z-50 pointer-events-none transition-[padding] duration-300',
        scrolled ? 'py-3' : 'py-5'
      )}
    >
      <div className="container mx-auto px-4 md:px-8 max-w-7xl flex items-center justify-between gap-3">
        {/* Zone 1: Left Floating Brand (Natural Logo + Wordmark, No Circle) */}
        <motion.div
          data-testid="navbar-brand-zone"
          initial={brandMotion.initial}
          animate={brandMotion.animate}
          transition={brandMotion.transition}
          whileHover={shouldReduceMotion ? undefined : { y: -1, scale: 1.015 }}
          className={cn(effectiveVisible ? 'pointer-events-auto' : 'pointer-events-none')}
        >
          <a
            href="#"
            onClick={(e) => handleScrollTo(e, '')}
            className="flex items-center space-x-2.5 group outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-xl px-2 py-1.5 transition-colors"
            aria-label="Veritas RAG Home"
          >
            <div className="relative w-8 h-8 shrink-0 flex items-center justify-center group-hover:scale-105 transition-transform duration-200">
              <img
                src="/veritas-rag-icon-light.png"
                alt="Veritas RAG"
                width={32}
                height={32}
                className="w-8 h-8 object-contain dark:hidden"
                decoding="async"
              />
              <img
                src="/veritas-rag-icon-dark.png"
                alt="Veritas RAG"
                width={32}
                height={32}
                className="w-8 h-8 object-contain hidden dark:block"
                decoding="async"
              />
            </div>
            <span className="font-bold text-xl tracking-tight text-foreground group-hover:text-primary transition-colors">
              Veritas <span className="font-light text-muted-foreground">RAG</span>
            </span>
          </a>
        </motion.div>

        {/* Zone 2: Center Crystal Liquid Navigation Capsule */}
        <motion.nav
          aria-label="Primary Landing Navigation"
          data-testid="navbar-crystal-capsule"
          initial={navMotion.initial}
          animate={navMotion.animate}
          transition={navMotion.transition}
          onMouseLeave={() => setHoveredLink(null)}
          className={cn(
            'hidden md:flex relative items-center space-x-1 px-2 py-1.5 rounded-full',
            'bg-background/55 dark:bg-surface/45 backdrop-blur-xl',
            'border border-white/35 dark:border-white/12',
            'shadow-[0_8px_32px_rgba(15,23,42,0.10),inset_0_1px_0_rgba(255,255,255,0.55)]',
            'dark:shadow-[0_10px_36px_rgba(0,0,0,0.42),inset_0_1px_0_rgba(255,255,255,0.16)]',
            effectiveVisible ? 'pointer-events-auto' : 'pointer-events-none'
          )}
        >
          {/* Subtle Crystal Top Specular Reflection */}
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-5 top-0 h-px bg-gradient-to-r from-transparent via-white/70 dark:via-white/30 to-transparent"
          />

          {navLinks.map((link) => {
            const isActive = activeSection === link.href
            return (
              <a
                key={link.label}
                href={`#${link.href}`}
                onClick={(e) => handleScrollTo(e, link.href)}
                onMouseEnter={() => setHoveredLink(link.label)}
                aria-current={isActive ? 'location' : undefined}
                className={cn(
                  'relative px-4 py-2 text-sm font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-full',
                  isActive ? 'text-foreground' : 'text-muted-foreground hover:text-foreground'
                )}
              >
                <span className="relative z-10">{link.label}</span>
                {hoveredLink === link.label && (
                  <motion.div
                    layoutId={shouldReduceMotion ? undefined : 'navbar-hover'}
                    className="absolute inset-0 rounded-full -z-0 bg-white/55 dark:bg-white/10 border border-white/50 dark:border-white/15 shadow-[0_2px_10px_rgba(15,23,42,0.06),inset_0_1px_0_rgba(255,255,255,0.6)] dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.14)]"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={shouldReduceMotion ? { duration: 0.08 } : { type: 'spring', stiffness: 420, damping: 32 }}
                  />
                )}
                {isActive && hoveredLink !== link.label && (
                  <motion.div
                    layoutId={shouldReduceMotion ? undefined : 'navbar-active'}
                    className="absolute inset-0 rounded-full -z-0 bg-white/70 dark:bg-white/14 border border-white/60 dark:border-white/20 shadow-[0_2px_12px_rgba(15,23,42,0.08),inset_0_1px_0_rgba(255,255,255,0.7)] dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.18)]"
                    transition={shouldReduceMotion ? { duration: 0.08 } : { type: 'spring', stiffness: 420, damping: 32 }}
                  />
                )}
              </a>
            )
          })}
        </motion.nav>

        {/* Zone 3: Right Floating Profile / Action */}
        <motion.div
          data-testid="navbar-profile-zone"
          initial={profileMotion.initial}
          animate={profileMotion.animate}
          transition={profileMotion.transition}
          whileHover={shouldReduceMotion ? undefined : { y: -1, scale: 1.03 }}
          className={cn(
            'hidden md:flex items-center',
            effectiveVisible ? 'pointer-events-auto' : 'pointer-events-none'
          )}
        >
          {isResolvingAuth ? (
            hasSessionHint ? (
              <div className="h-10 w-10 rounded-full bg-background/55 dark:bg-surface/45 backdrop-blur-xl animate-pulse border border-white/30 dark:border-white/15" />
            ) : (
              <div className="h-10 w-36 rounded-full bg-background/55 dark:bg-surface/45 backdrop-blur-xl animate-pulse border border-white/30 dark:border-white/15" />
            )
          ) : !isAuthenticated ? (
            <MagneticButton
              variant="primary"
              onClick={handleLaunch}
              className="text-sm font-semibold h-10 px-6 rounded-full shadow-[0_6px_24px_hsl(var(--primary)/0.28)]"
            >
              Launch Workspace
            </MagneticButton>
          ) : (
            <div className="rounded-full p-0.5 bg-background/55 dark:bg-surface/45 backdrop-blur-xl border border-white/35 dark:border-white/15 shadow-[0_6px_24px_rgba(15,23,42,0.10),inset_0_1px_0_rgba(255,255,255,0.5)] dark:shadow-[0_8px_28px_rgba(0,0,0,0.40),inset_0_1px_0_rgba(255,255,255,0.15)]">
              <UserMenu />
            </div>
          )}
        </motion.div>

        {/* Mobile Controls (Profile Avatar if authenticated + Glass Menu Toggle) */}
        <motion.div
          initial={profileMotion.initial}
          animate={profileMotion.animate}
          transition={profileMotion.transition}
          className={cn(
            'md:hidden flex items-center space-x-2.5',
            effectiveVisible ? 'pointer-events-auto' : 'pointer-events-none'
          )}
        >
          {isAuthenticated && (
            <div className="rounded-full p-0.5 bg-background/55 dark:bg-surface/45 backdrop-blur-xl border border-white/35 dark:border-white/15 shadow-[0_4px_16px_rgba(15,23,42,0.10)]">
              <UserMenu />
            </div>
          )}
          <button
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="p-2 rounded-full bg-background/55 dark:bg-surface/45 backdrop-blur-xl border border-white/35 dark:border-white/15 text-foreground outline-none focus-visible:ring-2 focus-visible:ring-primary shadow-[0_4px_16px_rgba(15,23,42,0.08)]"
            aria-label="Toggle menu"
            aria-expanded={mobileMenuOpen}
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </motion.div>
      </div>

      {/* Mobile Menu */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <motion.div
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -8, scale: 0.98 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -8, scale: 0.98 }}
            transition={{ duration: shouldReduceMotion ? 0.1 : 0.2, ease: CINEMATIC_EASE }}
            className="md:hidden pointer-events-auto mx-4 mt-2 rounded-2xl bg-background/90 dark:bg-surface/90 backdrop-blur-xl border border-white/30 dark:border-white/15 shadow-xl overflow-hidden"
          >
            <div className="px-4 py-5 flex flex-col space-y-3">
              {navLinks.map((link, i) => (
                <motion.a
                  key={link.label}
                  href={`#${link.href}`}
                  onClick={(e) => handleScrollTo(e, link.href)}
                  aria-current={activeSection === link.href ? 'location' : undefined}
                  initial={shouldReduceMotion ? { opacity: 1 } : { opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: shouldReduceMotion ? 0 : i * 0.04 }}
                  className={cn(
                    'text-base font-medium px-3 py-2 rounded-xl transition-colors',
                    activeSection === link.href
                      ? 'bg-primary/10 text-primary'
                      : 'text-muted-foreground hover:text-foreground hover:bg-muted/50'
                  )}
                >
                  {link.label}
                </motion.a>
              ))}
              <div className="h-px bg-border/50 my-1" />

              {isAuthenticated ? (
                <Button variant="ghost" onClick={() => { setMobileMenuOpen(false); logout(); }} className="justify-start text-danger hover:text-danger hover:bg-danger/10">
                  <LogOut className="w-4 h-4 mr-2" />
                  Log out
                </Button>
              ) : (
                <Button onClick={() => { setMobileMenuOpen(false); handleLaunch(); }} className="justify-start bg-primary text-primary-foreground rounded-xl">
                  Launch Workspace
                </Button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  )
}
