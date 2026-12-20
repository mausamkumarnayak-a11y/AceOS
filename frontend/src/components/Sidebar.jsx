import { useEffect, useRef } from 'react'
import { NavLink } from 'react-router-dom'
import {
  Upload,
  CheckSquare,
  Activity,
  FileText,
  BookOpen,
  Calendar,
  Mic,
  BarChart2,
  PanelLeft,
} from 'lucide-react'
import { Logo } from './Logo'
import { useAce } from '../context/AceContext'

const NAV_GROUPS = [
  {
    label: 'RESEARCH',
    items: [
      { to: '/sources', label: 'Add sources', icon: Upload },
      { to: '/outputs', label: 'Choose outputs', icon: CheckSquare },
      { to: '/trace', label: 'Live trace', icon: Activity },
      { to: '/report', label: 'Report', icon: FileText },
    ],
  },
  {
    label: 'LEARN',
    items: [
      { to: '/learn', label: 'Learn', icon: BookOpen },
      { to: '/plan', label: 'Study plan', icon: Calendar, output: 'study_plan' },
      { to: '/viva', label: 'Voice viva', icon: Mic, output: 'voice_viva' },
      { to: '/progress', label: 'Progress', icon: BarChart2 },
    ],
  },
]

export function Sidebar({ isOpen, isDesktop, onClose, onOpenSampleModal }) {
  const { mode, session, studyPlan } = useAce()
  const closeBtnRef = useRef(null)

  // Move focus into the drawer when opened on mobile/tablet
  useEffect(() => {
    if (isOpen && !isDesktop) {
      closeBtnRef.current?.focus()
    }
  }, [isOpen, isDesktop])

  const navContent = (
    <div className="flex h-full w-[264px] flex-col bg-surface border-r border-border">
      {/* Top logo + hide sidebar button */}
      <div className="flex items-center justify-between px-5 pt-5 pb-4">
        <Logo />
        <button
          ref={closeBtnRef}
          type="button"
          onClick={onClose}
          aria-label="Hide sidebar"
          className="inline-flex h-11 w-11 items-center justify-center rounded-xl text-text-muted hover:bg-surface-2 hover:text-text transition cursor-pointer"
        >
          <PanelLeft className="h-5 w-5" />
        </button>
      </div>

      {/* Navigation groups */}
      <nav aria-label="Primary navigation" className="flex-1 overflow-y-auto px-3 py-2 space-y-6">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="px-3 mb-2 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
              {group.label}
            </p>
            <ul className="space-y-1">
              {group.items
                .filter(
                  (item) =>
                    !item.output ||
                    mode !== 'live' ||
                    !(session.selectedOutputs || []).length ||
                    session.selectedOutputs.includes(item.output)
                )
                .map((item) => {
                const Icon = item.icon
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={() => {
                        if (!isDesktop) onClose()
                      }}
                      className={({ isActive }) =>
                        `flex min-h-[44px] items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${
                          isActive
                            ? 'bg-accent-tint text-accent-deep font-medium'
                            : 'text-text hover:bg-surface-2 font-normal'
                        }`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </NavLink>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>

      {/* Footer: current subject chip + Try with sample data */}
      <div className="p-3 space-y-2.5 border-t border-border/60">
        <div className="rounded-xl bg-surface-2 px-3.5 py-2.5 border border-border">
          <p className="text-sm font-semibold text-text truncate">
            {session.subject || 'New Study Session'}
          </p>
          <p className="text-xs text-text-muted mt-0.5">
            Exam in {studyPlan.daysToExam ?? session.daysToExam ?? 12} days
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenSampleModal}
          className="w-full min-h-[44px] rounded-xl border border-border bg-surface px-3.5 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
        >
          Try with sample data
        </button>
      </div>
    </div>
  )

  // Desktop: collapsible shifting rail
  if (isDesktop) {
    return (
      <aside
        aria-label="Sidebar"
        aria-hidden={!isOpen}
        className={`shrink-0 overflow-hidden transition-[width] duration-200 ease-out ${
          isOpen ? 'w-[264px]' : 'w-0'
        }`}
      >
        <div className="h-screen sticky top-0">{navContent}</div>
      </aside>
    )
  }

  // Mobile / tablet (< 1024px): overlay drawer with scrim
  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-40 flex lg:hidden"
      role="dialog"
      aria-modal="true"
      aria-label="Navigation drawer"
    >
      <div
        className="fixed inset-0 bg-text/25 transition-opacity duration-200"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="relative z-10 h-full transition-transform duration-200 ease-out">
        {navContent}
      </aside>
    </div>
  )
}
