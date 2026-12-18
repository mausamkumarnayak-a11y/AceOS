// Semantic pill for the five tracked cognitive error types and status tags.
const ERROR_STYLES = {
  Misconception: 'bg-warning-tint text-warning-text',
  'Memory lapse': 'bg-warning-tint text-warning-text',
  'Careless slip': 'bg-neutral-tint text-neutral-text',
  'Incomplete reasoning': 'bg-warning-tint text-warning-text',
  Incomplete: 'bg-warning-tint text-warning-text',
  Overconfidence: 'bg-accent-tint text-accent-deep',
  'Forgotten 4 times': 'bg-warning-tint text-warning-text',
}

export function ErrorTypePill({ type, className = '' }) {
  const tone = ERROR_STYLES[type] || 'bg-warning-tint text-warning-text'
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${tone} ${className}`}
    >
      {type}
    </span>
  )
}
