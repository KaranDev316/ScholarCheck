import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { Card } from '../components/Card'
import { CoverageChecklist } from '../components/CoverageChecklist'
import { UnknownBadge } from '../components/UnknownBadge'
import { availableCountries } from '../data/filters'
import { formatAward, formatComponentLabel, formatDate } from '../data/format'
import { fundingTypeFor } from '../data/funding'
import { FUNDING_TYPES, type Scholarship, type StudyLevel } from '../data/types'
import { exploreHref, scholarshipHref } from '../routing/routes'

interface HomePageProps {
  records: readonly Scholarship[]
  isDevelopment: boolean
}

type SortOption = 'default' | 'title' | 'country'

const PRIMARY_LEVELS: readonly StudyLevel[] = ["Bachelor's", "Master's", 'PhD']

function SearchIcon() {
  return (
    <svg className="search-icon" width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="9" cy="9" r="6" stroke="currentColor" strokeWidth="1.8" />
      <path d="M13.5 13.5L17.5 17.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}

function FilterIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M3 5H17M5.5 10H14.5M8 15H12"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  )
}

function ListIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M4 5.5H16M4 10H16M4 14.5H16"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  )
}

function GridIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="3" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="11.5" y="3" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="3" y="11.5" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
      <rect x="11.5" y="11.5" width="5.5" height="5.5" rx="1.2" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  )
}

