export type HeaderSection = 'home' | 'explore'

function BrandMark() {
  return (
    <svg
      className="brand-mark"
      width="28"
      height="28"
      viewBox="0 0 28 28"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M14 4L2 10.2L14 16.4L23.5 11.45V18.5H26V10.2L14 4Z"
        fill="currentColor"
      />
      <path
        d="M6.5 14.4V19.6C6.5 21.6 9.85 23.5 14 23.5C18.15 23.5 21.5 21.6 21.5 19.6V14.4L14 18.3L6.5 14.4Z"
        fill="currentColor"
        opacity="0.88"
      />
    </svg>
  )
}

export function SiteHeader({ current }: { current: HeaderSection }) {
  return (
    <header className="top site-header">
      <div className="container wrap">
        <a className="brand" href="#home">
          <BrandMark />
          <span>ScholarCheck</span>
        </a>
        <nav aria-label="Main">
          <a href="#home" aria-current={current === 'home' ? 'page' : undefined}>
            Home
          </a>
          <a href="#explore" aria-current={current === 'explore' ? 'page' : undefined}>
            Find scholarships
          </a>
        </nav>
      </div>
    </header>
  )
}
