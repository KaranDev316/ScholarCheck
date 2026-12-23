import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { ActionBar } from '../src/components/ActionBar'
import { ReportDialog } from '../src/components/ReportDialog'
import { developmentCatalogue } from '../src/data/developmentCatalogue'
import { ScholarshipPage } from '../src/pages/ScholarshipPage'
import { fullyFundedRecord, makeRecord } from './fixtures'

describe('ScholarshipPage', () => {
  it('leads with the breadcrumb, official title, provider and omits unestablished funding tags', () => {
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    const breadcrumb = screen.getByRole('navigation', { name: /breadcrumb/i })
    expect(within(breadcrumb).getByRole('link', { name: 'Scholarships' })).toHaveAttribute(
      'href',
      '#home',
    )
    expect(screen.getByRole('heading', { level: 1, name: /example doctoral award/i })).toBeVisible()
    expect(screen.getAllByText('Example University').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Canada').length).toBeGreaterThan(0)
    expect(screen.queryByText('Funding type not established')).toBeNull()
  })

  it('shows each coverage fact with the wording the source uses on the Benefits tab', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    await user.click(screen.getByRole('tab', { name: /benefits/i }))

    expect(screen.getByText('Living costs', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText('Flights', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getAllByText('Not confirmed')).toHaveLength(2)
    expect(screen.getAllByText('Covered')).toHaveLength(1)
  })

  it('never adds the components up into a total', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    await user.click(screen.getByRole('tab', { name: /benefits/i }))

    expect(screen.getByRole('heading', { level: 2, name: /funding components/i })).toBeVisible()
    expect(screen.getByText(/we never add them together or call one a total/i)).toBeInTheDocument()
  })

  it('uses the shared award format on the Overview and Benefits component cards', async () => {
    const user = userEvent.setup()
    const unknown = makeRecord({
      currency: null,
      headline: {
        component: 'Living allowance',
        amount: '40,000',
        currency: null,
        basis: 'per year for 36 months',
      },
      components: [
        {
          id: 'cgsd-living-support',
          label: 'Living allowance',
          state: 'stated',
          amount: '40,000',
          currency: null,
          basis: 'per year for 36 months',
          evidenceNumber: 1,
        },
      ],
    })
    render(<ScholarshipPage record={unknown} isDevelopment={false} />)

    expect(screen.getByText('$40,000')).toBeInTheDocument()
    expect(screen.getByText('per year for 36 months')).toBeInTheDocument()
    expect(screen.getByText('Currency not stated')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /benefits/i }))
    expect(screen.getByText('$40,000')).toBeInTheDocument()
    expect(screen.getByText('per year for 36 months')).toBeInTheDocument()
    expect(screen.getByText('Currency not stated')).toBeInTheDocument()
  })

  it('formats the detail-page source-checked date unambiguously as 3 Nov 2026', () => {
    render(
      <ScholarshipPage
        record={makeRecord({
          sourceCheck: { checkedAt: '2026-11-03T18:40:32Z', result: 'matches' },
        })}
        isDevelopment={false}
      />,
    )

    expect(screen.getAllByText(/source checked 3 Nov 2026/i).length).toBeGreaterThan(0)
    expect(screen.queryByText(/03\/11\/2026/)).toBeNull()
  })

  it('marks a record as unpublished and marks passed rounds in the Timeline table', async () => {
    const user = userEvent.setup()
    render(
      <ScholarshipPage
        record={makeRecord({
          rounds: [
            {
              id: 'passed',
              round: 'Annual round',
              dateAsPublished: '11 September 2026',
              status: 'Date passed',
              note: 'Next round not published.',
            },
          ],
        })}
        isDevelopment
      />,
    )

    expect(screen.getAllByText('Development preview').length).toBeGreaterThan(0)
    await user.click(screen.getByRole('tab', { name: /timeline/i }))
    expect(screen.getAllByText('Date passed').length).toBeGreaterThan(0)
  })

  it('shows quick info, source check date, verification result, and official source link', () => {
    render(<ScholarshipPage record={fullyFundedRecord} isDevelopment={false} />)

    const aside = screen.getByLabelText('Scholarship details')
    expect(within(aside).getByRole('heading', { level: 3, name: 'Quick Info' })).toBeVisible()
    expect(within(aside).getByText(/source checked 27 Oct 2026/i)).toBeInTheDocument()
    expect(within(aside).getByText('Matches the official page')).toBeInTheDocument()
    expect(
      within(aside).getByRole('link', { name: 'View official source' }),
    ).toHaveAttribute('href', 'https://example.edu/scholarship')
  })

  it('treats a stale published deadline as passed in the round table', async () => {
    const user = userEvent.setup()
    render(
      <ScholarshipPage
        record={makeRecord({
          rounds: [
            {
              id: 'stale',
              round: 'Old round',
              dateAsPublished: '18 December 2020',
              status: 'Deadline published',
              note: '',
            },
          ],
        })}
        isDevelopment
      />,
    )

    await user.click(screen.getByRole('tab', { name: /timeline/i }))
    expect(screen.getByText('Date passed')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /read the requirements/i })).toBeNull()
  })

  it('groups eligibility into expandable category cards with counts and disclaimer', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    await user.click(screen.getByRole('tab', { name: /eligibility/i }))

    expect(screen.getByRole('heading', { level: 2, name: 'Eligibility' })).toBeVisible()
    expect(screen.getByText('1 stated')).toBeInTheDocument()
    expect(screen.getByText('7 not specified')).toBeInTheDocument()
    expect(
      screen.getByText(/these are the provider’s stated requirements, not a decision about you\./i),
    ).toBeInTheDocument()

    const expandAll = screen.getByRole('button', { name: 'Expand all' })
    await user.click(expandAll)
    expect(screen.getByRole('button', { name: 'Collapse all' })).toBeInTheDocument()
    expect(screen.getByText('Be enrolled in a doctoral programme.')).toBeVisible()
  })

  it('highlights Application route and extracts study-stage and cap pills for multi-rule records', async () => {
    const user = userEvent.setup()
    render(
      <ScholarshipPage
        record={makeRecord({
          sourceCheck: { checkedAt: '2026-11-03T18:40:32Z', result: 'matches' },
          eligibility: [
            {
              id: 'cgsd-route-rule',
              statement:
                'Apply through the channel determined by your registration status and the institution’s quota for the chosen agency; the wrong channel causes rejection.',
              state: 'stated',
            },
            {
              id: 'cgsd-doctoral-enrolment',
              statement:
                'Applicants who are not Canadian citizens, permanent residents or protected persons must be registered in a doctoral programme at an eligible Canadian institution by the application deadline.',
              state: 'stated',
            },
            {
              id: 'cgsd-study-months',
              statement:
                'No more than 36 months of full-time equivalent doctoral study completed by 31 December of the calendar year of application.',
              state: 'stated',
            },
            {
              id: 'cgsd-other-restrictions',
              statement:
                'Only one CRTAS application per academic year and at most three CGRS D applications are permitted. Previous recipients of a CIHR, NSERC or SSHRC doctoral scholarship are not eligible.',
              state: 'stated',
            },
          ],
        })}
        isDevelopment={false}
      />,
    )

    await user.click(screen.getByRole('tab', { name: /eligibility/i }))

    expect(screen.getByText('5 stated')).toBeInTheDocument()
    expect(screen.getByText('3 not specified')).toBeInTheDocument()
    expect(screen.getByText('! Read first')).toBeInTheDocument()
    expect(screen.getByText('≤ 36 months')).toBeInTheDocument()
    expect(screen.getByText('Max 3 applications')).toBeInTheDocument()
  })

  it('shows exact retained evidence passages, source links, saved dates and match result', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment={false} />)

    await user.click(screen.getByRole('tab', { name: /official source/i }))

    expect(screen.getByRole('heading', { level: 2, name: /official evidence/i })).toBeVisible()
    expect(screen.getByText(/a stipend of CA\$20,000 per year\./i)).toBeInTheDocument()
    expect(screen.getAllByText(/saved 23 Oct 2026/i)).toHaveLength(2)
    expect(screen.getAllByText('Matches the official page').length).toBeGreaterThan(0)
  })

  it('shows Required Documents and tracks local checklist progress on the Documents tab', async () => {
    const user = userEvent.setup()
    window.localStorage.clear()
    render(<ScholarshipPage record={makeRecord()} isDevelopment={false} />)

    await user.click(screen.getByRole('tab', { name: /documents/i }))

    expect(screen.getByRole('heading', { level: 2, name: /required documents/i })).toBeVisible()
    expect(screen.getByText(/0 of \d+ completed/i)).toBeInTheDocument()

    const checkboxes = screen.getAllByRole('checkbox')
    await user.click(checkboxes[0])
    expect(screen.getByText(/1 of \d+ completed/i)).toBeInTheDocument()
  })

  it('reports a problem without pretending the report was sent', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    await user.click(screen.getAllByRole('button', { name: /report a problem/i })[0])
    const dialog = screen.getByRole('dialog', { name: /report a problem/i })
    await user.click(within(dialog).getByRole('button', { name: /send report/i }))

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(
      /development previews cannot receive reports/i,
    )
  })
})

