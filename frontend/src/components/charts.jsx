// Pure inline SVG charts using AceOS CSS variables (terracotta, sand, sage, neutral-tint).

export function ReadinessRing({ percentage = 62, size = 84 }) {
  const strokeWidth = 9
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const clamped = Math.min(100, Math.max(0, percentage))
  const offset = circumference - (clamped / 100) * circumference

  return (
    <div className="relative inline-flex items-center justify-center shrink-0">
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        role="img"
        aria-label={`Exam readiness ${clamped}%`}
      >
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="var(--neutral-tint)"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="var(--accent)"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <span className="absolute font-display text-lg font-bold text-text">
        {clamped}%
      </span>
    </div>
  )
}

export function QuizLineChart({ data = [] }) {
  const width = 280
  const height = 148
  const padLeft = 28
  const padRight = 14
  const padTop = 14
  const padBottom = 26
  const chartW = width - padLeft - padRight
  const chartH = height - padTop - padBottom

  const points = data.map((d, idx) => {
    const x =
      data.length > 1
        ? padLeft + (idx / (data.length - 1)) * chartW
        : padLeft + chartW / 2
    const y = padTop + ((100 - d.score) / 100) * chartH
    return { ...d, x, y }
  })

  const polylinePoints = points.map((p) => `${p.x},${p.y}`).join(' ')
  const summaryText = data.map((d) => `${d.label}: ${d.score}`).join(', ')

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-auto"
      role="img"
      aria-label={`Quiz performance line chart. ${summaryText}`}
    >
      {/* Horizontal gridlines at 0, 50, 100 */}
      {[0, 50, 100].map((val) => {
        const y = padTop + ((100 - val) / 100) * chartH
        return (
          <g key={val}>
            <line
              x1={padLeft}
              y1={y}
              x2={width - padRight}
              y2={y}
              stroke="var(--border)"
              strokeWidth="1"
            />
            <text
              x={padLeft - 6}
              y={y + 3}
              textAnchor="end"
              fill="var(--text-muted)"
              fontSize="10"
            >
              {val}
            </text>
          </g>
        )
      })}

      {/* Line */}
      {points.length > 1 && (
        <polyline
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={polylinePoints}
        />
      )}

      {/* Dots & labels */}
      {points.map((p) => (
        <g key={p.label}>
          <circle
            cx={p.x}
            cy={p.y}
            r="4"
            fill="var(--accent)"
            stroke="var(--surface)"
            strokeWidth="1.5"
          >
            <title>{`${p.label}: ${p.score}%`}</title>
          </circle>
          <text
            x={p.x}
            y={height - 6}
            textAnchor="middle"
            fill="var(--text-muted)"
            fontSize="10"
          >
            {p.label}
          </text>
        </g>
      ))}
    </svg>
  )
}

export function StudyTimeBarChart({ days = [] }) {
  const maxHours = Math.max(3.5, ...days.map((d) => d.hours))
  const width = 280
  const height = 148
  const padX = 12
  const padTop = 14
  const padBottom = 26
  const chartH = height - padTop - padBottom
  const slotW = (width - padX * 2) / Math.max(1, days.length)
  const barW = Math.min(24, slotW * 0.62)

  const summaryText = days.map((d) => `${d.day} ${d.hours}h`).join(', ')

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-auto"
      role="img"
      aria-label={`Weekly study time bar chart. ${summaryText}`}
    >
      {days.map((d, i) => {
        const barH = Math.max(6, (d.hours / maxHours) * chartH)
        const x = padX + i * slotW + (slotW - barW) / 2
        const y = padTop + (chartH - barH)
        return (
          <g key={d.day}>
            <rect
              x={x}
              y={y}
              width={barW}
              height={barH}
              rx="4"
              fill={d.isBest ? 'var(--accent)' : 'var(--sand)'}
            >
              <title>{`${d.day}: ${d.hours} hours`}</title>
            </rect>
            <text
              x={x + barW / 2}
              y={height - 6}
              textAnchor="middle"
              fill={d.isBest ? 'var(--text)' : 'var(--text-muted)'}
              fontWeight={d.isBest ? '600' : '400'}
              fontSize="10"
            >
              {d.day}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function ConfidenceGroupedChart({ topics = [] }) {
  const width = 280
  const height = 136
  const padX = 12
  const padTop = 12
  const padBottom = 24
  const chartH = height - padTop - padBottom
  const groupW = (width - padX * 2) / Math.max(1, topics.length)
  const barW = Math.min(18, groupW * 0.32)
  const gap = 4

  const summaryText = topics
    .map((t) => `${t.topic}: confidence ${t.confidence}%, actual ${t.actual}%`)
    .join('; ')

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-auto"
      role="img"
      aria-label={`Confidence versus actual performance chart. ${summaryText}`}
    >
      {topics.map((t, i) => {
        const centerX = padX + i * groupW + groupW / 2
        const confH = (t.confidence / 100) * chartH
        const actH = (t.actual / 100) * chartH
        return (
          <g key={t.topic}>
            <rect
              x={centerX - barW - gap / 2}
              y={padTop + (chartH - confH)}
              width={barW}
              height={confH}
              rx="3"
              fill="var(--sand)"
            >
              <title>{`${t.topic} Confidence: ${t.confidence}%`}</title>
            </rect>
            <rect
              x={centerX + gap / 2}
              y={padTop + (chartH - actH)}
              width={barW}
              height={actH}
              rx="3"
              fill="var(--accent)"
            >
              <title>{`${t.topic} Actual: ${t.actual}%`}</title>
            </rect>
            <text
              x={centerX}
              y={height - 6}
              textAnchor="middle"
              fill="var(--text-muted)"
              fontSize="10"
            >
              {t.topic}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
