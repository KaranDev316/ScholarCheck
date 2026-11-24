import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'

import { HomePage } from '../src/pages/HomePage'
import { fullyFundedRecord, makeRecord } from './fixtures'

describe('HomePage', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '#home')
  })

  it('renders the Global Scholarship Finder hero and admits when nothing is published', () => {
    render(<HomePage records={[]} isDevelopment={false} />)

    expect(
      screen.getByRole('heading', {
        level: 1,
        name: /find scholarships for your global study journey/i,
      }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /explore scholarships/i })).toHaveAttribute(
      'href',
      '#explore',
    )
    expect(screen.getByText(/no published scholarships yet/i)).toBeInTheDocument()
    expect(screen.queryByText(/development preview/i)).not.toBeInTheDocument()
  })

  it('marks development preview records clearly and lists scholarship cards with View Details links', () => {
    render(<HomePage records={[makeRecord(), fullyFundedRecord]} isDevelopment />)

    expect(screen.getByText('Development preview')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: /example doctoral award/i })).toBeVisible()
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(2)
    expect(screen.getAllByText('CAD $20,000').length).toBeGreaterThan(0)
  })

  it('filters scholarships live using the sidebar checkboxes and Clear all button', async () => {
    const user = userEvent.setup()
    const australiaRecord = makeRecord({
      id: 'au-award',
      title: 'Australia Research Award',
      country: 'Australia',
      levels: ["Master's"],
    })
    render(<HomePage records={[makeRecord(), australiaRecord]} isDevelopment />)

    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(2)

    await user.click(screen.getByRole('checkbox', { name: /australia/i }))
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 3, name: /australia research award/i })).toBeVisible()

    await user.click(screen.getByRole('button', { name: /clear all/i }))
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(2)
  })

  it('sends a typed search to the explore view on submit', async () => {
    const user = userEvent.setup()
    render(<HomePage records={[makeRecord()]} isDevelopment />)

    await user.type(screen.getByLabelText('Search scholarships'), 'doctoral Canada')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    expect(window.location.hash).toBe('#explore?q=doctoral+Canada')
  })

  it('toggles How It Works and bookmark state', async () => {
    const user = userEvent.setup()
    render(<HomePage records={[makeRecord()]} isDevelopment />)

    await user.click(screen.getByRole('button', { name: /how it works/i }))
    expect(screen.getByText(/every listing links to the official provider page/i)).toBeVisible()

    const saveBtn = screen.getByRole('button', { name: /save example doctoral award/i })
    expect(saveBtn).toHaveAttribute('aria-pressed', 'false')
    await user.click(saveBtn)
    expect(
      screen.getByRole('button', { name: /remove example doctoral award from saved/i }),
    ).toHaveAttribute('aria-pressed', 'true')
  })
})
