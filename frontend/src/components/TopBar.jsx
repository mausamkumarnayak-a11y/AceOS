import { PanelLeft } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAce } from '../context/AceContext'

export function TopBar({ title, sidebarOpen, onToggleSidebar, toggleButtonRef }) {
  const { traceRun } = useAce()
  const isRunActive =
    traceRun &&
    (traceRun.status === 'running' ||
      traceRun.status === 'waiting_approval' ||
      traceRun.status === 'awaiting_approval')

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-border bg-bg/95 backdrop-blur-sm px-4 sm:px-6">
      <div className="flex items-center gap-3 min-w-0">
        <button
          ref={toggleButtonRef}
          type="button"
          onClick={onToggleSidebar}
          aria-label="Toggle sidebar"
          aria-expanded={sidebarOpen}
          className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-border bg-surface text-text hover:bg-surface-2 transition cursor-pointer"
        >
          <PanelLeft className="h-5 w-5" />
        </button>
        <span className="font-display text-sm font-semibold text-text truncate">
          {title}
        </span>
      </div>

      {isRunActive && (
        <Link
          to="/trace"
          className="inline-flex min-h-[36px] items-center gap-2 rounded-full bg-accent-tint px-3.5 py-1 text-xs font-medium text-accent-deep hover:opacity-90 transition shrink-0"
        >
          <span className="h-2 w-2 rounded-full bg-accent animate-pulse" />
          <span>
            Running, step {traceRun.currentStep} of {traceRun.totalSteps}
          </span>
        </Link>
      )}
    </header>
  )
}
