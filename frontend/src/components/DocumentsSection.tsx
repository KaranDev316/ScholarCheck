import { useEffect, useMemo, useState } from 'react'

import type { Scholarship } from '../data/types'
import { UnknownBadge } from './UnknownBadge'

interface DocumentsSectionProps {
  record: Scholarship
}

interface DocumentItem {
  id: string
  title: string
  subtitle: string
  details: string
  status: 'required' | 'confirm'
  icon: 'doc' | 'academic' | 'id' | 'language' | 'supervisor' | 'form'
}

function DocIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M6 2.5H12.5L16 6V16C16 16.83 15.33 17.5 14.5 17.5H6C5.17 17.5 4.5 16.83 4.5 16V4C4.5 3.17 5.17 2.5 6 2.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M7.5 10H12.5M7.5 13H11" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function AcademicIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 3.5L2.5 7.4L10 11.3L16 8.2V13H17.5V7.4L10 3.5Z" fill="currentColor" />
      <path
        d="M5.5 10.3V13.7C5.5 14.9 7.5 16 10 16C12.5 16 14.5 14.9 14.5 13.7V10.3L10 12.7L5.5 10.3Z"
        fill="currentColor"
        opacity="0.85"
      />
    </svg>
  )
}

function IdCardIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="7.2" r="2.7" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M4.5 16C5 13.4 7.1 11.8 10 11.8C12.9 11.8 15 13.4 15.5 16"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  )
}

function LanguageIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M3.5 5.5H11.5M7.5 3.5V5.5M9.5 5.5C9 8.5 7 11.5 4 13.5M5.5 8.5C6.8 10.2 8.4 11.7 10.5 12.8M11.5 16L14.2 9.5L17 16M12.3 14H16.2"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function SupervisorIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="7.5" cy="7" r="2.5" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M3 15.5C3.4 13.1 5.1 11.7 7.5 11.7C9.9 11.7 11.6 13.1 12 15.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <circle cx="13.8" cy="7.8" r="2" stroke="currentColor" strokeWidth="1.5" />
      <path d="M14.3 12C15.8 12.4 16.8 13.6 17 15.2" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function ChecklistIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="4" y="3.5" width="12" height="14" rx="2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M7.5 2.5H12.5V5H7.5V2.5Z" fill="var(--surface)" stroke="currentColor" strokeWidth="1.5" />
      <path d="M7 9.5L8.7 11.2L12.5 7.6M7 13.8H12.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function BulbIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 3C6.96 3 4.5 5.35 4.5 8.25C4.5 10.1 5.5 11.7 7 12.6V14.5C7 15.05 7.45 15.5 8 15.5H12C12.55 15.5 13 15.05 13 14.5V12.6C14.5 11.7 15.5 10.1 15.5 8.25C15.5 5.35 13.04 3 10 3Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M8.2 17.5H11.8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

function LayersIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 3L2.5 7L10 11L17.5 7L10 3Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M2.5 10.5L10 14.5L17.5 10.5M2.5 14L10 18L17.5 14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function TipCheckIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden="true" className="doc-tip-check">
      <circle cx="10" cy="10" r="8" fill="currentColor" />
      <path d="M6.8 10.2L9 12.4L13.5 7.8" stroke="#FFFFFF" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function ItemIcon({ type }: { type: DocumentItem['icon'] }) {
  switch (type) {
    case 'academic':
      return <AcademicIcon />
    case 'id':
      return <IdCardIcon />
    case 'language':
      return <LanguageIcon />
    case 'supervisor':
      return <SupervisorIcon />
    default:
      return <DocIcon />
  }
}

