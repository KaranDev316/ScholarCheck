import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { Card } from '../components/Card'
import { UnknownBadge } from '../components/UnknownBadge'
import { readHashParams, replaceHashParams } from '../routing/hashParams'
import { useDocumentTitle } from '../routing/useDocumentTitle'
import { availableCountries, matchesQuery } from '../data/filters'
import { countryFlag } from '../data/format'
import { deadlineOrder, fundingTypeFor } from '../data/funding'
import {
  FUNDING_TYPES,
  type FundingType,
  type Scholarship,
  type StudyLevel,
} from '../data/types'

interface HomePageProps {
  records: readonly Scholarship[]
  isDevelopment: boolean
}

type SortOption = 'deadline' | 'title' | 'country'

const SORT_OPTIONS: readonly SortOption[] = ['deadline', 'title', 'country']
const ALL_LEVELS: readonly StudyLevel[] = ["Bachelor's", "Master's", 'PhD', 'Research degree']

/**
 * Finder state read from the link (`#home?q=phd&level=PhD&country=Canada`).
 * Unknown values are dropped, so an edited or stale link can never select a
 * filter the page cannot show. `c` is the legacy #explore country key.
 */
interface FinderState {
  query: string
  levels: StudyLevel[]
  funding: FundingType[]
  countries: string[]
  sort: SortOption
  view: 'list' | 'grid'
}

function readFinderState(): FinderState {
  const params = readHashParams()
  const sort = params.get('sort') as SortOption | null
  return {
    query: params.get('q') ?? '',
    levels: params.getAll('level').filter((v): v is StudyLevel => (ALL_LEVELS as string[]).includes(v)),
    funding: params
      .getAll('funding')
      .filter((v): v is FundingType => (FUNDING_TYPES as readonly string[]).includes(v)),
    countries: [...params.getAll('country'), ...params.getAll('c')].filter(Boolean),
    sort: sort && SORT_OPTIONS.includes(sort) ? sort : 'deadline',
    view: params.get('view') === 'grid' ? 'grid' : 'list',
  }
}

function writeFinderState(state: FinderState): void {
  const params = new URLSearchParams()
  if (state.query.trim()) params.set('q', state.query)
  state.levels.forEach((v) => params.append('level', v))
  state.funding.forEach((v) => params.append('funding', v))
  state.countries.forEach((v) => params.append('country', v))
  if (state.sort !== 'deadline') params.set('sort', state.sort)
  if (state.view !== 'list') params.set('view', state.view)
  replaceHashParams(params)
}

/** Matches the breakpoint in index.css where the filters become a drawer. */
const DRAWER_MAX_WIDTH = 980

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

function CloseIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M5 5L15 15M15 5L5 15" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}

function WalletIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="2.5" y="4.5" width="15" height="11" rx="2.2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M2.5 8.2H17.5" stroke="currentColor" strokeWidth="1.6" />
      <circle cx="14" cy="12" r="1.2" fill="currentColor" />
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

function GlobePinIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.25C6.82 2.25 4.25 4.82 4.25 8C4.25 12.1 10 17.75 10 17.75C10 17.75 15.75 12.1 15.75 8C15.75 4.82 13.18 2.25 10 2.25ZM10 10.1C8.84 10.1 7.9 9.16 7.9 8C7.9 6.84 8.84 5.9 10 5.9C11.16 5.9 12.1 6.84 12.1 8C12.1 9.16 11.16 10.1 10 10.1Z"
        fill="currentColor"
      />
    </svg>
  )
}

function CapMiniIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 3L2 7.2L10 11.4L16.5 8V13H18V7.2L10 3Z" fill="currentColor" />
      <path
        d="M5 10.2V13.8C5 15.1 7.2 16.4 10 16.4C12.8 16.4 15 15.1 15 13.8V10.2L10 12.8L5 10.2Z"
        fill="currentColor"
        opacity="0.85"
      />
    </svg>
  )
}

