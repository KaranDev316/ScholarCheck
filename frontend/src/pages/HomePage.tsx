import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { TagChip } from '../components/Chips'
import { UnknownBadge } from '../components/UnknownBadge'
import { availableCountries, matchesQuery } from '../data/filters'
import { formatAward, formatDate, formatDeadline } from '../data/format'
import { fundingTypeFor } from '../data/funding'
import {
  FUNDING_TYPES,
  type FundingType,
  type Scholarship,
  type StudyLevel,
} from '../data/types'
import { scholarshipHref } from '../routing/routes'

interface HomePageProps {
  records: readonly Scholarship[]
  isDevelopment: boolean
}

type SortOption = 'deadline' | 'title' | 'country'

const PRIMARY_LEVELS: readonly StudyLevel[] = ["Bachelor's", "Master's", 'PhD']

const COUNTRY_FLAGS: Record<string, string> = {
  australia: '🇦🇺',
  canada: '🇨🇦',
  china: '🇨🇳',
  france: '🇫🇷',
  germany: '🇩🇪',
  japan: '🇯🇵',
  netherlands: '🇳🇱',
  'new zealand': '🇳🇿',
  singapore: '🇸🇬',
  'south korea': '🇰🇷',
  sweden: '🇸🇪',
  switzerland: '🇨🇭',
  'united kingdom': '🇬🇧',
  uk: '🇬🇧',
  'united states': '🇺🇸',
  usa: '🇺🇸',
}

function countryFlag(country: string): string {
  return COUNTRY_FLAGS[country.trim().toLowerCase()] ?? '🌍'
}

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

function CalendarIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="4.5" width="14" height="12.5" rx="2.2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M3 8.5H17M6.5 2.5V5.5M13.5 2.5V5.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function UsersIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="8" cy="7" r="2.75" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M3.25 16C3.6 13.4 5.5 11.75 8 11.75C10.5 11.75 12.4 13.4 12.75 16"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <circle cx="13.75" cy="8" r="2" stroke="currentColor" strokeWidth="1.5" />
      <path d="M14.5 12.1C16 12.5 17 13.8 17.25 15.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function BookmarkIcon({ filled }: { filled: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M5.5 3.5H14.5C15.05 3.5 15.5 3.95 15.5 4.5V16.75L10 13.5L4.5 16.75V4.5C4.5 3.95 4.95 3.5 5.5 3.5Z"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function InstitutionIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.5L2.5 6.25V7.75H17.5V6.25L10 2.5ZM4.5 9.25V14.75H6.5V9.25H4.5ZM9 9.25V14.75H11V9.25H9ZM13.5 9.25V14.75H15.5V9.25H13.5ZM2.5 16.25V17.75H17.5V16.25H2.5Z"
        fill="currentColor"
      />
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

function countryTheme(country: string): { code: string; tone: string } {
  const normalized = country.trim().toLowerCase()
  if (normalized === 'canada') return { code: 'CA', tone: 'ca' }
  if (normalized === 'australia') return { code: 'AU', tone: 'au' }
  if (normalized === 'germany') return { code: 'DE', tone: 'de' }
  if (normalized === 'united kingdom' || normalized === 'uk') return { code: 'UK', tone: 'uk' }
  if (normalized === 'united states' || normalized === 'usa') return { code: 'US', tone: 'us' }
  return { code: country.slice(0, 2).toUpperCase(), tone: 'default' }
}

function providerMonogram(provider: string): string {
  const words = provider
    .replace(/[()]/g, ' ')
    .split(/\s+/)
    .filter((w) => w.length > 2 && !['the', 'and', 'for', 'of'].includes(w.toLowerCase()))
  return (words[0]?.[0] ?? 'S').toUpperCase() + (words[1]?.[0] ?? 'C').toUpperCase()
}

