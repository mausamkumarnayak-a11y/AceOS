import { useAce } from '../context/AceContext'

export function Heatmap({ items = [] }) {
  const { openClaimSources } = useAce()

  return (
    <div className="space-y-3.5">
      {items.map((row) => {
        const isHigh = row.score >= 70
        return (
          <div key={row.id} className="grid grid-cols-[100px_1fr_auto] sm:grid-cols-[110px_1fr_auto] items-center gap-3">
            <button
              type="button"
              onClick={() =>
                openClaimSources({
                  claimId: row.id,
                  claimTitle: `${row.topic} appeared in ${row.papersCount} of ${row.totalPapers} past papers (score ${row.score}).`,
                  sourceIds: row.sourceIds,
                  supportsCount: row.sourceIds?.length || 1,
                })
              }
              className="text-left text-sm text-text hover:text-accent-deep transition truncate cursor-pointer"
              title={`View sources for ${row.topic}`}
            >
              {row.topic}
            </button>

            <div
              className="h-3 w-full rounded-full bg-neutral-tint overflow-hidden"
              role="progressbar"
              aria-valuenow={row.score}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={`${row.topic} weightage ${row.score}`}
            >
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  isHigh ? 'bg-accent' : 'bg-sand'
                }`}
                style={{ width: `${Math.min(100, Math.max(0, row.score))}%` }}
              />
            </div>

            <button
              type="button"
              onClick={() =>
                openClaimSources({
                  claimId: row.id,
                  claimTitle: `${row.topic} appeared in ${row.papersCount} of ${row.totalPapers} past papers (score ${row.score}).`,
                  sourceIds: row.sourceIds,
                  supportsCount: row.sourceIds?.length || 1,
                })
              }
              className="text-xs font-medium text-text-muted hover:text-accent-deep whitespace-nowrap cursor-pointer"
            >
              {row.score}, {row.papersCount} of {row.totalPapers}
            </button>
          </div>
        )
      })}
    </div>
  )
}
