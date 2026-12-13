import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Shield } from 'lucide-react'
import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { FadeUp } from '@/components/motion/FadeUp'
import { Stagger } from '@/components/motion/Stagger'
import { cn } from '@/utils/cn'

export function Footer() {
  const shouldReduceMotion = useReducedMotion()
  const cleanupRef = useRef<(() => void) | null>(null)
  const clickTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [clickedHref, setClickedHref] = useState<string | null>(null)

  useEffect(() => {
    return () => {
      cleanupRef.current?.()
      if (clickTimerRef.current !== null) {
        clearTimeout(clickTimerRef.current)
      }
    }
  }, [])

  const handleFooterLinkClick = (href: string) => {
    if (clickTimerRef.current !== null) {
      clearTimeout(clickTimerRef.current)
    }
    setClickedHref(href)
    clickTimerRef.current = setTimeout(() => {
      setClickedHref(null)
      clickTimerRef.current = null
    }, 420)
  }

  const handleBackToTop = () => {
    cleanupRef.current?.()

    if (window.location.hash) {
      window.history.pushState(null, '', `${window.location.pathname}${window.location.search}`)
    }

    const heroEl = document.querySelector('[data-layered-section="hero"]') as HTMLElement | null
    const stackEl = heroEl?.parentElement
    const heroTop = stackEl
      ? Math.max(0, Math.round(stackEl.getBoundingClientRect().top + window.scrollY))
      : 0

    if (shouldReduceMotion) {
      window.scrollTo({ top: heroTop, left: 0, behavior: 'auto' })
      return
    }

    window.scrollTo({
      top: heroTop,
      left: 0,
      behavior: 'smooth',
    })

    // One-shot, user-input-cancellable verification in case sticky unpinning or
    // browser scroll-anchoring stalls smooth scroll before reaching the Hero start.
    let fallbackTimer: ReturnType<typeof setTimeout> | undefined
    const cleanup = () => {
      if (fallbackTimer !== undefined) {
        clearTimeout(fallbackTimer)
        fallbackTimer = undefined
      }
      window.removeEventListener('scrollend', onScrollEnd)
      window.removeEventListener('wheel', cleanup)
      window.removeEventListener('touchstart', cleanup)
      window.removeEventListener('pointerdown', cleanup)
      window.removeEventListener('keydown', cleanup)
      cleanupRef.current = null
    }

    const onScrollEnd = () => {
      if (Math.abs(window.scrollY - heroTop) > 4) {
        window.scrollTo({ top: heroTop, left: 0, behavior: 'auto' })
      }
      cleanup()
    }

    cleanupRef.current = cleanup
    window.addEventListener('scrollend', onScrollEnd, { once: true })
    window.addEventListener('wheel', cleanup, { passive: true, once: true })
    window.addEventListener('touchstart', cleanup, { passive: true, once: true })
    window.addEventListener('pointerdown', cleanup, { passive: true, once: true })
    window.addEventListener('keydown', cleanup, { passive: true, once: true })
    fallbackTimer = setTimeout(onScrollEnd, 1600)
  }
  const footerSections = [
    {
      title: 'Platform',
      links: [
        { label: 'Knowledge Intelligence', href: '/platform/knowledge-intelligence', icon: 'brain' },
        { label: 'Hybrid Retrieval', href: '/platform/hybrid-retrieval', icon: 'search' },
        { label: 'Reliability Engine', href: '/platform/reliability-engine', icon: 'pulse' },
        { label: 'Enterprise Security', href: '/platform/security', icon: 'lock' },
      ],
    },
    {
      title: 'Solutions',
      links: [
        { label: 'Financial Services', href: '/solutions/financial-services', icon: 'chart' },
        { label: 'Healthcare', href: '/solutions/healthcare', icon: 'health' },
        { label: 'Legal Tech', href: '/solutions/legal-tech', icon: 'scale' },
        { label: 'Customer Support', href: '/solutions/customer-support', icon: 'message' },
      ],
    },
    {
      title: 'Resources',
      links: [
        { label: 'Documentation', href: '/resources/documentation', icon: 'book' },
        { label: 'API Reference', href: '/resources/api-reference', icon: 'code' },
        { label: 'Blog', href: '/resources/blog', icon: 'pen' },
        { label: 'Case Studies', href: '/resources/case-studies', icon: 'layers' },
      ],
    },
    {
      title: 'Company',
      links: [
        { label: 'About Us', href: '/about', icon: 'building' },
        { label: 'Careers', href: '/careers', icon: 'compass' },
        { label: 'Contact', href: '/contact', icon: 'mail' },
        { label: 'Privacy Policy', href: '/privacy', icon: 'privacy' },
      ],
    },
  ] as const

  const renderLinkIcon = (icon: string, isClicked: boolean) => {
    const base = cn(
      'w-3.5 h-3.5 shrink-0 transition-transform duration-200 ease-out motion-reduce:transition-none motion-reduce:transform-none',
      isClicked
        ? cn(
            'text-teal-600 dark:text-teal-400',
            !shouldReduceMotion && 'scale-125'
          )
        : 'text-muted-foreground/75 group-hover:text-primary group-hover:translate-x-0.5 group-hover:scale-110'
    )
    switch (icon) {
      case 'brain':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <circle cx="8" cy="4" r="1.5" stroke="currentColor" strokeWidth="1.25" />
            <circle cx="4.5" cy="11" r="1.5" stroke="currentColor" strokeWidth="1.25" />
            <circle cx="11.5" cy="11" r="1.5" stroke="currentColor" strokeWidth="1.25" />
            <path d="M7.2 5.3L5.3 9.7M8.8 5.3L10.7 9.7M6 11h4" stroke="currentColor" strokeWidth="1.15" />
          </svg>
        )
      case 'search':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <circle cx="7" cy="7" r="4" stroke="currentColor" strokeWidth="1.25" />
            <path d="M10 10l3.2 3.2" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        )
      case 'pulse':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M2 8.5h2.5l1.8-4 2.6 7 1.8-3H14" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )
      case 'lock':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <rect x="3.5" y="7" width="9" height="6.5" rx="1.5" stroke="currentColor" strokeWidth="1.25" />
            <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" stroke="currentColor" strokeWidth="1.25" />
          </svg>
        )
      case 'chart':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M3 12.5h10M4.5 10V7.5M8 10V4.5M11.5 10V6" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        )
      case 'health':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <rect x="2.5" y="2.5" width="11" height="11" rx="2.5" stroke="currentColor" strokeWidth="1.25" />
            <path d="M8 5.2v5.6M5.2 8h5.6" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        )
      case 'scale':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M8 3v10M4.5 5h7M5 13h6" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
            <path d="M3.5 9.5L4.5 5l1 4.5a1 1 0 0 1-2 0ZM10.5 9.5L11.5 5l1 4.5a1 1 0 0 1-2 0Z" stroke="currentColor" strokeWidth="1.1" />
          </svg>
        )
      case 'message':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M3 4.2A1.7 1.7 0 0 1 4.7 2.5h6.6A1.7 1.7 0 0 1 13 4.2v5.1a1.7 1.7 0 0 1-1.7 1.7H6.8L4 13.3V11h-.3A1.7 1.7 0 0 1 2 9.3V4.2Z" stroke="currentColor" strokeWidth="1.2" />
          </svg>
        )
      case 'book':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M2.5 4c2-.8 4-.4 5.5.8 1.5-1.2 3.5-1.6 5.5-.8v8.5c-2-.8-4-.4-5.5.8-1.5-1.2-3.5-1.6-5.5-.8V4Z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
            <path d="M8 4.8v8.5" stroke="currentColor" strokeWidth="1.1" />
          </svg>
        )
      case 'code':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M5.5 4.8L2.5 8l3 3.2M10.5 4.8L13.5 8l-3 3.2" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )
      case 'pen':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M10.8 2.7l2.5 2.5-7.2 7.2H3.6V9.9l7.2-7.2Z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
          </svg>
        )
      case 'layers':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M8 2.5L13.5 5.5 8 8.5 2.5 5.5 8 2.5Z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
            <path d="M2.5 8.5L8 11.5l5.5-3M2.5 11.2L8 14.2l5.5-3" stroke="currentColor" strokeWidth="1.15" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )
      case 'building':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <rect x="3.5" y="2.5" width="9" height="11" rx="1" stroke="currentColor" strokeWidth="1.2" />
            <path d="M6 5.5h1M9 5.5h1M6 8.5h1M9 8.5h1M7 13.5v-2h2v2" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          </svg>
        )
      case 'compass':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <circle cx="8" cy="8" r="5.5" stroke="currentColor" strokeWidth="1.2" />
            <path d="M10.2 5.8L8.8 8.8l-3 1.4 1.4-3 3-1.4Z" stroke="currentColor" strokeWidth="1.15" strokeLinejoin="round" />
          </svg>
        )
      case 'mail':
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <rect x="2.2" y="3.5" width="11.6" height="9" rx="1.5" stroke="currentColor" strokeWidth="1.2" />
            <path d="M2.8 4.4L8 8.4l5.2-4" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )
      default:
        return (
          <svg viewBox="0 0 16 16" fill="none" className={base} aria-hidden="true">
            <path d="M8 2.2l5 2v3.6c0 3.2-2.1 5.3-5 6-2.9-.7-5-2.8-5-6V4.2l5-2Z" stroke="currentColor" strokeWidth="1.2" />
            <path d="M6 8l1.4 1.4L10.3 6.5" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )
    }
  }

  return (
    <footer className="bg-transparent relative z-10 pt-5 md:pt-6 pb-8">
      <div className="container mx-auto px-4 md:px-8 max-w-7xl">
        <Stagger className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-8 lg:gap-12 mb-5" staggerDelay={0.1}>
          {/* Brand Column */}
          <FadeUp className="col-span-2 lg:col-span-1 flex flex-col items-start" yOffset={20}>
            <Link to="/" className="flex items-center space-x-2.5 outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-md mb-6">
              <div className="w-8 h-8 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
                <Shield className="w-5 h-5" />
              </div>
              <span className="font-semibold text-lg tracking-tight text-foreground">Veritas RAG</span>
            </Link>
            <p className="text-sm text-muted-foreground leading-relaxed mb-6">
              Enterprise Knowledge Reliability Platform. Build trustworthy AI applications with secure retrieval and hallucination-resistant generation.
            </p>
          </FadeUp>

          {/* Link Columns */}
          {footerSections.map((section) => (
            <FadeUp key={section.title} className="flex flex-col space-y-4" yOffset={20}>
              <h4 className="font-medium text-foreground tracking-tight">{section.title}</h4>
              <ul className="flex flex-col space-y-3">
                {section.links.map((link) => (
                  <li key={link.label}>
                    <Link
                      to={link.href}
                      onClick={() => handleFooterLinkClick(link.href)}
                      className="group inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-primary transition-colors outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
                    >
                      <span className="relative inline-flex items-center justify-center">
                        {renderLinkIcon(link.icon, clickedHref === link.href)}
                        {clickedHref === link.href && !shouldReduceMotion && (
                          <motion.svg
                            key={`spark-${link.href}`}
                            viewBox="0 0 20 20"
                            fill="none"
                            aria-hidden="true"
                            initial={{ opacity: 0.9, scale: 0.6 }}
                            animate={{ opacity: 0, scale: 1.5 }}
                            transition={{ duration: 0.4, ease: 'easeOut' }}
                            className="pointer-events-none absolute -inset-1 text-teal-500 dark:text-teal-400"
                          >
                            <path
                              d="M10 1.5V4M10 16v2.5M1.5 10H4M16 10h2.5M4 4l1.8 1.8M14.2 14.2L16 16M16 4l-1.8 1.8M5.8 14.2L4 16"
                              stroke="currentColor"
                              strokeWidth="1.4"
                              strokeLinecap="round"
                            />
                          </motion.svg>
                        )}
                      </span>
                      <span>{link.label}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </FadeUp>
          ))}
        </Stagger>

        {/* Bottom Bar */}
        <FadeUp delay={0.3} yOffset={10}>
          <div className="flex flex-col md:flex-row items-center justify-between pt-4 border-t border-border/40 gap-4">
            <p className="text-sm text-muted-foreground">
              © {new Date().getFullYear()} Veritas RAG, Inc. All rights reserved.
            </p>
            <div className="flex items-center gap-6">
              <Link to="/terms" className="text-sm text-muted-foreground hover:text-foreground transition-colors">Terms</Link>
              <Link to="/privacy" className="text-sm text-muted-foreground hover:text-foreground transition-colors">Privacy</Link>
              <Link to="/security" className="text-sm text-muted-foreground hover:text-foreground transition-colors">Security</Link>
              <motion.button
                type="button"
                onClick={handleBackToTop}
                aria-label="Back to top"
                title="Back to top"
                initial={shouldReduceMotion ? false : { opacity: 0, scale: 0.9 }}
                whileInView={{ opacity: 1, scale: 1 }}
                viewport={{ once: true }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.35, ease: 'easeOut' }}
                whileHover={shouldReduceMotion ? undefined : { y: -2 }}
                whileTap={shouldReduceMotion ? undefined : { scale: 0.95 }}
                className="group ml-3 inline-flex h-11 w-11 items-center justify-center rounded-full border border-border/60 bg-surface/80 text-muted-foreground transition-colors duration-200 hover:border-primary/50 hover:bg-primary/10 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <ArrowUp className="h-[18px] w-[18px] transition-transform duration-200 group-hover:-translate-y-0.5" />
              </motion.button>
            </div>
          </div>
        </FadeUp>
      </div>
    </footer>
  )
}
