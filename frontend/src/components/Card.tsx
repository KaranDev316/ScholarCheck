import { formatAward, formatDate, formatDeadline } from '../data/format'
import { fundingTypeFor } from '../data/funding'
import type { Scholarship } from '../data/types'
import { scholarshipHref } from '../routing/routes'
import { TagChip } from './Chips'
import { UnknownBadge } from './UnknownBadge'

export interface CardProps {
  record: Scholarship
  isDevelopment: boolean
  layout?: 'grid' | 'list'
  /** Only render the bookmark control for authenticated students. */
  showBookmark?: boolean
  isSaved?: boolean
  onToggleSave?: (id: string) => void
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

function CalendarIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="4.5" width="14" height="12.5" rx="2.2" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M3 8.5H17M6.5 2.5V5.5M13.5 2.5V5.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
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
      <path
        d="M14.5 12.1C16 12.5 17 13.8 17.25 15.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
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

export function Card({
  record,
  isDevelopment,
  layout = 'list',
  showBookmark = false,
  isSaved = false,
  onToggleSave,
}: CardProps) {
  const fundingType = fundingTypeFor(record.coverage)
  const href = scholarshipHref(record.id)
  const deadline = formatDeadline(record.deadline)
  const award = record.headline
    ? formatAward(
        record.headline.amount,
        record.headline.currency !== undefined ? record.headline.currency : record.currency,
        record.headline.basis,
      )
    : null

  return (
    <article className={`finder-card finder-card--${layout}`}>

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
          {isDevelopment ? <UnknownBadge label="Development preview" /> : null}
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
              <div className="finder-meta-value">{deadline.text ?? deadline.badgeLabel}</div>
            </div>
          </div>
          {showBookmark && onToggleSave ? (
            <button
              type="button"
              className={`finder-bookmark-btn${isSaved ? ' is-saved' : ''}`}
              aria-label={isSaved ? `Remove ${record.title} from saved` : `Save ${record.title}`}
              aria-pressed={isSaved}
              onClick={() => onToggleSave(record.id)}
            >
              <BookmarkIcon filled={isSaved} />
            </button>
          ) : null}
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
}
