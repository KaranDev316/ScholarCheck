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
    expect(screen.queryByRole('link', { name: /explore scholarships/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /how it works/i })).not.toBeInTheDocument()
    expect(screen.getByText(/no published scholarships yet/i)).toBeInTheDocument()
    expect(screen.queryByText(/development preview/i)).not.toBeInTheDocument()
  })

  it('marks development preview records clearly and lists scholarship cards with View Details links', () => {
    render(<HomePage records={[makeRecord(), fullyFundedRecord]} isDevelopment />)

    expect(screen.getAllByText('Development preview').length).toBeGreaterThan(0)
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

    const australiaCheckbox = screen.getByRole('checkbox', { name: /australia/i })
    await user.click(australiaCheckbox)
    expect(australiaCheckbox.closest('label')).toHaveClass('is-selected')
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 3, name: /australia research award/i })).toBeVisible()
    expect(screen.getByRole('button', { name: /apply filters \(1\)/i })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /clear all/i }))
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(2)
    expect(screen.getByRole('button', { name: /apply filters \(2\)/i })).toBeInTheDocument()
  })

  it('filters scholarships live when typing in the search bar', async () => {
    const user = userEvent.setup()
    const australiaRecord = makeRecord({
      id: 'au-award',
      title: 'Australia Research Award',
      country: 'Australia',
    })
    render(<HomePage records={[makeRecord(), australiaRecord]} isDevelopment />)

    await user.type(screen.getByLabelText('Search scholarships'), 'Australia')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 3, name: /australia research award/i })).toBeVisible()
  })

  it('hides bookmark buttons on public unauthenticated cards', () => {
    render(<HomePage records={[makeRecord()]} isDevelopment />)

    expect(screen.queryByRole('button', { name: /save example doctoral award/i })).toBeNull()
  })
})

describe('HomePage link state', () => {
  const australiaRecord = makeRecord({
    id: 'au-award',
    title: 'Australia Research Award',
    country: 'Australia',
    levels: ["Master's"],
  })

  beforeEach(() => {
    window.history.replaceState(null, '', '#home')
  })

  it('writes the search and filters into the link', async () => {
    const user = userEvent.setup()
    render(<HomePage records={[makeRecord(), australiaRecord]} isDevelopment />)

    await user.click(screen.getByRole('checkbox', { name: /australia/i }))
    await user.type(screen.getByLabelText('Search scholarships'), 'research')

    const params = new URLSearchParams(window.location.hash.split('?')[1])
    expect(window.location.hash.startsWith('#home?')).toBe(true)
    expect(params.getAll('country')).toEqual(['Australia'])
    expect(params.get('q')).toBe('research')

    await user.click(screen.getByRole('button', { name: /clear all/i }))
    expect(window.location.hash).toBe('#home')
  })

  it('restores filters from a link, as after pressing Back', () => {
    window.history.replaceState(null, '', '#home?country=Australia&sort=title')
    render(<HomePage records={[makeRecord(), australiaRecord]} isDevelopment />)

    expect(screen.getByRole('checkbox', { name: /australia/i })).toBeChecked()
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
  })

  it('accepts the legacy country key and drops values it cannot show', () => {
    window.history.replaceState(null, '', '#explore?c=Australia&level=Wizardry&funding=Lots')
    render(<HomePage records={[makeRecord(), australiaRecord]} isDevelopment />)

    expect(screen.getByRole('checkbox', { name: /australia/i })).toBeChecked()
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
    expect(window.location.hash).toBe('#explore?country=Australia')
  })
})

describe('HomePage link changes while open', () => {
  it('applies filters from a link opened while the finder is already showing', async () => {
    window.history.replaceState(null, '', '#home')
    const records = [
      makeRecord(),
      makeRecord({ id: 'au-award', title: 'Australia Research Award', country: 'Australia', levels: ["Master's"] }),
    ]
    render(<HomePage records={records} isDevelopment />)
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(2)

    window.history.replaceState(null, '', '#home?country=Australia')
    window.dispatchEvent(new HashChangeEvent('hashchange'))

    expect(await screen.findByRole('checkbox', { name: /australia/i })).toBeChecked()
    expect(screen.getAllByRole('link', { name: /view details/i })).toHaveLength(1)
    expect(window.location.hash).toBe('#home?country=Australia')
  })
})
