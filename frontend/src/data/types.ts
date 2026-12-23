/**
 * View model for the public scholarship screens.
 *
 * These types describe what a screen needs to show, not the stored domain model
 * in `backend/app/domain/models.py`. Coverage states, round statuses and the
 * source-check result arrive from the publication pipeline; until the
 * published-only API exists, `developmentCatalogue.ts` supplies preview data.
 */

/** How well a material fact is supported by its official source. */
export type FactState = 'stated' | 'partial' | 'unspecified' | 'conflicting'

/** Labels used by the filter controls and the "Fully funded" rule. */
export const STUDY_LEVELS = ["Bachelor's", "Master's", 'PhD', 'Research degree'] as const
export type StudyLevel = (typeof STUDY_LEVELS)[number]

export const FUNDING_TYPES = [
  'Fully funded',
  'Tuition + stipend',
  'Tuition',
  'Stipend',
  'Partial funding',
  'Variable funding',
] as const
export type FundingType = (typeof FUNDING_TYPES)[number]

/** Whether a student can apply now, worked out by the server from the checked pages. */
export interface ApplicationStatus {
  state: 'open' | 'closed' | 'upcoming' | 'next_round_not_announced' | 'unconfirmed' | 'discontinued'
  note: string
  opensOn?: string | null
}

/** The three coverage facts that decide the funding-type label. */
export const COVERAGE_KEYS = ['tuition', 'livingCosts', 'flights'] as const
export type CoverageKey = (typeof COVERAGE_KEYS)[number]

export const COVERAGE_LABELS: Record<CoverageKey, string> = {
  tuition: 'Tuition',
  livingCosts: 'Living costs',
  flights: 'Flights',
}

export interface CoverageFact {
  state: FactState
  /** Plain-language qualifier, e.g. which charges a tuition exemption covers. */
  detail?: string
}

export type FundingCoverage = Record<CoverageKey, CoverageFact>

export interface FundingComponentView {
  id: string
  label: string
  state: FactState
  /** Numeric amount as published, e.g. '40,000' or 'Up to 1,540'. Omitted when not stated. */
  amount?: string
  /** ISO 4217 currency code when explicitly stated by the source (e.g. 'CAD', 'AUD'), or null/omitted when not stated. */
  currency?: string | null
  /** The published basis/qualifiers for the amount, e.g. 'per year for 36 months'. */
  basis?: string
  note?: string
  conditions?: readonly string[]
  /** Number of the evidence entry that supports this component. */
  evidenceNumber?: number
}

export interface EligibilityStatement {
  id: string
  statement: string
  state: FactState
  evidenceNumber?: number
}

export interface RoundView {
  id: string
  round: string
  dateAsPublished: string
  /** Published round status, e.g. 'Date passed' or 'No separate application'. */
  status: string
  note: string
  /** The complete closing date (YYYY-MM-DD), when the source prints one. */
  closesOn?: string | null
  /** A nomination, second-stage or document date rather than an apply-by date. */
  laterStep?: boolean
}

export type ApplicationRoute =
  | { kind: 'provider'; note: string }
  | { kind: 'confirm'; note: string }
  | { kind: 'none'; note: string }

export interface EvidenceEntry {
  number: number
  claim: string
  passage: string
  url: string
  /** When the retained copy was saved, as an ISO 8601 timestamp. */
  savedAt: string
}

export interface SourceCheck {
  /** When the record was last checked, as an ISO 8601 timestamp. */
  checkedAt: string
  /** changed: the page differs now. unconfirmed: the page could not be read lately. */
  result: 'matches' | 'changed' | 'unconfirmed' | 'under_review'
}

export interface OfficialLinks {
  summary: string
  requirements: string
  portal: string
}

export interface HeadlineAward {
  component: string
  amount: string
  currency?: string | null
  basis: string
}

export type DeadlineType = 'fixed' | 'varies' | 'rolling' | 'unknown'

export interface ScholarshipDeadline {
  type: DeadlineType
  /** ISO 8601 date string (e.g. '2026-12-18') when type is 'fixed'. */
  date?: string | null
  note?: string | null
  sourceUrl?: string | null
}

export interface Scholarship {
  id: string
  title: string
  provider: string
  /** Short label for a card: up to three countries, otherwise "Multiple countries". */
  country: string
  /** Every country of study, or only "Multiple countries" when it varies. Absent on older data. */
  countries?: readonly string[]
  levels: readonly StudyLevel[]
  summary: string
  /** Extra descriptive tags; level, country and funding type are derived. */
  tags: readonly string[]
  /** ISO 4217 currency code for the headline award when explicitly stated by the source, or null when not stated. */
  currency?: string | null
  /** Headline amount and the component it belongs to. Never a sum. */
  headline: HeadlineAward | null
  /** Primary deadline summary shown on hero and list cards. */
  deadline?: ScholarshipDeadline | null
  applicationStatus?: ApplicationStatus | null
  coverage: FundingCoverage
  /** The server's funding class. It also reads the published limits, which coverage alone cannot show. */
  fundingType?: FundingType | null
  components: readonly FundingComponentView[]
  eligibility: readonly EligibilityStatement[]
  rounds: readonly RoundView[]
  application: ApplicationRoute
  evidence?: readonly EvidenceEntry[]
  links: OfficialLinks
  /** Null until a source check has passed; shown as "Not published". */
  sourceCheck: SourceCheck | null
}