export function HomePage({ records, isDevelopment }: HomePageProps) {
  const [query, setQuery] = useState('')
  const [countrySearch, setCountrySearch] = useState('')
  const [viewMode, setViewMode] = useState<'list' | 'grid'>('list')
  const [sortBy, setSortBy] = useState<SortOption>('default')

  const countries = availableCountries(records)
  const visibleCountries = useMemo(() => {
    const term = countrySearch.trim().toLowerCase()
    if (!term) return countries
    return countries.filter((country) => country.toLowerCase().includes(term))
  }, [countries, countrySearch])

  const hasResearchFallback = records.some((record) => record.levels.includes('Research degree'))
  const levels: readonly StudyLevel[] = hasResearchFallback
    ? [...PRIMARY_LEVELS, 'Research degree']
    : PRIMARY_LEVELS

  const sortedRecords = useMemo(() => {
    if (sortBy === 'title') {
      return [...records].sort((a, b) => a.title.localeCompare(b.title))
    }
    if (sortBy === 'country') {
      return [...records].sort(
        (a, b) => a.country.localeCompare(b.country) || a.title.localeCompare(b.title),
      )
    }
    return records
  }, [records, sortBy])

  const sample = records[0]
  const sampleAward = sample?.headline
    ? formatAward(
        sample.headline.amount,
        sample.headline.currency !== undefined ? sample.headline.currency : sample.currency,
        sample.headline.basis,
      )
    : null
  const sampleComponentLabel = sample?.headline
    ? formatComponentLabel(sample.headline.component, sample.headline.basis)
    : null

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    window.location.hash = exploreHref({ q: query.trim() }).replace(/^#/, '')
  }

  const gridClass =
    viewMode === 'list'
      ? 'card-list'
      : sortedRecords.length === 2
        ? 'card-grid card-grid--two'
        : 'card-grid'

  return (
    <>
      <div className="herobg">
        <div className="hero-backdrop" aria-hidden="true">
          <svg viewBox="0 0 600 360" fill="none">
            <circle cx="430" cy="175" r="145" stroke="currentColor" strokeWidth="1.5" opacity="0.16" />
            <ellipse cx="430" cy="175" rx="78" ry="145" stroke="currentColor" strokeWidth="1.2" opacity="0.13" />
            <ellipse cx="430" cy="175" rx="145" ry="52" stroke="currentColor" strokeWidth="1.2" opacity="0.13" />
            <path
              d="M240 235C310 140 435 90 565 120"
              stroke="currentColor"
              strokeWidth="2"
              strokeDasharray="6 6"
              opacity="0.22"
            />
          </svg>
        </div>

        <div className="container wrap">
          <div className="hero">
            <div className="hero-copy">
              <h1>
                <span className="line">Find funding.</span>{' '}
                <span className="line">Check the evidence.</span>{' '}
                <span className="line">Decide for yourself.</span>
              </h1>
              <p className="lead">
                Every scholarship shows exact official wording, source-checked funding details and
                visible unknowns.
              </p>
              <div className="hero-actions">
                <a className="btn btn-primary" href="#explore">
                  Explore Scholarships <span aria-hidden="true">→</span>
                </a>
                <a className="btn btn-secondary" href="#finder-workspace">
                  Jump to filters
                </a>
              </div>
              <p className="small muted hero-note">No account needed.</p>
            </div>

            {sample ? (
              <div className="schcard card" aria-label="Example record from the catalogue">
                <div className="schcard-top">
                  <div className="sm">
                    {sample.provider}, {sample.country}
                  </div>
                  {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
                </div>
                <div className="st">{sample.title}</div>
                {sampleAward ? (
                  <div className="schcard-award">
                    {sampleComponentLabel ? (
                      <div className="amount-label sm">{sampleComponentLabel}</div>
                    ) : null}
                    <div
                      className={`sa amount-value${sampleAward.currencyNote ? ' amount-value-unconfirmed' : ''}`}
                    >
                      {sampleAward.amountText}
                    </div>
                    {sampleAward.qualifierText ? (
                      <div className="sm amount-basis">{sampleAward.qualifierText}</div>
                    ) : null}
                    {sampleAward.currencyNote ? (
                      <div className="sm award-note">{sampleAward.currencyNote}</div>
                    ) : null}
                  </div>
                ) : null}
                {sample.sourceCheck ? (
                  <p className="small sm">
                    Source checked {formatDate(sample.sourceCheck.checkedAt)}
                  </p>
                ) : null}
                <CoverageChecklist coverage={sample.coverage} compact />
              </div>
            ) : (
              <div className="schcard card" aria-label="Catalogue status">
                <div className="st">No published scholarships yet</div>
                <div className="sm">
                  Records appear here once they pass the evidence checks and are published.
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      <div id="finder-workspace" className="container wrap finder-layout">
        <aside className="finder-sidebar card" aria-label="Quick filters">
          <div className="finder-sidebar-head">
            <div className="finder-sidebar-title">
              <FilterIcon />
              <h2>Filters</h2>
            </div>
            <a className="finder-clear-link small" href="#explore">
              Clear all
            </a>
          </div>

          <details className="finder-filter-group" open>
            <summary className="finder-filter-summary">Study Level</summary>
            <div className="finder-filter-list">
              {levels.map((level) => {
                const count = records.filter((r) => r.levels.includes(level)).length
                return (
                  <a className="finder-filter-link" key={level} href={exploreHref({ level })}>
                    <span className="finder-filter-label">
                      <span className="finder-checkbox" aria-hidden="true" />
                      <span>{level}</span>
                    </span>
                    {records.length > 0 ? (
                      <span className="finder-filter-count" aria-hidden="true">
                        {count}
                      </span>
                    ) : null}
                  </a>
                )
              })}
            </div>
          </details>

          <details className="finder-filter-group" open>
            <summary className="finder-filter-summary">Funding Type</summary>
            <div className="finder-filter-list">
              {FUNDING_TYPES.map((funding) => {
                const count = records.filter((r) => fundingTypeFor(r.coverage) === funding).length
                return (
                  <a className="finder-filter-link" key={funding} href={exploreHref({ funding })}>
                    <span className="finder-filter-label">
                      <span className="finder-checkbox" aria-hidden="true" />
                      <span>{funding}</span>
                    </span>
                    {records.length > 0 ? (
                      <span className="finder-filter-count" aria-hidden="true">
                        {count}
                      </span>
                    ) : null}
                  </a>
                )
              })}
            </div>
          </details>

          {countries.length > 0 ? (
            <details className="finder-filter-group" open>
              <summary className="finder-filter-summary">Destination Country</summary>
              <div className="finder-country-search">
                <SearchIcon />
                <input
                  type="search"
                  aria-label="Filter destination countries"
                  placeholder="Search country..."
                  value={countrySearch}
                  onChange={(event) => setCountrySearch(event.target.value)}
                />
              </div>
              <div className="finder-filter-list">
                {visibleCountries.map((country) => {
                  const count = records.filter((r) => r.country === country).length
                  return (
                    <a className="finder-filter-link" key={country} href={exploreHref({ country })}>
                      <span className="finder-filter-label">
                        <span className="finder-checkbox" aria-hidden="true" />
                        <span>{country}</span>
                      </span>
                      <span className="finder-filter-count" aria-hidden="true">
                        {count}
                      </span>
                    </a>
                  )
                })}
              </div>
            </details>
          ) : null}
        </aside>

        <section className="finder-results">
          <form className="search finder-search-bar" role="search" onSubmit={submitSearch}>
            <div className="search-input-wrap">
              <SearchIcon />
              <input
                name="q"
                aria-label="Search scholarships"
                placeholder="Search scholarships (e.g., doctoral, Canada, stipend)"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <button className="btn btn-primary" type="submit">
              Search
            </button>
          </form>

          <div className="finder-toolbar">
            <div className="finder-toolbar-left">
              <h2>{isDevelopment ? 'Development preview scholarships' : 'Published scholarships'}</h2>
              {records.length > 0 ? (
                <span className="finder-total-pill small muted">
                  {records.length} {records.length === 1 ? 'scholarship' : 'scholarships'}
                </span>
              ) : null}
            </div>

            {records.length > 1 ? (
              <div className="finder-toolbar-right">
                <label className="finder-sort">
                  <span className="small muted">Sort by:</span>
                  <select
                    aria-label="Sort scholarships"
                    value={sortBy}
                    onChange={(event) => setSortBy(event.target.value as SortOption)}
                  >
                    <option value="default">Featured</option>
                    <option value="title">Title (A–Z)</option>
                    <option value="country">Country (A–Z)</option>
                  </select>
                </label>

                <div className="view-toggle" role="group" aria-label="Layout view">
                  <button
                    type="button"
                    className={`view-toggle-btn${viewMode === 'grid' ? ' is-active' : ''}`}
                    aria-pressed={viewMode === 'grid'}
                    aria-label="Grid view"
                    onClick={() => setViewMode('grid')}
                  >
                    <GridIcon />
                  </button>
                  <button
                    type="button"
                    className={`view-toggle-btn${viewMode === 'list' ? ' is-active' : ''}`}
                    aria-pressed={viewMode === 'list'}
                    aria-label="List view"
                    onClick={() => setViewMode('list')}
                  >
                    <ListIcon />
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          {records.length === 0 ? (
            <div className="state state-empty">
              <h3>No published scholarships yet</h3>
              <p className="muted">
                Only scholarships that passed our evidence checks are listed. Records appear here as
                they are published.
              </p>
            </div>
          ) : sortedRecords.length === 1 && sample ? (
            <div className="published-compact-row card">
              <div className="compact-row-main">
                <h3>
                  <a href={scholarshipHref(sample.id)}>{sample.title}</a>
                </h3>
                {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
              </div>
              {sampleAward ? (
                <div className="compact-row-amount">
                  <span className="amount-value">{sampleAward.inlineText}</span>
                  {sampleAward.currencyNote ? (
                    <span className="small muted award-note">{sampleAward.currencyNote}</span>
                  ) : null}
                </div>
              ) : null}
              <a className="btn btn-primary" href={scholarshipHref(sample.id)}>
                See details
              </a>
            </div>
          ) : (
            <div className={gridClass}>
              {sortedRecords.map((record) => (
                <Card
                  key={record.id}
                  record={record}
                  isDevelopment={isDevelopment}
                  layout={viewMode}
                />
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  )
}
