import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Play, Sparkles, X } from 'lucide-react'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'
import { SourcesDrawer } from './SourcesDrawer'
import { useAce } from '../context/AceContext'

const ROUTE_TITLES = {
  '/sources': 'Add sources',
  '/outputs': 'Choose outputs',
  '/trace': 'Live trace',
  '/report': 'Report',
  '/learn': 'Learn',
  '/plan': 'Study plan',
  '/viva': 'Voice viva',
  '/progress': 'Progress',
}

const STORAGE_KEY = 'aceos_sidebar_open'

function getIsDesktop() {
  return typeof window !== 'undefined' && window.innerWidth >= 1024
}

export function AppShell({ children }) {
  const location = useLocation()
  const navigate = useNavigate()
  const { loadSampleReplay, runLiveOnSample, sampleModalOpen, setSampleModalOpen } = useAce()
  const [liveSampleLoading, setLiveSampleLoading] = useState(false)
  const [liveSampleError, setLiveSampleError] = useState('')

  const [isDesktop, setIsDesktop] = useState(getIsDesktop)
  const [sidebarOpen, setSidebarOpen] = useState(() => {
    const desktop = getIsDesktop()
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved !== null) return saved === 'true'
    } catch {
      // ignore storage errors
    }
    return desktop
  })

  const toggleBtnRef = useRef(null)
  const prevDesktopRef = useRef(isDesktop)

  // Track viewport breakpoint changes
  useEffect(() => {
    const onResize = () => {
      const desktop = getIsDesktop()
      setIsDesktop(desktop)
      if (desktop !== prevDesktopRef.current) {
        prevDesktopRef.current = desktop
        // Keep persisted preference if present, otherwise default open on desktop, closed below 1024
        try {
          const saved = localStorage.getItem(STORAGE_KEY)
          if (saved === null) setSidebarOpen(desktop)
        } catch {
          setSidebarOpen(desktop)
        }
      }
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Persist sidebar state
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, String(sidebarOpen))
    } catch {
      // ignore
    }
  }, [sidebarOpen])

  // Ctrl+B / Cmd+B shortcut
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault()
        setSidebarOpen((prev) => !prev)
      }
      if (e.key === 'Escape' && !isDesktop && sidebarOpen) {
        setSidebarOpen(false)
        toggleBtnRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [isDesktop, sidebarOpen])

  // Close drawer on route change below 1024px
  useEffect(() => {
    if (!isDesktop) {
      setSidebarOpen(false)
    }
  }, [location.pathname, isDesktop])

  const handleCloseSidebar = () => {
    setSidebarOpen(false)
    if (!isDesktop) {
      setTimeout(() => toggleBtnRef.current?.focus(), 0)
    }
  }

  const pageTitle = ROUTE_TITLES[location.pathname] || 'AceOS'

  return (
    <div className="min-h-screen flex bg-bg text-text">
      <Sidebar
        isOpen={sidebarOpen}
        isDesktop={isDesktop}
        onClose={handleCloseSidebar}
        onOpenSampleModal={() => setSampleModalOpen(true)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <TopBar
          title={pageTitle}
          sidebarOpen={sidebarOpen}
          onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
          toggleButtonRef={toggleBtnRef}
        />

        <main className="flex-1 px-4 py-6 sm:px-8 sm:py-8">
          <div className="mx-auto w-full max-w-[1200px]">{children}</div>
        </main>
      </div>

      <SourcesDrawer />

      {/* Sample data mode selector modal (Replay sample run vs Run live on sample data) */}
      {sampleModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sample-modal-title"
        >
          <div
            className="fixed inset-0 bg-text/30"
            onClick={() => setSampleModalOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-10 w-full max-w-md rounded-2xl border border-border bg-surface p-6 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-widest text-accent-deep">
                  SAMPLE SESSION
                </p>
                <h2 id="sample-modal-title" className="mt-1 text-xl font-bold text-text">
                  Data Structures sample
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSampleModalOpen(false)}
                aria-label="Close sample modal"
                className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-surface text-text hover:bg-surface-2 transition cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <p className="text-sm text-text-muted">
              Explore AceOS using preloaded syllabus, 5 past papers, cognitive error checks, and study plan — no API key required for replay.
            </p>

            <div className="space-y-3">
              <button
                type="button"
                onClick={() => {
                  loadSampleReplay()
                  navigate('/trace')
                }}
                className="w-full flex items-start gap-3 rounded-2xl border-2 border-accent bg-accent-tint/50 p-4 text-left hover:bg-accent-tint transition cursor-pointer"
              >
                <Play className="h-5 w-5 text-accent-deep shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-text">
                    Replay sample run (saved trace)
                  </p>
                  <p className="text-xs text-text-muted mt-0.5">
                    Instant, deterministic replay of the Data Structures research trace, approval gate, and cited report.
                  </p>
                </div>
              </button>

              <button
                type="button"
                disabled={liveSampleLoading}
                onClick={async () => {
                  setLiveSampleError('')
                  setLiveSampleLoading(true)
                  try {
                    await runLiveOnSample()
                    navigate('/trace')
                  } catch (err) {
                    setLiveSampleError(err?.message || 'Could not start live sample run. Is the backend running?')
                  } finally {
                    setLiveSampleLoading(false)
                  }
                }}
                className="w-full flex items-start gap-3 rounded-2xl border border-border bg-surface-2 p-4 text-left hover:border-border-input disabled:opacity-60 transition cursor-pointer"
              >
                <Sparkles className="h-5 w-5 text-accent shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-text">
                    {liveSampleLoading ? 'Starting live sample run...' : 'Run live on sample data'}
                  </p>
                  <p className="text-xs text-text-muted mt-0.5">
                    Creates a real backend session, uploads sample papers, and runs the LangGraph research workflow.
                  </p>
                </div>
              </button>
              {liveSampleError && (
                <p role="alert" className="text-xs font-medium text-danger">
                  {liveSampleError}
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
