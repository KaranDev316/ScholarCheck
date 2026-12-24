import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { FactChip, TagChip } from '../components/Chips'
import { CoverageChecklist } from '../components/CoverageChecklist'
import { DateRoundTable } from '../components/DateRoundTable'
import { DocumentsSection } from '../components/DocumentsSection'
import { EligibilitySection } from '../components/EligibilitySection'
import { EvidenceBlock } from '../components/EvidenceBlock'
import { ReportDialog } from '../components/ReportDialog'
import { UnknownBadge } from '../components/UnknownBadge'
import { applicationAction } from '../data/application'
import {
  countryFlag,
  formatAward,
  formatComponentLabel,
  formatDate,
  formatDeadline,
  formatScholarshipSummary,
  sourceResultText,
} from '../data/format'
import { fundingTypeFor, isOpenRound } from '../data/funding'
import { COVERAGE_KEYS, COVERAGE_LABELS, type Scholarship } from '../data/types'
import { readHashParams, replaceHashParams } from '../routing/hashParams'
import { useDocumentTitle } from '../routing/useDocumentTitle'

interface ScholarshipPageProps {
  record: Scholarship
  isDevelopment: boolean
}

type DetailTab = 'overview' | 'eligibility' | 'documents' | 'benefits' | 'timeline' | 'source'

const TAB_LABELS: Record<DetailTab, string> = {
  overview: 'Overview',
  eligibility: 'Eligibility',
  documents: 'Documents',
  benefits: 'Benefits',
  timeline: 'Timeline',
  source: 'Official Source',
}

const TAB_ORDER = Object.keys(TAB_LABELS) as DetailTab[]

function isDetailTab(value: string | null): value is DetailTab {
  return value !== null && (TAB_ORDER as string[]).includes(value)
}

/** A shared link can open a specific tab: `#cgsd-doctoral?tab=documents`. */
function initialTab(): DetailTab {
  const requested = readHashParams().get('tab')
  return isDetailTab(requested) ? requested : 'overview'
}

function HomeMiniIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M3.5 9.5L10 4L16.5 9.5V16C16.5 16.55 16.05 17 15.5 17H12V12.5H8V17H4.5C3.95 17 3.5 16.55 3.5 16V9.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function CapIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 3L2 7.2L10 11.4L16.5 8V13H18V7.2L10 3Z" fill="currentColor" />
      <path
        d="M5 10.2V13.8C5 15.1 7.2 16.4 10 16.4C12.8 16.4 15 15.1 15 13.8V10.2L10 12.8L5 10.2Z"
        fill="currentColor"
        opacity="0.85"
      />
    </svg>
  )
}

function InstitutionIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.5L2.5 6.25V7.75H17.5V6.25L10 2.5ZM4.5 9.25V14.75H6.5V9.25H4.5ZM9 9.25V14.75H11V9.25H9ZM13.5 9.25V14.75H15.5V9.25H13.5ZM2.5 16.25V17.75H17.5V16.25H2.5Z"
        fill="currentColor"
      />
    </svg>
  )
}

function ExternalLinkIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M11.5 4H16V8.5M16 4L9.5 10.5M8 5.5H5.5C4.67 5.5 4 6.17 4 7V14.5C4 15.33 4.67 16 5.5 16H13C13.83 16 14.5 15.33 14.5 14.5V12"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function OverviewTabIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="3" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="11.5" y="3" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="3" y="11.5" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="11.5" y="11.5" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  )
}

function EligibilityTabIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="6.8" r="3" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M4.25 16.2C4.7 13.4 7 11.7 10 11.7C13 11.7 15.3 13.4 15.75 16.2"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  )
}

function BenefitsTabIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="8" width="14" height="9" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M10 8V17M3 11.5H17M10 8C8.5 8 7 6.8 7 5.5C7 4.4 7.9 3.7 8.9 4.2C9.6 4.6 10 5.8 10 8ZM10 8C11.5 8 13 6.8 13 5.5C13 4.4 12.1 3.7 11.1 4.2C10.4 4.6 10 5.8 10 8Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  )
}

function TimelineTabIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="4.5" width="14" height="12.5" rx="2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M3 8.5H17M6.5 2.5V5.5M13.5 2.5V5.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function WalletIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="2.5" y="4.5" width="15" height="11" rx="2.2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M2.5 8.2H17.5" stroke="currentColor" strokeWidth="1.6" />
      <circle cx="14" cy="12" r="1.2" fill="currentColor" />
    </svg>
  )
}

function PinIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.5C6.96 2.5 4.5 4.96 4.5 8C4.5 11.9 10 17.5 10 17.5C10 17.5 15.5 11.9 15.5 8C15.5 4.96 13.04 2.5 10 2.5ZM10 10C8.9 10 8 9.1 8 8C8 6.9 8.9 6 10 6C11.1 6 12 6.9 12 8C12 9.1 11.1 10 10 10Z"
        stroke="currentColor"
        strokeWidth="1.6"
      />
    </svg>
  )
}

function InfoCircleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="7.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M10 9V14M10 6.2H10.01" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

function DocCheckIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M6 2.5H12.5L16 6V16C16 16.83 15.33 17.5 14.5 17.5H6C5.17 17.5 4.5 16.83 4.5 16V4C4.5 3.17 5.17 2.5 6 2.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M7.5 10H12.5M7.5 13H10.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function CheckCircleGreen() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true" className="overview-check-icon">
      <circle cx="10" cy="10" r="8.5" fill="#16A34A" />
      <path d="M6.5 10.2L8.9 12.5L13.7 7.7" stroke="#FFFFFF" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function ScholarshipPage({ record, isDevelopment }: ScholarshipPageProps) {
  const [activeTab, setActiveTab] = useState<DetailTab>(initialTab)
  const tabRefs = useRef<Partial<Record<DetailTab, HTMLButtonElement | null>>>({})
  const tabListRef = useRef<HTMLDivElement>(null)
  useDocumentTitle(record.title)

  useEffect(() => {
    const params = readHashParams()
    if (activeTab === 'overview') params.delete('tab')
    else params.set('tab', activeTab)
    replaceHashParams(params)
  }, [activeTab])

  // On a phone the tabs scroll sideways; keep the active one in view.
  useEffect(() => {
    const list = tabListRef.current
    const tab = tabRefs.current[activeTab]
    if (!list || !tab) return
    list.scrollLeft = tab.offsetLeft - list.offsetLeft - (list.clientWidth - tab.offsetWidth) / 2
  }, [activeTab])

  /** For links further down the page: open the tab and show its start. */
  function openTab(tab: DetailTab) {
    setActiveTab(tab)
    tabListRef.current?.scrollIntoView?.({ block: 'start' })
    tabRefs.current[tab]?.focus({ preventScroll: true })
  }

  // WAI-ARIA tabs: arrows move between tabs, Home/End jump to the ends, and
  // only the active tab is in the Tab sequence.
  function handleTabKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = TAB_ORDER.indexOf(activeTab)
    let next: number | null = null
    if (event.key === 'ArrowRight') next = (index + 1) % TAB_ORDER.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + TAB_ORDER.length) % TAB_ORDER.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = TAB_ORDER.length - 1
    if (next === null) return
    event.preventDefault()
    const tab = TAB_ORDER[next]
    setActiveTab(tab)
    tabRefs.current[tab]?.focus()
  }
  const [reportOpen, setReportOpen] = useState(false)
  const [toast, setToast] = useState('')

  const fundingType = fundingTypeFor(record.coverage)
  const upcomingRound = record.rounds.find((round) => isOpenRound(round))
  const deadline = formatDeadline(record.deadline)
  const applyAction = applicationAction(record)
  const headlineAward = record.headline
    ? formatAward(
        record.headline.amount,
        record.headline.currency !== undefined ? record.headline.currency : record.currency,
        record.headline.basis,
      )
    : null
  const headlineLabel = record.headline
    ? formatComponentLabel(record.headline.component, record.headline.basis)
    : 'Award'

  const statedCoverage = COVERAGE_KEYS.filter((key) => record.coverage[key].state === 'stated')
  const partialCoverage = COVERAGE_KEYS.filter((key) => record.coverage[key].state === 'partial')
  const unstatedCoverage = COVERAGE_KEYS.filter(
    (key) => !['stated', 'partial'].includes(record.coverage[key].state),
  )
  const describedAward = record.components.find((c) => c.state === 'stated' && c.note)?.note

  const primaryActionHref = applyAction?.href ?? record.links.requirements
  const primaryActionLabel = applyAction
    ? record.application.kind === 'none'
      ? 'Apply for admission'
      : 'Apply Now'
    : 'Official Source'

  function announce(message: string) {
    setToast(message)
    window.setTimeout(() => setToast(''), 3200)
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href)
      announce('Link copied')
    } catch {
      announce('Could not copy the link. Copy it from the address bar instead.')
    }
  }

  async function share() {
    if (typeof navigator.share === 'function') {
      try {
        await navigator.share({ title: record.title, url: window.location.href })
      } catch {
        return
      }
      return
    }

    await copyLink()
  }

  async function sendReport(reason: string, details: string) {
    if (isDevelopment) throw new Error('Development previews cannot receive reports.')
    const response = await fetch(`/api/v1/opportunities/${encodeURIComponent(record.id)}/reports`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason, details }),
    })
    if (!response.ok) {
      throw new Error(
        response.status === 429
          ? 'Too many reports. Please try again later.'
          : 'Could not send your report. Please try again.',
      )
    }
    setReportOpen(false)
    announce('Report received. Thank you.')
  }

  return (
    <>
      <div className="detail-header-band">
        <div className="container wrap">
          <nav className="crumbs detail-crumbs" aria-label="Breadcrumb">
            <a href="#home" className="crumb-home">
              <HomeMiniIcon />
              <span>Scholarships</span>
            </a>
            <span aria-hidden="true" className="crumb-sep">
              ›
            </span>
            <span className="crumb-title">{record.title}</span>
            <span aria-hidden="true" className="crumb-sep">
              ›
            </span>
            <span className="crumb-current">{TAB_LABELS[activeTab]}</span>
          </nav>

          <div className="detail-hero">
            <div className="detail-hero-main">
              <div className="detail-hero-title-row">
                <h1>{record.title}</h1>
                {fundingType === 'Fully funded' ? (
                  <span className="tag tag-fully-funded">Fully funded</span>
                ) : fundingType ? (
                  <TagChip>{fundingType}</TagChip>
                ) : null}
                {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
              </div>

              <div className="detail-hero-meta muted small">
                <span className="meta-item">
                  <span className="finder-flag" aria-hidden="true">
                    {countryFlag(record.country)}
                  </span>
                  <span>{record.country}</span>
                </span>
                <span className="meta-item">
                  <CapIcon />
                  <span>{record.levels.join(' / ')}</span>
                </span>
                <span className="meta-item">
                  <InstitutionIcon />
                  <span>{record.provider}</span>
                </span>
              </div>
            </div>

            <div className="detail-hero-actions">
              <button className="btn btn-secondary detail-icon-btn" type="button" onClick={copyLink}>
                Copy link
              </button>
              <button className="btn btn-secondary detail-icon-btn" type="button" onClick={share}>
                Share
              </button>
              <a
                className="btn btn-primary detail-apply-btn"
                href={primaryActionHref}
                target="_blank"
                rel="noreferrer"
              >
                <span>{primaryActionLabel}</span>
                <ExternalLinkIcon />
              </a>
            </div>
          </div>

          <div
            ref={tabListRef}
            className="detail-tabs"
            role="tablist"
            aria-label="Scholarship sections"
            onKeyDown={handleTabKeyDown}
          >
            {(
              [
                ['overview', 'Overview', <OverviewTabIcon key="ov" />],
                ['eligibility', 'Eligibility', <EligibilityTabIcon key="el" />],
                ['documents', 'Documents', <DocCheckIcon key="do" />],
                ['benefits', 'Benefits', <BenefitsTabIcon key="be" />],
                ['timeline', 'Timeline', <TimelineTabIcon key="ti" />],
                ['source', 'Official Source', <ExternalLinkIcon key="so" />],
              ] as const
            ).map(([tabId, label, icon]) => (
              <button
                key={tabId}
                type="button"
                role="tab"
                id={`tab-${tabId}`}
                ref={(node) => {
                  tabRefs.current[tabId] = node
                }}
                aria-selected={activeTab === tabId}
                aria-controls={`panel-${tabId}`}
                tabIndex={activeTab === tabId ? 0 : -1}
                className={`detail-tab${activeTab === tabId ? ' is-active' : ''}`}
                onClick={() => setActiveTab(tabId)}
              >
                {icon}
                <span>{label}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="container wrap detail-content-wrap">
        {activeTab === 'overview' ? (
          <div
            id="panel-overview"
            role="tabpanel"
            aria-labelledby="tab-overview"
            className="detail-overview-grid"
          >
            <div className="detail-overview-main">
              <section className="card detail-about-card">
                <div className="detail-about-copy">
                  <h2>About the Scholarship</h2>
                  <p className="detail-about-text">{formatScholarshipSummary(record)}</p>
                </div>
                <div className="detail-about-watermark" aria-hidden="true">
                  <svg width="78" height="62" viewBox="0 0 80 64" fill="none">
                    <path d="M40 6L6 24L40 42L74 24L40 6Z" fill="currentColor" opacity="0.12" />
                    <path
                      d="M18 32V48C18 53 28 58 40 58C52 58 62 53 62 48V32L40 44L18 32Z"
                      fill="currentColor"
                      opacity="0.09"
                    />
                  </svg>
                </div>
              </section>

              <section className="card detail-key-card">
                <h2>Key Details</h2>

                <div className="detail-key-tiles">
                  <div className="detail-key-tile">
                    <span className="detail-key-icon">
                      <WalletIcon />
                    </span>
                    <div>
                      <div className="detail-key-label">Funding Type</div>
                      <div className="detail-key-value">
                        {fundingType ?? 'Not specified'}
                      </div>
                    </div>
                  </div>

                  <div className="detail-key-tile">
                    <span className="detail-key-icon">
                      <CapIcon />
                    </span>
                    <div>
                      <div className="detail-key-label">Study Level</div>
                      <div className="detail-key-value">{record.levels.join(' / ')}</div>
                    </div>
                  </div>

                  <div className="detail-key-tile">
                    <span className="detail-key-icon">
                      <InstitutionIcon />
                    </span>
                    <div>
                      <div className="detail-key-label">Host / Provider</div>
                      <div className="detail-key-value">{record.provider}</div>
                    </div>
                  </div>

                  <div className="detail-key-tile">
                    <span className="detail-key-icon">
                      <PinIcon />
                    </span>
                    <div>
                      <div className="detail-key-label">Country</div>
                      <div className="detail-key-value">{record.country}</div>
                    </div>
                  </div>
                </div>

                <div className="detail-key-split">
                  <div className="detail-covered-box">
                    <h3>What&apos;s Covered?</h3>
                    {statedCoverage.length > 0 ? (
                      <ul className="detail-covered-list">
                        {statedCoverage.map((key) => (
                          <li key={key}>
                            <CheckCircleGreen />
                            <span>
                              <strong>{COVERAGE_LABELS[key]}</strong>
                              {record.coverage[key].detail
                                ? ` — ${record.coverage[key].detail}`
                                : ''}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : partialCoverage.length === 0 ? (
                      <p className="small muted">No coverage categories explicitly stated yet.</p>
                    ) : null}
                    {partialCoverage.map((key) => (
                      <p className="small" key={key}>
                        <strong>{COVERAGE_LABELS[key]}: some support.</strong>{' '}
                        {record.coverage[key].detail}
                      </p>
                    ))}

                    {unstatedCoverage.length > 0 ? (
                      <div className="detail-unstated-row">
                        <UnknownBadge
                          label={`Not stated: ${unstatedCoverage
                            .map((k) => COVERAGE_LABELS[k].toLowerCase())
                            .join(', ')}`}
                        />
                      </div>
                    ) : null}
                  </div>

                  <div className="detail-highlights-box">
                    <h3>{headlineLabel}</h3>
                    {headlineAward ? (
                      <div className="detail-headline-award">
                        <div
                          className={`amt amount-value${headlineAward.currencyNote ? ' amount-value-unconfirmed' : ''}`}
                        >
                          {headlineAward.amountText}
                        </div>
                        {headlineAward.qualifierText ? (
                          <div className="small muted amount-basis">
                            {headlineAward.qualifierText}
                          </div>
                        ) : null}
                        {headlineAward.currencyNote ? (
                          <div className="small muted award-note">{headlineAward.currencyNote}</div>
                        ) : null}
                      </div>
                    ) : describedAward ? (
                      <p className="small">{describedAward}</p>
                    ) : (
                      <UnknownBadge label="Not specified" />
                    )}

                    {record.tags.length > 0 ? (
                      <div className="tags detail-highlight-tags">
                        {record.tags.map((tag) => (
                          <TagChip key={tag}>{tag}</TagChip>
                        ))}
                      </div>
                    ) : null}

                    <button
                      type="button"
                      className="detail-inline-link small"
                      onClick={() => openTab('benefits')}
                    >
                      See full funding breakdown →
                    </button>
                  </div>
                </div>
              </section>
            </div>

            <aside className="detail-overview-side" aria-label="Scholarship details">
              <div className="card detail-deadline-card">
                <div className="detail-card-head">
                  <span className="detail-card-icon">
                    <TimelineTabIcon />
                  </span>
                  <h3>Application Deadline</h3>
                </div>
                <div className="detail-deadline-row">
                  <strong className="detail-deadline-date">
                    {deadline.text ?? deadline.badgeLabel}
                  </strong>
                  {deadline.text && deadline.text !== deadline.badgeLabel ? (
                    <span className={`detail-deadline-pill detail-deadline-pill--${deadline.badgeTone}`}>
                      {deadline.badgeLabel}
                    </span>
                  ) : null}
                </div>
                {deadline.note ? <p className="small muted">{deadline.note}</p> : null}
              </div>

              <div className="card detail-quick-card">
                <div className="detail-card-head">
                  <span className="detail-card-icon">
                    <InfoCircleIcon />
                  </span>
                  <h3>Quick Info</h3>
                </div>
                <dl className="detail-quick-list">
                  <div>
                    <dt>Study level</dt>
                    <dd>{record.levels.join(', ')}</dd>
                  </div>
                  <div>
                    <dt>Funding type</dt>
                    <dd>{fundingType ?? <UnknownBadge label="Not specified" />}</dd>
                  </div>
                  <div>
                    <dt>Round status</dt>
                    <dd>{upcomingRound?.status ?? record.rounds[0]?.status ?? 'Not published'}</dd>
                  </div>
                  <div>
                    <dt>Source check</dt>
                    <dd>
                      {record.sourceCheck
                        ? `Source checked ${formatDate(record.sourceCheck.checkedAt)}`
                        : 'Not source checked yet'}
                    </dd>
                  </div>
                  <div>
                    <dt>Verification</dt>
                    <dd>
                      {record.sourceCheck ? (
                        sourceResultText(record.sourceCheck.result)
                      ) : (
                        <UnknownBadge label="Development preview" />
                      )}
                    </dd>
                  </div>
                </dl>
              </div>

              <button
                type="button"
                className="detail-elig-cta"
                onClick={() => openTab('eligibility')}
              >
                <span className="detail-elig-cta-icon">
                  <DocCheckIcon />
                </span>
                <span className="detail-elig-cta-text">
                  <strong>Check stated eligibility</strong>
                  <span className="small muted">Review the provider&apos;s official criteria.</span>
                </span>
                <span className="detail-elig-cta-arrow" aria-hidden="true">
                  →
                </span>
              </button>

              <div className="card detail-report-card">
                <div className="detail-report-copy">
                  <h3>See something wrong?</h3>
                  <p className="small muted">
                    Tell us about an incorrect amount, deadline, requirement or link.
                  </p>
                </div>
                <div className="detail-report-actions">
                  <a
                    className="btn btn-secondary sm"
                    href={record.links.summary}
                    target="_blank"
                    rel="noreferrer"
                  >
                    View official source
                  </a>
                  <button
                    className="btn btn-secondary sm"
                    type="button"
                    onClick={() => setReportOpen(true)}
                  >
                    Report a problem
                  </button>
                </div>
              </div>
            </aside>
          </div>
        ) : null}

        {activeTab === 'eligibility' ? (
          <div id="panel-eligibility" role="tabpanel" aria-labelledby="tab-eligibility">
            <EligibilitySection
              eligibility={record.eligibility}
              sourceCheck={record.sourceCheck}
            />
          </div>
        ) : null}

        {activeTab === 'documents' ? (
          <div id="panel-documents" role="tabpanel" aria-labelledby="tab-documents">
            <DocumentsSection record={record} />
          </div>
        ) : null}

        {activeTab === 'benefits' ? (
          <div id="panel-benefits" role="tabpanel" aria-labelledby="tab-benefits" className="dsec detail-tab-panel">
            <h2>Funding components</h2>
            <p className="muted small">
              Each component is listed on its own. We never add them together or call one a total.
            </p>

            <CoverageChecklist coverage={record.coverage} />

            {record.components.map((component) => {
              const componentAward = component.amount
                ? formatAward(
                    component.amount,
                    component.currency !== undefined ? component.currency : record.currency,
                    component.basis,
                  )
                : null
              return (
                <div className="rule" key={component.id}>
                  <div className="comphead">
                    <strong>{formatComponentLabel(component.label, component.basis)}</strong>
                    <FactChip state={component.state} />
                  </div>
                  {component.state === 'stated' ? (
                    <>
                      {componentAward ? (
                        <div
                          className={`amt compamount amount-value${componentAward.currencyNote ? ' amount-value-unconfirmed' : ''}`}
                        >
                          {componentAward.amountText}
                        </div>
                      ) : null}
                      <div className="small muted amount-basis">
                        {componentAward?.qualifierText ??
                          component.basis ??
                          'Covered, amount not stated'}
                      </div>
                      {componentAward?.currencyNote ? (
                        <div className="small muted award-note">{componentAward.currencyNote}</div>
                      ) : null}
                      {component.note ? <p className="small muted">{component.note}</p> : null}
                    </>
                  ) : (
                    <>
                      <div className="ph">{component.note ?? 'Not specified in the source'}</div>
                      {component.basis ? <div className="small muted">{component.basis}</div> : null}
                    </>
                  )}
                  {component.conditions?.length ? (
                    <ul className="small muted conditions">
                      {component.conditions.map((condition) => (
                        <li key={condition}>{condition}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              )
            })}
          </div>
        ) : null}

        {activeTab === 'timeline' ? (
          <div id="panel-timeline" role="tabpanel" aria-labelledby="tab-timeline" className="dsec detail-tab-panel">
            <h2>Rounds and deadlines</h2>
            <DateRoundTable rounds={record.rounds} />
          </div>
        ) : null}

        {activeTab === 'source' ? (
          <div id="panel-source" role="tabpanel" aria-labelledby="tab-source" className="dsec detail-tab-panel">
            <h2>Official evidence</h2>
            <p className="muted small">
              Exact wording retained from the official provider page.
            </p>
            <EvidenceBlock
              recordId={record.id}
              evidence={record.evidence}
              sourceCheck={record.sourceCheck}
              fallbackUrl={record.links.requirements}
            />
          </div>
        ) : null}
      </div>

      <ReportDialog
        scholarshipTitle={record.title}
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        onSend={sendReport}
      />

      <div className={toast ? 'toast on' : 'toast'} role="status">
        {toast}
      </div>
    </>
  )
}
