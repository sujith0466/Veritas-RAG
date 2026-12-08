import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

describe('ReactMarkdown XSS sanitization', () => {
  it('neutralizes raw script tags, onerror handlers, and javascript: links', () => {
    const maliciousMarkdown = [
      'Normal answer text.',
      '<script>window.__xss = true</script>',
      '<img src="x" onerror="alert(1)" />',
      '[Click me](javascript:alert(1))',
    ].join('\n\n')

    const { container } = render(
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{maliciousMarkdown}</ReactMarkdown>
    )

    expect(screen.getByText(/normal answer text/i)).toBeInTheDocument()
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    const link = screen.getByText('Click me').closest('a')
    expect(link?.getAttribute('href') || '').not.toContain('javascript:')
  })
})
