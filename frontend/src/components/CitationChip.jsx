import { useAce } from '../context/AceContext'

// Clickable source/citation chip that opens the SourcesDrawer ("Where this comes from").
export function CitationChip({
  label,
  claimId,
  claimTitle,
  sourceIds = [],
  supportsCount = 2,
  tone = 'neutral', // 'neutral' | 'success' | 'accent'
  className = '',
}) {
  const { openClaimSources } = useAce()

  const toneClasses =
    tone === 'success'
      ? 'bg-success-tint text-success-text hover:opacity-90'
      : tone === 'accent'
        ? 'bg-accent-tint text-accent-deep hover:opacity-90'
        : 'bg-neutral-tint text-neutral-text hover:bg-border'

  return (
    <button
      type="button"
      onClick={() =>
        openClaimSources({
          claimId,
          claimTitle,
          sourceIds,
          supportsCount: sourceIds.length || supportsCount,
        })
      }
      className={`inline-flex max-w-full items-center min-h-[28px] px-2.5 py-0.5 rounded-full text-xs font-medium transition cursor-pointer ${toneClasses} ${className}`}
      title={typeof label === 'string' ? `View supporting sources: ${label}` : 'View supporting sources'}
    >
      <span className="truncate">{label}</span>
    </button>
  )
}
