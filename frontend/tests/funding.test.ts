import { describe, expect, it } from 'vitest'

import { deadlineOrder, fundingTypeFor, isCovered, isFullyFunded, isOpenRound, isPassedRound, passedRoundDates } from '../src/data/funding'
import { makeRecord } from './fixtures'

describe('funding rules', () => {
  it('treats only stated facts as covered', () => {
    expect(isCovered('stated')).toBe(true)
    expect(isCovered('unspecified')).toBe(false)
    expect(isCovered('conflicting')).toBe(false)
  })

  it('needs all three coverage facts before calling a record fully funded', () => {
    expect(
      isFullyFunded({
        tuition: { state: 'stated' },
        livingCosts: { state: 'stated' },
        flights: { state: 'unspecified' },
      }),
    ).toBe(false)

    expect(
      isFullyFunded({
        tuition: { state: 'stated' },
        livingCosts: { state: 'stated' },
        flights: { state: 'stated' },
      }),
    ).toBe(true)
  })

  it('derives the funding type from coverage instead of trusting a label', () => {
    expect(
      fundingTypeFor({
        tuition: { state: 'stated' },
        livingCosts: { state: 'stated' },
        flights: { state: 'stated' },
      }),
    ).toBe('Fully funded')

    expect(
      fundingTypeFor({
        tuition: { state: 'stated' },
        livingCosts: { state: 'stated' },
        flights: { state: 'conflicting' },
      }),
    ).toBe('Tuition + stipend')

    expect(
      fundingTypeFor({
        tuition: { state: 'stated' },
        livingCosts: { state: 'unspecified' },
        flights: { state: 'unspecified' },
      }),
    ).toBe('Tuition')

    expect(
      fundingTypeFor({
        tuition: { state: 'unspecified' },
        livingCosts: { state: 'stated' },
        flights: { state: 'unspecified' },
      }),
    ).toBeNull()
  })

  it('reports only the rounds whose published status says they passed', () => {
    const record = makeRecord({
      rounds: [
        { id: 'a', round: 'Round A', dateAsPublished: '11 September 2026', status: 'Date passed', note: '' },
        {
          id: 'b',
          round: 'Round B',
          dateAsPublished: '18 December 2026',
          status: 'Deadline published',
          note: '',
        },
      ],
    })

    expect(passedRoundDates(record)).toEqual(['11 September 2026'])
  })

  it('reads the exact closing date and ignores later steps', () => {
    const now = new Date('2026-12-23T12:00:00Z')
    const application = { id: 'a', round: 'Application', dateAsPublished: '1 December 2026 before 5:00 pm PT', status: 'Deadline published', note: '', closesOn: '2026-12-01' }
    const nomination = { ...application, id: 'n', round: 'Nomination', dateAsPublished: '20 January 2027', closesOn: '2027-01-20', laterStep: true }
    expect(isPassedRound(application, now)).toBe(true)
    expect(isOpenRound(nomination, now)).toBe(false)
  })

  it('lists upcoming deadlines first and passed ones last', () => {
    const now = new Date('2026-12-23T12:00:00Z')
    const on = (date: string | null) =>
      makeRecord({ deadline: date ? { type: 'fixed', date } : { type: 'unknown' } })
    const dates = ['2026-09-23', null, '2027-09-10', '2027-01-20']
    const sorted = dates.map(on).sort((a, b) => deadlineOrder(a, now).localeCompare(deadlineOrder(b, now)))
    expect(sorted.map((r) => r.deadline?.date ?? null)).toEqual(['2027-01-20', '2027-09-10', null, '2026-09-23'])
  })
})
