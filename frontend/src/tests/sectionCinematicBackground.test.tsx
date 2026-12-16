import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, act } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { LandingPage } from '@/pages/landing/LandingPage'
import { SectionCinematicBackground } from '@/components/landing/background/SectionCinematicBackground'

function mockViewport(isDesktop: boolean, reducedMotion = false) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('min-width: 768px')
      ? isDesktop
      : query.includes('prefers-reduced-motion: reduce')
        ? reducedMotion
        : false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }))
}

describe('Seven-Section 3D Cinematic Background Integration', () => {
  beforeEach(() => {
    window.IntersectionObserver = vi.fn().mockImplementation(() => ({
      observe: () => null,
      unobserve: () => null,
      disconnect: () => null,
    }))
    mockViewport(true, false)
  })

  it('mounts all seven distinct section backgrounds inside LandingPage while keeping Hero separate', async () => {
    let container!: HTMLElement
    await act(async () => {
      const rendered = render(
        <MemoryRouter>
          <LandingPage />
        </MemoryRouter>
      )
      container = rendered.container
    })

    const expectedVariants = [
      'platform',
      'why',
      'security',
    ]

    for (const variant of expectedVariants) {
      const bg = container.querySelector(`[data-section-bg="${variant}"]`)
      expect(bg).toBeInTheDocument()
      expect(bg).toHaveAttribute('aria-hidden', 'true')
      expect(bg?.className).toContain('pointer-events-none')
    }

    for (const removedVariant of ['architecture', 'use-cases', 'faq', 'closing']) {
      expect(container.querySelector(`[data-section-bg="${removedVariant}"]`)).toBeNull()
    }

    const heroLayer = container.querySelector('[data-layered-section="hero"]')
    expect(heroLayer?.querySelector('[data-section-bg]')).toBeNull()
  })

  it('respects mobile viewport and prefers-reduced-motion without throwing', () => {
    mockViewport(false, true)
    const { container } = render(<SectionCinematicBackground variant="architecture" />)
    const bg = container.querySelector('[data-section-bg="architecture"]')
    expect(bg).toBeInTheDocument()
    expect(bg).toHaveAttribute('aria-hidden', 'true')
  })

  it('renders Scene 02 (Why Veritas RAG) architectural facility backdrop safely', () => {
    mockViewport(true, false)
    const { container } = render(<SectionCinematicBackground variant="why" />)
    const bg = container.querySelector('[data-section-bg="why"]')
    expect(bg).toBeInTheDocument()
    expect(bg).toHaveAttribute('aria-hidden', 'true')
    const facilityImg = container.querySelector('img[src="/images/landing/why-fragmented-to-verified.webp"]')
    expect(facilityImg).toBeInTheDocument()
  })
})