describe('ReportDialog', () => {
  it('names the record and offers the usual reasons', () => {
    render(
      <ReportDialog
        scholarshipTitle="Example Doctoral Award"
        open
        onClose={() => {}}
        onSend={() => {}}
      />,
    )

    const dialog = screen.getByRole('dialog', { name: /report a problem/i })
    expect(within(dialog).getByText(/about: example doctoral award/i)).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/what looks wrong/i)).toBeInTheDocument()
    expect(within(dialog).getByText(/we don’t ask for your name or email/i)).toBeInTheDocument()
  })

  it('can be dismissed without sending anything', async () => {
    const user = userEvent.setup()
    let closed = false
    render(
      <ReportDialog
        scholarshipTitle="Example Doctoral Award"
        open
        onClose={() => {
          closed = true
        }}
        onSend={() => {}}
      />,
    )

    await user.click(screen.getByRole('button', { name: /cancel/i }))
    expect(closed).toBe(true)
  })

  it('traps focus inside the dialog, closes on Escape and returns focus to the trigger', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    const trigger = screen.getByRole('button', { name: /report a problem/i })
    trigger.focus()
    await user.click(trigger)

    const dialog = screen.getByRole('dialog', { name: /report a problem/i })
    const select = within(dialog).getByLabelText(/what looks wrong/i)
    const cancel = within(dialog).getByRole('button', { name: /cancel/i })

    expect(select).toHaveFocus()
    cancel.focus()
    await user.keyboard('{Tab}')
    expect(select).toHaveFocus()

    await user.keyboard('{Shift>}{Tab}{/Shift}')
    expect(cancel).toHaveFocus()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(trigger).toHaveFocus()
  })
})

