// AceOS Logo: letter "A" whose crossbar is a small voice waveform, plus the "AceOS" wordmark.
export function Logo({ compact = false }) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg
        width="26"
        height="26"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        {/* Outer A legs */}
        <path
          d="M5 24L14 4L23 24"
          stroke="var(--accent)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Voice waveform crossbar inside the A */}
        <path
          d="M9.5 17.5H11L12.5 14.5L14 19.5L15.5 15.5L17 17.5H18.5"
          stroke="var(--accent)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      {!compact && (
        <span className="font-display text-[20px] font-bold tracking-tight text-text">
          AceOS
        </span>
      )}
    </span>
  )
}