function HeroIllustration() {
  return (
    <div className="hero-illustration" aria-hidden="true">
      <svg viewBox="0 0 460 280" fill="none" className="hero-illustration-svg">
        <defs>
          <linearGradient id="globeGrad" x1="120" y1="20" x2="290" y2="210" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#DCEBFF" />
            <stop offset="100%" stopColor="#9BC2FF" />
          </linearGradient>
          <linearGradient id="capTop" x1="255" y1="65" x2="395" y2="145" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#3B82F6" />
            <stop offset="100%" stopColor="#1258F0" />
          </linearGradient>
          <linearGradient id="bookCover" x1="220" y1="155" x2="415" y2="235" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#2563EB" />
            <stop offset="100%" stopColor="#1D4ED8" />
          </linearGradient>
          <linearGradient id="orbitGrad" x1="70" y1="130" x2="380" y2="110" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#93C5FD" stopOpacity="0.15" />
            <stop offset="50%" stopColor="#3B82F6" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#93C5FD" stopOpacity="0.1" />
          </linearGradient>
        </defs>

        <ellipse cx="315" cy="238" rx="115" ry="22" fill="#CBDDFB" opacity="0.55" />

        <circle cx="205" cy="128" r="88" fill="url(#globeGrad)" />
        <ellipse cx="205" cy="128" rx="46" ry="88" stroke="#FFFFFF" strokeWidth="2" opacity="0.55" />
        <ellipse cx="205" cy="128" rx="88" ry="30" stroke="#FFFFFF" strokeWidth="2" opacity="0.55" />
        <path d="M148 84C165 76 184 82 192 94C198 104 185 118 170 116C155 114 139 98 148 84Z" fill="#FFFFFF" opacity="0.55" />
        <path d="M214 68C234 64 256 78 260 96C264 114 244 128 228 122C212 116 202 88 214 68Z" fill="#FFFFFF" opacity="0.45" />
        <path d="M168 146C188 140 212 152 214 172C216 188 194 198 176 190C160 182 155 154 168 146Z" fill="#FFFFFF" opacity="0.5" />

        <path
          d="M84 126C105 182 224 214 334 182"
          stroke="url(#orbitGrad)"
          strokeWidth="6"
          strokeLinecap="round"
        />

        <rect x="225" y="176" width="178" height="44" rx="14" fill="url(#bookCover)" />
        <rect x="235" y="184" width="162" height="28" rx="8" fill="#EFF6FF" />
        <path d="M244 194H388M244 202H382" stroke="#BFDBFE" strokeWidth="2.5" strokeLinecap="round" />

        <path d="M266 126V162C266 174 288 184 316 184C344 184 366 174 366 162V126L316 150L266 126Z" fill="#1D4ED8" />
        <path d="M316 68L230 108L316 148L402 108L316 68Z" fill="url(#capTop)" />
        <path d="M316 68L402 108L316 148L316 68Z" fill="#1258F0" opacity="0.35" />

        <path d="M316 108L378 124V178" stroke="#F5B82E" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="316" cy="108" r="5" fill="#F5B82E" />
        <path d="M371 178H385L388 202H368L371 178Z" fill="#F5B82E" />
      </svg>
    </div>
  )
}