function deriveDocuments(record: Scholarship): DocumentItem[] {
  const items: DocumentItem[] = []
  const statements = [
    ...record.eligibility.map((e) => e.statement),
    record.application.note ?? '',
  ].join(' ')

  if (/admission|offer of admission/i.test(statements)) {
    const match = record.eligibility.find((e) => /admission/i.test(e.statement))
    items.push({
      id: 'admission-docs',
      title: 'Admission Application / Offer',
      subtitle: 'Required admission documentation or offer of admission from the host institution.',
      details:
        match?.statement ??
        'Submit all required admission documentation by the host institution deadline.',
      status: 'required',
      icon: 'academic',
    })
  }

  if (/scholarship application form/i.test(statements)) {
    const match = record.eligibility.find((e) => /scholarship application form/i.test(e.statement))
    items.push({
      id: 'scholarship-form',
      title: 'Scholarship Application Form',
      subtitle: 'Official scholarship application submitted by the published round deadline.',
      details: match?.statement ?? 'Submit the scholarship application form by the published deadline.',
      status: 'required',
      icon: 'form',
    })
  }

  if (/supervisor/i.test(statements)) {
    const match = record.eligibility.find((e) => /supervisor/i.test(e.statement))
    items.push({
      id: 'supervisor-support',
      title: 'Supervisor Agreement Evidence',
      subtitle: 'Written confirmation from an academic staff member agreeing to supervise your research.',
      details:
        match?.statement ??
        'Provide evidence from an academic staff member who agrees to supervise your research.',
      status: 'required',
      icon: 'supervisor',
    })
  }

  if (/caq|study permit|visa/i.test(statements)) {
    const match = record.eligibility.find((e) => /caq|study permit|visa/i.test(e.statement))
    items.push({
      id: 'study-permits',
      title: 'Study Permit / Immigration Authorization',
      subtitle: 'Valid study permit and regional authorization (e.g., CAQ) for the programme terms.',
      details: match?.statement ?? 'Hold valid study permits for every term of the programme.',
      status: 'required',
      icon: 'id',
    })
  }

  if (/english|language/i.test(statements)) {
    const match = record.eligibility.find((e) => /english|language/i.test(e.statement))
    items.push({
      id: 'language-proof',
      title: 'English Language Proficiency Proof',
      subtitle: 'Official test scores or accepted proof meeting the provider’s language threshold.',
      details:
        match?.statement ??
        'International applicants must meet the English language requirements by the closing date.',
      status: 'required',
      icon: 'language',
    })
  }

  if (/registered in a doctoral|enrolled/i.test(statements)) {
    const match = record.eligibility.find((e) => /registered|enrolled/i.test(e.statement))
    items.push({
      id: 'enrolment-proof',
      title: 'Proof of Programme Registration / Enrolment',
      subtitle: 'Documentation confirming current or commencing enrolment in an eligible degree.',
      details:
        match?.statement ??
        'Confirm your registration or eligibility to enrol at the host institution.',
      status: 'required',
      icon: 'academic',
    })
  }

  if (/academic|transcript|high distinction|80%|research experience/i.test(statements)) {
    const match = record.eligibility.find((e) =>
      /academic|high distinction|80%|research experience/i.test(e.statement),
    )
    items.push({
      id: 'academic-transcripts',
      title: 'Academic Transcripts & Research Record',
      subtitle: 'Official transcripts and evidence of prior academic achievement or research.',
      details:
        match?.statement ??
        'Prepare official transcripts from your qualifying degree(s) and research outputs.',
      status: 'required',
      icon: 'academic',
    })
  }

  // Always include standard items to confirm with the provider when not already listed
  if (!items.some((item) => item.id === 'academic-transcripts')) {
    items.push({
      id: 'academic-transcripts',
      title: 'Academic Transcripts & Degree Certificates',
      subtitle: 'Official transcripts and degree certificates from previous studies.',
      details:
        'Not explicitly itemized in the retained excerpt. Confirm required formats and certified translations on the official provider page.',
      status: 'confirm',
      icon: 'academic',
    })
  }

  items.push({
    id: 'research-proposal',
    title: 'Research Proposal / Statement of Purpose',
    subtitle: 'Outline of your proposed research topic, methodology, and academic goals.',
    details:
      'Confirm page limits, formatting rules, and whether a separate research proposal is required on the official provider page.',
    status: 'confirm',
    icon: 'doc',
  })

  items.push({
    id: 'reference-letters',
    title: 'Academic Reference Letters',
    subtitle: 'Letters of recommendation from professors or research supervisors.',
    details:
      'Confirm how many referees are required and whether letters must be submitted directly through the provider portal.',
    status: 'confirm',
    icon: 'supervisor',
  })

  return items
}

