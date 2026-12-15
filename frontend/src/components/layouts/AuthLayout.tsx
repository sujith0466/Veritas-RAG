import { Outlet, useLocation } from 'react-router-dom'
import { AuthArchitecturalPipeline } from '../auth/AuthArchitecturalPipeline'
import { CinematicAuthBackground } from '../auth/CinematicAuthBackground'
import { motion } from 'framer-motion'
import { MarketingThemeProvider } from '@/providers/MarketingThemeProvider'

export function AuthLayout() {
  const { pathname } = useLocation()
  const isLoginOrRegister =
    pathname === '/auth/login' || pathname === '/auth/register'

  return (
    <MarketingThemeProvider>
      <div className="relative min-h-screen w-full flex flex-col items-center justify-center p-4 overflow-x-hidden">
        {isLoginOrRegister ? (
          <CinematicAuthBackground />
        ) : (
          /* Light-theme architectural pipeline background (isolated to light mode to preserve approved appearance) */
          <div className="dark:hidden">
            <AuthArchitecturalPipeline />
          </div>
        )}



        {/* Main Authentication Card */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1], delay: 0.1 }}
          className="w-full max-w-lg relative z-10"
        >
          <div
            className={
              isLoginOrRegister
                ? 'dark rounded-[24px] bg-white/[0.07] backdrop-blur-[8px] border border-teal-300/30 p-6 sm:p-10 shadow-[0_24px_64px_-16px_rgba(0,0,0,0.65),inset_0_1px_0_rgba(255,255,255,0.28),inset_0_0_28px_rgba(20,184,166,0.08)] ring-1 ring-white/20 relative overflow-hidden transition-all duration-500 hover:shadow-[0_28px_72px_-16px_rgba(0,0,0,0.75),inset_0_1px_0_rgba(255,255,255,0.34),inset_0_0_32px_rgba(16,185,129,0.12)] hover:border-emerald-300/45 text-foreground [--surface:192_45%_10%/0.55] [--surface-elevated:192_40%_14%/0.65] [--border:174_42%_52%/0.28] [--muted:192_35%_16%/0.55] [--muted-foreground:210_18%_78%]'
                : 'rounded-[24px] dark:rounded-2xl bg-surface/95 backdrop-blur-md border border-border/60 p-6 sm:p-10 shadow-[0_8px_40px_-12px_rgba(0,0,0,0.1)] ring-1 ring-black/[0.02] relative overflow-hidden transition-all duration-500 hover:shadow-[0_16px_60px_-15px_rgba(0,0,0,0.1)] hover:border-primary/20'
            }
          >
            {isLoginOrRegister && (
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 bg-gradient-to-br from-white/[0.12] via-transparent to-teal-400/[0.06]"
              />
            )}
            <div className="relative z-10">
              <Outlet />
            </div>
          </div>
        </motion.div>

        {/* Trust Indicators / Footer */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.3 }}
          className="relative z-10 mt-10 sm:mt-12 flex flex-col items-center gap-5"
        >
          <div className="flex flex-wrap justify-center gap-2.5 sm:gap-3 max-w-2xl px-4">
            {['Enterprise Ready', 'Secure Authentication', 'Multi-Tenant', 'Explainable AI', 'Production Ready'].map((badge) => (
              <span
                key={badge}
                className={
                  isLoginOrRegister
                    ? 'h-8 inline-flex items-center px-3.5 rounded-full bg-[#071c22]/65 backdrop-blur-sm border border-teal-400/30 text-xs font-medium tracking-wide text-teal-100/95 shadow-[0_4px_16px_rgba(0,0,0,0.35),inset_0_1px_0_rgba(255,255,255,0.12)]'
                    : 'px-3 py-1.5 rounded-full bg-surface-elevated/50 border border-border/50 text-xs font-medium text-muted-foreground backdrop-blur-sm'
                }
              >
                {badge}
              </span>
            ))}
          </div>
          <p
            className={
              isLoginOrRegister
                ? 'text-[13px] font-medium text-slate-200/90 tracking-wide drop-shadow-[0_1px_4px_rgba(0,0,0,0.65)]'
                : 'text-xs text-muted-foreground/60'
            }
          >
            © {new Date().getFullYear()} Veritas RAG. All rights reserved.
          </p>
        </motion.div>
      </div>
    </MarketingThemeProvider>
  )
}