export function HomePage({ records, isDevelopment }: HomePageProps) {
  useDocumentTitle(null)
  const [initial] = useState(readFinderState)
  const [query, setQuery] = useState(initial.query)
  const [selectedLevels, setSelectedLevels] = useState<StudyLevel[]>(initial.levels)
  const [selectedFunding, setSelectedFunding] = useState<FundingType[]>(initial.funding)
  const [selectedCountries, setSelectedCountries] = useState<string[]>(initial.countries)
  const [countrySearch, setCountrySearch] = useState('')
  const [showAllCountries, setShowAllCountries] = useState(false)
  const [sortBy, setSortBy] = useState<SortOption>(initial.sort)
  const [viewMode, setViewMode] = useState<'list' | 'grid'>(initial.view)

  // A link opened while the finder is already showing (a pasted or edited
  // #home?... URL) changes only the hash, so the page does not remount. Read
  // the new filters from it instead of writing the old ones back over it.
  useEffect(() => {
    function onHashChange() {
      const next = readFinderState()
      setQuery(next.query)
      setSelectedLevels(next.levels)
      setSelectedFunding(next.funding)
      setSelectedCountries(next.countries)
      setSortBy(next.sort)
      setViewMode(next.view)
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  // Keep the link in step with the finder so Back from a scholarship, a
  // reload or a shared link restores the same results.
  useEffect(() => {
    writeFinderState({
      query,
      levels: selectedLevels,
      funding: selectedFunding,
      countries: selectedCountries,
      sort: sortBy,
      view: viewMode,
    })
  }, [query, selectedLevels, selectedFunding, selectedCountries, sortBy, viewMode])
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false)

  const filterTriggerRef = useRef<HTMLButtonElement>(null)
  const filterCloseRef = useRef<HTMLButtonElement>(null)

  // The drawer covers the results, so focus moves into it and returns to the
  // button that opened it.
  useEffect(() => {
    if (!mobileFiltersOpen) return
    const trigger = filterTriggerRef.current
    filterCloseRef.current?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setMobileFiltersOpen(false)
    }
    // Turning a tablet can reach the desktop layout, which has no drawer.
    function onResize() {
      if (window.innerWidth > DRAWER_MAX_WIDTH) setMobileFiltersOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('resize', onResize)
      trigger?.focus({ preventScroll: true })
    }
  }, [mobileFiltersOpen])

  const countries = availableCountries(records)
  const hasResearchFallback = records.some((record) => record.levels.includes('Research degree'))
  const levels: readonly StudyLevel[] = hasResearchFallback
    ? [...PRIMARY_LEVELS, 'Research degree']
    : PRIMARY_LEVELS

  const visibleCountries = useMemo(() => {
    const term = countrySearch.trim().toLowerCase()
    const matched = term
      ? countries.filter((country) => country.toLowerCase().includes(term))
      : countries
    return showAllCountries || term ? matched : matched.slice(0, 5)
  }, [countries, countrySearch, showAllCountries])

  // Dynamic faceted counts: each group reflects the query and all other active filter groups.
  const queryMatches = useMemo(
    () => (query.trim() ? records.filter((r) => matchesQuery(r, query)) : records),
    [records, query],
  )

  const recordsForLevelCounts = useMemo(
    () =>
      queryMatches.filter((record) => {
        if (selectedFunding.length > 0) {
          const ft = fundingTypeFor(record.coverage)
          if (!ft || !selectedFunding.includes(ft)) return false
        }
        if (selectedCountries.length > 0 && !selectedCountries.includes(record.country)) {
          return false
        }
        return true
      }),
    [queryMatches, selectedFunding, selectedCountries],
  )

  const recordsForFundingCounts = useMemo(
    () =>
      queryMatches.filter((record) => {
        if (selectedLevels.length > 0 && !selectedLevels.some((l) => record.levels.includes(l))) {
          return false
        }
        if (selectedCountries.length > 0 && !selectedCountries.includes(record.country)) {
          return false
        }
        return true
      }),
    [queryMatches, selectedLevels, selectedCountries],
  )

  const recordsForCountryCounts = useMemo(
    () =>
      queryMatches.filter((record) => {
        if (selectedLevels.length > 0 && !selectedLevels.some((l) => record.levels.includes(l))) {
          return false
        }
        if (selectedFunding.length > 0) {
          const ft = fundingTypeFor(record.coverage)
          if (!ft || !selectedFunding.includes(ft)) return false
        }
        return true
      }),
    [queryMatches, selectedLevels, selectedFunding],
  )

  const filteredRecords = useMemo(() => {
    const base = recordsForCountryCounts.filter((record) => {
      if (selectedCountries.length > 0 && !selectedCountries.includes(record.country)) {
        return false
      }
      return true
    })

    if (sortBy === 'title') {
      return [...base].sort((a, b) => a.title.localeCompare(b.title))
    }
    if (sortBy === 'country') {
      return [...base].sort(
        (a, b) => a.country.localeCompare(b.country) || a.title.localeCompare(b.title),
      )
    }
    return [...base].sort((a, b) => {
      return deadlineOrder(a).localeCompare(deadlineOrder(b)) || a.title.localeCompare(b.title)
    })
  }, [recordsForCountryCounts, selectedCountries, sortBy])

  const activeFilterCount =
    selectedLevels.length + selectedFunding.length + selectedCountries.length
  const hasFilters = Boolean(query.trim() || activeFilterCount > 0)

  function toggleItem<T>(list: T[], value: T, setter: (next: T[]) => void) {
    setter(list.includes(value) ? list.filter((item) => item !== value) : [...list, value])
  }

  function clearAllFilters() {
    setQuery('')
    setSelectedLevels([])
    setSelectedFunding([])
    setSelectedCountries([])
    setCountrySearch('')
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Results update while typing; submitting closes the on-screen keyboard.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  }

  function applyFilters() {
    setMobileFiltersOpen(false)
    document.getElementById('finder-results')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <>
      <div className="herobg">
        <div className="container wrap">
          <div className="hero hero--finder">
            <div className="hero-copy">
              <h1>
                <span className="line">Find Scholarships</span>{' '}
                <span className="line">for Your Global Study Journey</span>
              </h1>
              <p className="lead">
                Discover fully funded and partial scholarships for Bachelor&apos;s, Master&apos;s
                and PhD programs around the world — backed by official sources and transparent
                funding details.
              </p>
            </div>

            <HeroIllustration />
          </div>
        </div>
      </div>

      <div id="finder-workspace" className="container wrap finder-layout">
        {mobileFiltersOpen ? (
          <div
            className="finder-drawer-backdrop"
            aria-hidden="true"
            onClick={() => setMobileFiltersOpen(false)}
          />
        ) : null}

        <aside
          id="finder-filters"
          className={`finder-sidebar card${mobileFiltersOpen ? ' is-open' : ''}`}
          aria-label="Filters"
        >
          <div className="finder-sidebar-head">
            <div className="finder-sidebar-title">
              <FilterIcon />
              <h2>Filters</h2>
            </div>
            <div className="finder-sidebar-actions">
              <button type="button" className="finder-clear-btn small" onClick={clearAllFilters}>
                Clear all
              </button>
              <button
                ref={filterCloseRef}
                type="button"
                className="finder-drawer-close"
                aria-label="Close filters"
                onClick={() => setMobileFiltersOpen(false)}
              >
                <CloseIcon />
              </button>
            </div>
          </div>

          <div className="finder-sidebar-scroll">
            <details className="finder-filter-group" open>
              <summary className="finder-filter-summary">
                <span className="finder-summary-label">
                  <span className="finder-summary-icon">
                    <CapMiniIcon />
                  </span>
                  <span>Study Level</span>
                </span>
              </summary>
              <div className="finder-filter-list">
                {levels.map((level) => {
                  const count = recordsForLevelCounts.filter((r) => r.levels.includes(level)).length
                  const checked = selectedLevels.includes(level)
                  return (
                    <label
                      className={`finder-check-row${checked ? ' is-selected' : ''}`}
                      key={level}
                    >
                      <span className="finder-filter-label">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleItem(selectedLevels, level, setSelectedLevels)}
                        />
                        <span>{level}</span>
                      </span>
                      <span className="finder-count-pill">{count}</span>
                    </label>
                  )
                })}
              </div>
            </details>

            <details className="finder-filter-group" open>
              <summary className="finder-filter-summary">
                <span className="finder-summary-label">
                  <span className="finder-summary-icon">
                    <WalletIcon />
                  </span>
                  <span>Funding Type</span>
                </span>
              </summary>
              <div className="finder-filter-list">
                {FUNDING_TYPES.map((funding) => {
                  const count = recordsForFundingCounts.filter(
                    (r) => fundingTypeFor(r.coverage) === funding,
                  ).length
                  const checked = selectedFunding.includes(funding)
                  const displayLabel = funding === 'Tuition' ? 'Tuition Only' : funding
                  return (
                    <label
                      className={`finder-check-row${checked ? ' is-selected' : ''}`}
                      key={funding}
                    >
                      <span className="finder-filter-label">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleItem(selectedFunding, funding, setSelectedFunding)}
                        />
                        <span>{displayLabel}</span>
                      </span>
                      <span className="finder-count-pill">{count}</span>
                    </label>
                  )
                })}
              </div>
            </details>

            {countries.length > 0 ? (
              <details className="finder-filter-group" open>
                <summary className="finder-filter-summary">
                  <span className="finder-summary-label">
                    <span className="finder-summary-icon">
                      <GlobePinIcon />
                    </span>
                    <span>Destination Country</span>
                  </span>
                </summary>
                <div className="finder-country-search">
                  <SearchIcon />
                  <input
                    type="search"
                    aria-label="Search country"
                    placeholder="Search country..."
                    value={countrySearch}
                    onChange={(event) => setCountrySearch(event.target.value)}
                  />
                </div>
                <div className="finder-filter-list">
                  {visibleCountries.map((country) => {
                    const count = recordsForCountryCounts.filter((r) => r.country === country).length
                    const checked = selectedCountries.includes(country)
                    return (
                      <label
                        className={`finder-check-row${checked ? ' is-selected' : ''}`}
                        key={country}
                      >
                        <span className="finder-filter-label">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              toggleItem(selectedCountries, country, setSelectedCountries)
                            }
                          />
                          <span className="finder-flag" aria-hidden="true">
                            {countryFlag(country)}
                          </span>
                          <span>{country}</span>
                        </span>
                        <span className="finder-count-pill">{count}</span>
                      </label>
                    )
                  })}
                </div>
                {countries.length > 5 && !countrySearch.trim() ? (
                  <button
                    type="button"
                    className="finder-show-more small"
                    onClick={() => setShowAllCountries((prev) => !prev)}
                  >
                    {showAllCountries ? 'Show less ▴' : 'Show more ▾'}
                  </button>
                ) : null}
              </details>
            ) : null}
          </div>

          <div className="finder-sidebar-footer">
            <button type="button" className="btn btn-primary finder-apply-btn" onClick={applyFilters}>
              Apply Filters ({filteredRecords.length})
            </button>
          </div>
        </aside>

        <section id="finder-results" className="finder-results card finder-results-shell" inert={mobileFiltersOpen}>
          <form className="search finder-search-inline" role="search" onSubmit={submitSearch}>
            <div className="search-input-wrap">
              <SearchIcon />
              <input
                name="q"
                enterKeyHint="search"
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
              <button
                ref={filterTriggerRef}
                type="button"
                className="btn btn-secondary finder-mobile-trigger"
                aria-controls="finder-filters"
                aria-expanded={mobileFiltersOpen}
                onClick={() => setMobileFiltersOpen(true)}
              >
                <FilterIcon />
                <span>Filters</span>
                {activeFilterCount > 0 ? (
                  <span className="finder-active-badge">{activeFilterCount}</span>
                ) : null}
              </button>
              <p className="finder-count-text">
                <strong>{filteredRecords.length}</strong>{' '}
                {filteredRecords.length === 1 ? 'scholarship found' : 'scholarships found'}
              </p>
              {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
            </div>

            <div className="finder-toolbar-right">
              <label className="finder-sort">
                <span className="small muted">Sort by:</span>
                <select
                  aria-label="Sort scholarships"
                  value={sortBy}
                  onChange={(event) => setSortBy(event.target.value as SortOption)}
                >
                  <option value="deadline">Deadline (Soonest)</option>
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
          </div>

          {records.length === 0 ? (
            <div className="state state-empty">
              <h3>No published scholarships yet</h3>
              <p className="muted">
                Only scholarships that passed our evidence checks are listed. Records appear here as
                they are published.
              </p>
            </div>
          ) : filteredRecords.length === 0 ? (
            <div className="state state-empty">
              <h3>No scholarships match these filters</h3>
              <p className="muted">Try removing one of your selected filters or clearing your search.</p>
              {hasFilters ? (
                <button type="button" className="btn btn-primary" onClick={clearAllFilters}>
                  Clear filters
                </button>
              ) : null}
            </div>
          ) : (
            <div className={viewMode === 'list' ? 'finder-card-list' : 'finder-card-grid'}>
              {filteredRecords.map((record) => (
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