describe('ActionBar', () => {
  it('shows Read the requirements and Apply on the provider’s site when destinations differ', () => {
    render(<ActionBar record={makeRecord()} isDevelopment />)

    expect(screen.getByRole('link', { name: 'Read the requirements' })).toHaveAttribute(
      'href',
      'https://example.edu/requirements',
    )
    expect(screen.getByRole('link', { name: "Apply on the provider's site" })).toHaveAttribute(
      'href',
      'https://example.edu/apply',
    )
  })

  it('collapses to one action when requirements and application destinations are identical', () => {
    render(
      <ActionBar
        record={makeRecord({
          links: {
            summary: 'https://example.edu/scholarship',
            requirements: 'https://example.edu/requirements',
            portal: 'https://example.edu/requirements',
          },
        })}
        isDevelopment={false}
      />,
    )

    expect(screen.getByRole('link', { name: 'Read the requirements' })).toHaveAttribute(
      'href',
      'https://example.edu/requirements',
    )
    expect(screen.queryByRole('link', { name: /apply/i })).toBeNull()
  })

  it('matches each catalogue record’s application button to its recorded route', () => {
    const expected: Record<string, string | null> = {
      'cgsd-doctoral': null,
      'udem-exemption-doctoral': 'Apply for admission',
      'rmit-research-stipend': null,
      'usyd-rtp-stipend': "Apply on the provider's site",
    }

    for (const record of developmentCatalogue) {
      const { unmount } = render(<ActionBar record={record} isDevelopment />)
      const label = expected[record.id]
      if (label === null) {
        expect(screen.queryByRole('link', { name: /apply/i })).toBeNull()
      } else {
        expect(screen.getByRole('link', { name: label })).toHaveAttribute(
          'href',
          record.links.portal,
        )
      }
      unmount()
    }
  })
})

describe('ScholarshipPage tabs and title', () => {
  it('names the browser tab after the scholarship', () => {
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)
    expect(document.title).toBe('Example Doctoral Award · ScholarCheck')
  })

  it('moves between tabs with the arrow, Home and End keys', async () => {
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    const overview = screen.getByRole('tab', { name: /overview/i })
    expect(overview).toHaveAttribute('tabindex', '0')
    expect(screen.getByRole('tab', { name: /eligibility/i })).toHaveAttribute('tabindex', '-1')

    overview.focus()
    await user.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /eligibility/i })).toHaveFocus()
    expect(screen.getByRole('tab', { name: /eligibility/i })).toHaveAttribute('aria-selected', 'true')

    await user.keyboard('{End}')
    expect(screen.getByRole('tab', { name: /official source/i })).toHaveFocus()

    await user.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /overview/i })).toHaveFocus()

    await user.keyboard('{ArrowLeft}')
    expect(screen.getByRole('tab', { name: /official source/i })).toHaveFocus()

    await user.keyboard('{Home}')
    expect(screen.getByRole('tab', { name: /overview/i })).toHaveAttribute('aria-selected', 'true')
  })

  it('keeps the active tab in the link and opens a linked tab directly', async () => {
    window.history.replaceState(null, '', '#example-doctoral?tab=documents')
    const user = userEvent.setup()
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)

    expect(screen.getByRole('tab', { name: /documents/i })).toHaveAttribute('aria-selected', 'true')

    await user.click(screen.getByRole('tab', { name: /benefits/i }))
    expect(window.location.hash).toBe('#example-doctoral?tab=benefits')

    await user.click(screen.getByRole('tab', { name: /overview/i }))
    expect(window.location.hash).toBe('#example-doctoral')
  })

  it('ignores an unknown tab in the link', () => {
    window.history.replaceState(null, '', '#example-doctoral?tab=nonsense')
    render(<ScholarshipPage record={makeRecord()} isDevelopment />)
    expect(screen.getByRole('tab', { name: /overview/i })).toHaveAttribute('aria-selected', 'true')
  })
})
