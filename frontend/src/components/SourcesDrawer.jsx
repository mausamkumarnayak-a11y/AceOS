import { useEffect, useRef, useState } from 'react'
import { X, ExternalLink, Flag } from 'lucide-react'
import { useAce } from '../context/AceContext'

export function SourcesDrawer() {
  const { drawer, closeDrawer, sourcesCatalog, flagClaimAsWrong } = useAce()
  const closeBtnRef = useRef(null)
  const [previewSource, setPreviewSource] = useState(null)
  const [flagging, setFlagging] = useState(false)
  const [flagError, setFlagError] = useState('')

  useEffect(() => {
    if (!drawer.open) return
    setPreviewSource(null)
    setFlagError('')
    closeBtnRef.current?.focus()
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        closeDrawer()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [drawer.open, closeDrawer])

  if (!drawer.open) return null

  const items = (drawer.sourceIds || [])
    .map((id) => sourcesCatalog[id])
    .filter(Boolean)

  const primarySource = items[0]

  const handleOpenOriginal = () => {
    const webSource = items.find((s) => s.url)
    if (webSource?.url) {
      window.open(webSource.url, '_blank', 'noopener,noreferrer')
      return
    }
    if (primarySource) {
      setPreviewSource(primarySource)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sources-drawer-title"
    >
      {/* Scrim */}
      <div
        className="fixed inset-0 bg-text/25 transition-opacity"
        onClick={closeDrawer}
        aria-hidden="true"
      />

      {/* Drawer panel */}
      <aside className="relative z-10 flex h-full w-full max-w-md flex-col bg-surface border-l border-border">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 px-6 pt-6 pb-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-accent-deep">
              SOURCES
            </p>
            <h2
              id="sources-drawer-title"
              className="mt-1 text-2xl font-bold text-text"
            >
              {drawer.mode === 'all' ? 'All sources used' : 'Where this comes from'}
            </h2>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={closeDrawer}
            aria-label="Close sources drawer"
            className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-surface text-text hover:bg-surface-2 transition cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Scrollable body */}
        <div className="flex-1 overflow-y-auto px-6 pb-6 space-y-4">
          {/* Claim box */}
          {drawer.mode !== 'all' && (
            <div className="rounded-2xl border border-accent/60 bg-surface p-4">
              <p className="text-xs font-medium text-text-muted">Claim</p>
              <p className="mt-1 text-sm font-medium text-text">
                {drawer.claimTitle}
              </p>
            </div>
          )}

          {/* Supporting sources */}
          {items.length === 0 ? (
            <div className="rounded-2xl bg-surface-2 p-4 text-sm text-text-muted">
              No stored sources matched this claim yet.
            </div>
          ) : (
            items.map((src) => (
              <div
                key={src.id}
                className="rounded-2xl bg-surface-2 p-4 space-y-2.5 border border-border"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center rounded-full bg-accent-tint px-2.5 py-0.5 text-xs font-medium text-accent-deep">
                    {src.kindLabel}
                  </span>
                  {src.conflictNote && (
                    <span className="inline-flex items-center rounded-full bg-warning-tint px-2.5 py-0.5 text-xs font-medium text-warning-text">
                      {src.conflictNote}
                    </span>
                  )}
                </div>

                <div>
                  <p className="text-sm font-semibold text-text break-all">
                    {src.title}
                  </p>
                  <p className="text-xs text-text-muted mt-0.5">{src.location}</p>
                </div>

                <div className="rounded-xl border border-border bg-surface p-3 text-sm text-text leading-relaxed">
                  {src.snippet}
                </div>

                {src.url && (
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-accent-deep hover:underline"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    Open {src.title}
                  </a>
                )}
              </div>
            ))
          )}

          {/* Inline original-document preview when "Open original" is clicked for an uploaded PDF */}
          {previewSource && (
            <div className="rounded-2xl border border-accent bg-surface p-4 space-y-2">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wider text-accent-deep">
                  Original excerpt preview
                </p>
                <button
                  type="button"
                  onClick={() => setPreviewSource(null)}
                  className="text-xs text-text-muted hover:text-text cursor-pointer"
                >
                  Hide
                </button>
              </div>
              <p className="text-sm font-medium text-text">
                {previewSource.title} — {previewSource.location}
              </p>
              <p className="text-sm text-text-muted">{previewSource.snippet}</p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="border-t border-border bg-surface px-6 py-4 space-y-3">
          <p className="text-xs text-text-muted">
            {drawer.mode === 'all'
              ? `Showing ${items.length} stored sources.`
              : `Supports ${drawer.supportsCount} claim${drawer.supportsCount === 1 ? '' : 's'}. Verbatim stored excerpt.`}
          </p>
          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={handleOpenOriginal}
              disabled={!primarySource}
              className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 transition cursor-pointer"
            >
              Open original
            </button>
            <button
              type="button"
              disabled={flagging || !drawer.claimId}
              onClick={async () => {
                setFlagError('')
                setFlagging(true)
                try {
                  await flagClaimAsWrong(
                    drawer.claimId,
                    primarySource?.title,
                    drawer.sourceIds || []
                  )
                } catch (err) {
                  setFlagError(err?.message || 'Could not flag claim.')
                } finally {
                  setFlagging(false)
                }
              }}
              className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl border border-border-input bg-surface px-4 py-2.5 text-sm font-medium text-text hover:bg-surface-2 disabled:opacity-50 transition cursor-pointer"
            >
              <Flag className="h-4 w-4" />
              {flagging ? 'Flagging...' : 'Flag as wrong'}
            </button>
          </div>
          {flagError && (
            <p role="alert" className="text-xs font-medium text-danger">
              {flagError}
            </p>
          )}
        </div>
      </aside>
    </div>
  )
}
