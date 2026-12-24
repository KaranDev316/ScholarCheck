import { act, render, renderHook, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { DateRoundTable } from '../src/components/DateRoundTable'
import { countryFlag } from '../src/data/format'
import { HomePage } from '../src/pages/HomePage'
import { ScholarshipPage } from '../src/pages/ScholarshipPage'
import { useHashRoute } from '../src/routing/useHashRoute'
import { makeRecord } from './fixtures'

function visit(state: unknown, hash: string) {
  act(() => {
    window.history.replaceState(state, '', hash)
    window.dispatchEvent(new Event('hashchange'))
  })
}

describe('phone behaviour', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '#home')
  })

  it('opens a link at the top and returns to the earlier place on Back', () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    const scrollY = vi.spyOn(window, 'scrollY', 'get').mockReturnValue(3000)
    const { result } = renderHook(() => useHashRoute())
    const homeEntry: unknown = window.history.state
    window.dispatchEvent(new Event('scroll'))

    visit(null, '#cgsd-doctoral')
    expect(result.current.name).toBe('scholarship')
    expect(scrollTo).toHaveBeenLastCalledWith(0, 0)

    scrollY.mockReturnValue(0)
    visit(homeEntry, '#home')
    expect(scrollTo).toHaveBeenLastCalledWith(0, 3000)
  })

  it('moves focus into the filter drawer and back to its button', async () => {
    const user = userEvent.setup()
    render(<HomePage records={[makeRecord()]} isDevelopment={false} />)
    const trigger = screen.getByRole('button', { name: /^filters/i })

    await user.click(trigger)
    expect(screen.getByRole('button', { name: /close filters/i })).toHaveFocus()
    expect(document.getElementById('finder-results')).toHaveAttribute('inert')

    await user.keyboard('{Escape}')
    expect(trigger).toHaveFocus()
    expect(document.getElementById('finder-results')).not.toHaveAttribute('inert')
  })

  it('opens the eligibility tab from the overview link and focuses it', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment={false} />)

    await user.click(screen.getByRole('button', { name: /check stated eligibility/i }))
    const tab = screen.getByRole('tab', { name: 'Eligibility' })
    expect(tab).toHaveAttribute('aria-selected', 'true')
    expect(tab).toHaveFocus()
  })

  it('labels every round value, for the stacked layout', () => {
    const { container } = render(<DateRoundTable rounds={makeRecord().rounds} />)
    const labels = [...container.querySelectorAll('tbody tr:first-child td')].map((cell) =>
      cell.getAttribute('data-label'),
    )
    expect(labels).toEqual(['Round', 'Date', 'Status', 'Note'])
  })

  it('shows the flag of each catalogue country, and a globe for several', () => {
    expect(countryFlag('Belgium')).toBe('🇧🇪')
    expect(countryFlag('South Africa')).toBe('🇿🇦')
    expect(countryFlag('Multiple countries')).toBe('🌍')
  })
})
