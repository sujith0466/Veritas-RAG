import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { Navbar } from '@/components/landing/Navbar'
import { useAuthStore } from '@/stores/authStore'

function setScrollY(y: number) {
  Object.defineProperty(window, 'scrollY', {
    writable: true,
    configurable: true,
    value: y,
  })
}

function mockMatchMedia(reducedMotion = false) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('prefers-reduced-motion: reduce') ? reducedMotion : false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }))
}

describe('Landing Page Cinematic Navbar', () => {
  let rafQueue: FrameRequestCallback[] = []

  beforeEach(() => {
    rafQueue = []
    setScrollY(0)
    mockMatchMedia(false)
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      rafQueue.push(cb)
      return rafQueue.length
    })
    vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {})
    useAuthStore.setState({
      status: 'UNAUTHENTICATED',
      user: null,
    } as any)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  const flushRaf = async () => {
    await act(async () => {
      const callbacks = [...rafQueue]
      rafQueue = []
      callbacks.forEach((cb) => cb(performance.now()))
    })
  }

  it('renders three independent floating zones with four capsule links and authentic brand identity', () => {
    render(
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    )

    expect(screen.getByTestId('navbar-brand-zone')).toBeInTheDocument()
    const capsule = screen.getByTestId('navbar-crystal-capsule')
    expect(capsule).toBeInTheDocument()
    expect(capsule.className).toContain('rounded-full')
    expect(capsule.className).toContain('backdrop-blur-xl')
    expect(screen.getByTestId('navbar-profile-zone')).toBeInTheDocument()

    expect(screen.getByRole('link', { name: 'Platform' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Features' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Security' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Architecture' })).toBeInTheDocument()
  })

  it('renders floating circular UserMenu avatar on the right when authenticated without extra profile text', () => {
    useAuthStore.setState({
      status: 'AUTHENTICATED',
      user: {
        id: 'u-1',
        email: 'owner@veritas.ai',
        full_name: 'Sujith',
        role: 'OWNER',
      } as any,
    } as any)

    render(
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    )

    const profileZone = screen.getByTestId('navbar-profile-zone')
    expect(profileZone).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'User menu' }).length).toBeGreaterThanOrEqual(1)
    expect(profileZone).not.toHaveTextContent('owner@veritas.ai')
  })

  it('hides on downward scroll past threshold, ignores tiny jitter, and reveals on upward scroll', async () => {
    const { container } = render(
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    )

    const header = container.querySelector('header')!
    expect(header).toHaveAttribute('data-nav-visible', 'true')

    // Scroll down past threshold -> hides
    setScrollY(180)
    fireEvent.scroll(window)
    await flushRaf()
    expect(header).toHaveAttribute('data-nav-visible', 'false')

    // Tiny upward jitter (< 10px) -> remains hidden
    setScrollY(175)
    fireEvent.scroll(window)
    await flushRaf()
    expect(header).toHaveAttribute('data-nav-visible', 'false')

    // Genuine upward scroll (>= 10px) -> reveals
    setScrollY(120)
    fireEvent.scroll(window)
    await flushRaf()
    expect(header).toHaveAttribute('data-nav-visible', 'true')
  })

  it('reveals on keyboard focus even when hidden and supports reduced motion + mobile menu', async () => {
    mockMatchMedia(true)
    const { container } = render(
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    )

    const header = container.querySelector('header')!
    setScrollY(200)
    fireEvent.scroll(window)
    await flushRaf()
    expect(header).toHaveAttribute('data-nav-visible', 'false')

    // Keyboard focus inside navbar reveals it
    const homeLink = screen.getByRole('link', { name: /Veritas RAG Home/i })
    fireEvent.focus(homeLink)
    expect(header).toHaveAttribute('data-nav-visible', 'true')

    // Mobile toggle exposes all 4 links
    const toggleBtn = screen.getByRole('button', { name: 'Toggle menu' })
    fireEvent.click(toggleBtn)
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getAllByRole('link', { name: 'Architecture' }).length).toBe(2)
  })
})
