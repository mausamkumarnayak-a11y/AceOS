import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'

function getStatusBadge(status, duration) {
  if (status === 'Running') {
    return {
      text: 'Running',
      className: 'bg-accent text-on-accent',
    }
  }
  if (status?.startsWith('Retry')) {
    return {
      text: status,
      className: 'bg-warning-tint text-warning-text',
    }
  }
  if (status === 'Fallback') {
    return {
      text: 'Fallback',
      className: 'bg-warning-tint text-warning-text',
    }
  }
  if (status === 'Failed' || status === 'Error') {
    return {
      text: status,
      className: 'bg-danger-tint text-danger',
    }
  }
  if (status === 'OK') {
    return {
      text: duration ? `OK, ${duration}` : 'OK',
      className: 'bg-success-tint text-success-text',
    }
  }
  return {
    text: duration || status || 'Done',
    className: 'text-text-muted',
  }
}

export function TraceTimeline({ events = [] }) {
  const [expandedIds, setExpandedIds] = useState({})

  const toggleExpand = (id) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  return (
    <div className="space-y-3">
      {events.map((evt) => {
        const isRunning = evt.status === 'Running'
        const isExpanded = !!expandedIds[evt.id]
        const badge = getStatusBadge(evt.status, evt.duration)
        const hasPayload = evt.inputJson || evt.outputJson

        return (
          <div
            key={evt.id}
            className={`rounded-2xl bg-surface-2 transition ${
              isRunning
                ? 'border-2 border-accent'
                : 'border border-border'
            }`}
          >
            <button
              type="button"
              onClick={() => hasPayload && toggleExpand(evt.id)}
              aria-expanded={hasPayload ? isExpanded : undefined}
              className="w-full text-left px-4 py-3.5 cursor-pointer"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1 text-sm leading-snug">
                  <span className="font-semibold text-text">{evt.agent}</span>{' '}
                  {evt.tool ? (
                    <code className="font-mono text-[13px] text-accent-deep break-all">
                      {evt.tool}({evt.toolArgs || ''})
                    </code>
                  ) : (
                    <span className="text-text-muted">{evt.summary}</span>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {evt.status === 'OK' && !evt.tool && evt.duration ? (
                    <span className="text-xs text-text-muted">{evt.duration}</span>
                  ) : (
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${badge.className}`}
                    >
                      {badge.text}
                    </span>
                  )}
                  {hasPayload && (
                    <span className="text-text-muted" aria-hidden="true">
                      {isExpanded ? (
                        <ChevronDown className="h-4 w-4" />
                      ) : (
                        <ChevronRight className="h-4 w-4" />
                      )}
                    </span>
                  )}
                </div>
              </div>

              {evt.observation && (
                <p className="mt-1.5 text-xs text-text-muted leading-relaxed">
                  {evt.observation}
                </p>
              )}
            </button>

            {isExpanded && hasPayload && (
              <div className="border-t border-border px-4 py-3 space-y-2 text-xs">
                {evt.inputJson && (
                  <div>
                    <p className="font-semibold text-text-muted mb-1">Input JSON</p>
                    <pre className="overflow-x-auto rounded-xl bg-surface border border-border p-2.5 font-mono text-[11px] text-text">
                      {JSON.stringify(evt.inputJson, null, 2)}
                    </pre>
                  </div>
                )}
                {evt.outputJson && (
                  <div>
                    <p className="font-semibold text-text-muted mb-1">Output JSON</p>
                    <pre className="overflow-x-auto rounded-xl bg-surface border border-border p-2.5 font-mono text-[11px] text-text">
                      {JSON.stringify(evt.outputJson, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