export function DocumentsSection({ record }: DocumentsSectionProps) {
  const documents = useMemo(() => deriveDocuments(record), [record])
  const storageKey = `scholarcheck.docs.${record.id}`

  const [expandedIds, setExpandedIds] = useState<string[]>([])
  const [checkedIds, setCheckedIds] = useState<string[]>(() => {
    try {
      const saved = window.localStorage.getItem(storageKey)
      if (!saved) return []
      const parsed: unknown = JSON.parse(saved)
      return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : []
    } catch {
      return []
    }
  })

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(checkedIds))
    } catch {
      // Ignore storage quota or private-mode errors
    }
  }, [storageKey, checkedIds])

  const completedCount = documents.filter((doc) => checkedIds.includes(doc.id)).length
  const progressPercent = documents.length > 0 ? Math.round((completedCount / documents.length) * 100) : 0

  function toggleExpanded(id: string) {
    setExpandedIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  }

  function toggleChecked(id: string) {
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  }

  return (
    <div className="detail-docs-grid">
      <div className="detail-docs-main">
        <section className="card detail-docs-card">
          <div className="detail-docs-header">
            <span className="detail-docs-header-icon">
              <DocIcon />
            </span>
            <div>
              <h2>Required Documents</h2>
              <p className="small muted">
                Documents referenced in the official requirements, plus common items to confirm on
                the provider&apos;s page.
              </p>
            </div>
          </div>

          <div className="detail-docs-list">
            {documents.map((doc) => {
              const isOpen = expandedIds.includes(doc.id)
              return (
                <div className="doc-row-card" key={doc.id}>
                  <button
                    type="button"
                    className="doc-row-trigger"
                    aria-expanded={isOpen}
                    onClick={() => toggleExpanded(doc.id)}
                  >
                    <span className="doc-row-icon">
                      <ItemIcon type={doc.icon} />
                    </span>
                    <span className="doc-row-copy">
                      <span className="doc-row-title">{doc.title}</span>
                      <span className="small muted">{doc.subtitle}</span>
                    </span>
                    <span className="doc-row-right">
                      {doc.status === 'required' ? (
                        <span className="doc-pill doc-pill--required">Required</span>
                      ) : (
                        <UnknownBadge label="Confirm with provider" />
                      )}
                      <span className={`elig-chevron${isOpen ? ' elig-chevron--open' : ''}`} aria-hidden="true">
                        ▾
                      </span>
                    </span>
                  </button>
                  {isOpen ? (
                    <div className="doc-row-body small muted">{doc.details}</div>
                  ) : null}
                </div>
              )
            })}
          </div>

          <details className="doc-additional-card">
            <summary className="doc-additional-summary">
              <span className="doc-row-icon">
                <LayersIcon />
              </span>
              <span className="doc-row-copy">
                <span className="doc-row-title">Additional Documents (If Applicable)</span>
                <span className="small muted">
                  Documents sometimes requested in special cases (e.g., publications, CV, portfolio,
                  certified translations).
                </span>
              </span>
            </summary>
            <div className="doc-additional-body small muted">
              <p>
                Always verify the exact document checklist, file formats, and deadline rules on{' '}
                <a href={record.links.requirements} target="_blank" rel="noreferrer">
                  the official requirements page
                </a>
                .
              </p>
            </div>
          </details>
        </section>
      </div>

      <aside className="detail-docs-side" aria-label="Document checklist and tips">
        <div className="card doc-checklist-card">
          <div className="detail-card-head">
            <span className="detail-card-icon">
              <ChecklistIcon />
            </span>
            <div>
              <h3>Document Checklist</h3>
              <p className="small muted">Track your document preparation progress.</p>
            </div>
          </div>

          <div className="doc-progress-row">
            <div
              className="doc-progress-track"
              role="progressbar"
              aria-label="Document preparation progress"
              aria-valuenow={completedCount}
              aria-valuemin={0}
              aria-valuemax={documents.length}
            >
              <div className="doc-progress-fill" style={{ width: `${progressPercent}%` }} />
            </div>
            <span className="small muted doc-progress-label">
              {completedCount} of {documents.length} completed
            </span>
          </div>

          <div className="doc-checklist-items">
            {documents.map((doc) => {
              const checked = checkedIds.includes(doc.id)
              return (
                <label className={`doc-check-item${checked ? ' is-done' : ''}`} key={doc.id}>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleChecked(doc.id)}
                  />
                  <span>{doc.title}</span>
                </label>
              )
            })}
          </div>
        </div>

        <div className="card doc-tips-card">
          <div className="detail-card-head">
            <span className="detail-card-icon">
              <BulbIcon />
            </span>
            <h3>Document Tips</h3>
          </div>
          <ul className="doc-tips-list small">
            <li>
              <TipCheckIcon />
              <span>Use clear, high-quality scans in PDF format.</span>
            </li>
            <li>
              <TipCheckIcon />
              <span>Combine multi-page transcripts or certificates into a single PDF.</span>
            </li>
            <li>
              <TipCheckIcon />
              <span>Check whether certified translations are required for non-English documents.</span>
            </li>
            <li>
              <TipCheckIcon />
              <span>Confirm exact file-size limits and templates on the official portal.</span>
            </li>
          </ul>
        </div>
      </aside>
    </div>
  )
}