export function HomePage({ records, isDevelopment }: HomePageProps) {
  const [query, setQuery] = useState('')
  const [selectedLevels, setSelectedLevels] = useState<StudyLevel[]>([])
  const [selectedFunding, setSelectedFunding] = useState<FundingType[]>([])
  const [selectedCountries, setSelectedCountries] = useState<string[]>([])
  const [countrySearch, setCountrySearch] = useState('')
  const [showAllCountries, setShowAllCountries] = useState(false)
  const [sortBy, setSortBy] = useState<SortOption>('deadline')
  const [viewMode, setViewMode] = useState<'list' | 'grid'>('list')
  const [savedIds, setSavedIds] = useState<string[]>([])
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false)

  useEffect(() => {
    if (!mobileFiltersOpen) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setMobileFiltersOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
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
      const aDate = a.deadline?.type === 'fixed' && a.deadline.date ? a.deadline.date : '9999-99-99'
      const bDate = b.deadline?.type === 'fixed' && b.deadline.date ? b.deadline.date : '9999-99-99'
      return aDate.localeCompare(bDate) || a.title.localeCompare(b.title)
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

        <section id="finder-results" className="finder-results card finder-results-shell">
          <form className="search finder-search-inline" role="search" onSubmit={submitSearch}>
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
              <button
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
                  <option value="deadline">Deadline (Earliest)</option>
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
              {filteredRecords.map((record) => {
                const href = scholarshipHref(record.id)
                const fundingType = fundingTypeFor(record.coverage)
                const theme = countryTheme(record.country)
                const monogram = providerMonogram(record.provider)
                const deadline = formatDeadline(record.deadline)
                const award = record.headline
                  ? formatAward(
                      record.headline.amount,
                      record.headline.currency !== undefined
                        ? record.headline.currency
                        : record.currency,
                      record.headline.basis,
                    )
                  : null
                const isSaved = savedIds.includes(record.id)

                return (
                  <article
                    key={record.id}
                    className={`finder-card finder-card--${viewMode}`}
                  >
                    <a
                      className={`scholarship-thumb scholarship-thumb--${theme.tone}`}
                      href={href}
                      tabIndex={-1}
                      aria-hidden="true"
                    >
                      <span className="scholarship-thumb-code">{theme.code}</span>
                      <span className="scholarship-thumb-monogram">{monogram}</span>
                      <svg
                        className="scholarship-thumb-art"
                        viewBox="0 0 160 112"
                        fill="none"
                        aria-hidden="true"
                      >
                        <circle cx="132" cy="24" r="34" fill="currentColor" opacity="0.12" />
                        <path
                          d="M22 92H138M38 92V56L80 36L122 56V92M56 92V68H68V92M92 92V68H104V92M74 62H86V74H74V62Z"
                          stroke="currentColor"
                          strokeWidth="2.5"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          opacity="0.28"
                        />
                      </svg>
                    </a>

                    <div className="finder-card-body">
                      <h3 className="finder-card-title">
                        <a href={href}>{record.title}</a>
                      </h3>

                      <div className="meta small muted scholarship-card-meta">
                        <span className="meta-item">
                          <GlobePinIcon />
                          <span>{record.country}</span>
                        </span>
                        <span aria-hidden="true" className="meta-sep">
                          |
                        </span>
                        <span className="meta-item">
                          <InstitutionIcon />
                          <span>{record.provider}</span>
                        </span>
                      </div>

                      <div className="tags">
                        {fundingType === 'Fully funded' ? (
                          <span className="tag tag-fully-funded">Fully funded</span>
                        ) : fundingType ? (
                          <TagChip>{fundingType}</TagChip>
                        ) : null}
                        {record.levels.map((level) => (
                          <span className="tag tag-level" key={level}>
                            <CapMiniIcon />
                            <span>{level}</span>
                          </span>
                        ))}
                        {record.tags.map((tag) => (
                          <TagChip key={tag}>{tag}</TagChip>
                        ))}
                      </div>

                      <p className="finder-card-summary small muted">{record.summary}</p>
                    </div>

                    <div className="finder-card-right">
                      <div className="finder-card-right-top">
                        <div className="finder-meta-block">
                          <span className="finder-meta-icon">
                            <CalendarIcon />
                          </span>
                          <div>
                            <div className="finder-meta-label">Deadline</div>
                            <div className="finder-meta-value">
                              {deadline.text ?? deadline.badgeLabel}
                            </div>
                          </div>
                        </div>
                        <button
                          type="button"
                          className={`finder-bookmark-btn${isSaved ? ' is-saved' : ''}`}
                          aria-label={isSaved ? `Remove ${record.title} from saved` : `Save ${record.title}`}
                          aria-pressed={isSaved}
                          onClick={() => toggleItem(savedIds, record.id, setSavedIds)}
                        >
                          <BookmarkIcon filled={isSaved} />
                        </button>
                      </div>

                      <div className="finder-meta-block">
                        <span className="finder-meta-icon">
                          <UsersIcon />
                        </span>
                        <div>
                          <div className="finder-meta-label">
                            {award ? (record.headline?.component ?? 'Award') : 'Source check'}
                          </div>
                          <div className="finder-meta-subvalue">
                            {award
                              ? award.amountText
                              : record.sourceCheck
                                ? `Checked ${formatDate(record.sourceCheck.checkedAt)}`
                                : 'Not source checked yet'}
                          </div>
                        </div>
                      </div>

                      <a className="btn btn-pill-outline finder-view-btn" href={href}>
                        View Details <span aria-hidden="true">→</span>
                      </a>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </section>
      </div>
    </>
  )
}
