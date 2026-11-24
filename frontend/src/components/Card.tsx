import { formatAward, formatComponentLabel, formatDate } from '../data/format'
import { fundingTypeFor } from '../data/funding'
import type { Scholarship } from '../data/types'
import { scholarshipHref } from '../routing/routes'
import { TagChip } from './Chips'
import { UnknownBadge } from './UnknownBadge'

export interface CardProps {
  record: Scholarship
  isDevelopment: boolean
  layout?: 'grid' | 'list'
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

function VerifiedCheckIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="8" stroke="currentColor" strokeWidth="1.75" />
      <path
        d="M6.75 10.25L8.9 12.4L13.5 7.8"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function CapMiniIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 3L2 7.2L10 11.4L16.5 8V13H18V7.2L10 3Z" fill="currentColor" />
      <path
        d="M5 10.2V13.8C5 15.1 7.2 16.4 10 16.4C12.8 16.4 15 15.1 15 13.8V10.2L10 12.8L5 10.2Z"
        fill="currentColor"
        opacity="0.85"
      />
    </svg>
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

export function Card({ record, isDevelopment, layout = 'grid' }: CardProps) {
  const fundingType = fundingTypeFor(record.coverage)
  const href = scholarshipHref(record.id)
  const award = record.headline
    ? formatAward(
        record.headline.amount,
        record.headline.currency !== undefined ? record.headline.currency : record.currency,
        record.headline.basis,
      )
    : null
  const componentLabel = record.headline
    ? formatComponentLabel(record.headline.component, record.headline.basis)
    : null
  const theme = countryTheme(record.country)
  const monogram = providerMonogram(record.provider)

  return (
    <article className={`card scholarship-card scholarship-card--${layout}`}>
      {layout === 'list' ? (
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
      ) : null}

      <div className="scholarship-card-main">
        <h3 className="title">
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
          {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
        </div>
      </div>

      <div className="scholarship-card-side">
        <div className="headline-award">
          {award ? (
            <>
              {componentLabel ? <div className="amount-label">{componentLabel}</div> : null}
              <div
                className={`amt amount-value${award.currencyNote ? ' amount-value-unconfirmed' : ''}`}
              >
                {award.amountText}
              </div>
              {award.qualifierText ? (
                <div className="muted small amount-basis">{award.qualifierText}</div>
              ) : null}
              {award.currencyNote ? (
                <div className="muted small award-note">{award.currencyNote}</div>
              ) : null}
            </>
          ) : (
            <div className="ph">Amount not stated in the source</div>
          )}
        </div>

        <div className="foot">
          <div className="small muted checkedline">
            <VerifiedCheckIcon />
            <span>
              {record.sourceCheck
                ? `Source checked ${formatDate(record.sourceCheck.checkedAt)}`
                : 'Not source checked yet'}
            </span>
          </div>
          <a className="btn btn-pill-outline scholarship-card-cta" href={href}>
            See scholarship details <span aria-hidden="true">→</span>
          </a>
        </div>
      </div>
    </article>
  )
}
