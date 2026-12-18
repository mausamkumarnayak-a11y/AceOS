import { Component, lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AceProvider } from './context/AceContext'
import { AppShell } from './components/AppShell'

class AppErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Unexpected rendering error.' }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="rounded-2xl border border-danger/30 bg-surface p-6 space-y-3">
          <h2 className="font-display text-xl font-bold text-text">Something went wrong</h2>
          <p className="text-sm text-text-muted">{this.state.message}</p>
          <button
            type="button"
            onClick={() => {
              this.setState({ hasError: false, message: '' })
              window.location.assign('/sources')
            }}
            className="min-h-[40px] rounded-xl bg-accent px-4 py-2 text-sm font-medium text-white cursor-pointer"
          >
            Return to Add sources
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

const AddSourcesPage = lazy(() =>
  import('./pages/AddSourcesPage').then((m) => ({ default: m.AddSourcesPage }))
)
const ChooseOutputsPage = lazy(() =>
  import('./pages/ChooseOutputsPage').then((m) => ({ default: m.ChooseOutputsPage }))
)
const LiveTracePage = lazy(() =>
  import('./pages/LiveTracePage').then((m) => ({ default: m.LiveTracePage }))
)
const ReportPage = lazy(() =>
  import('./pages/ReportPage').then((m) => ({ default: m.ReportPage }))
)
const LearnPage = lazy(() =>
  import('./pages/LearnPage').then((m) => ({ default: m.LearnPage }))
)
const StudyPlanPage = lazy(() =>
  import('./pages/StudyPlanPage').then((m) => ({ default: m.StudyPlanPage }))
)
const VoiceVivaPage = lazy(() =>
  import('./pages/VoiceVivaPage').then((m) => ({ default: m.VoiceVivaPage }))
)
const ProgressPage = lazy(() =>
  import('./pages/ProgressPage').then((m) => ({ default: m.ProgressPage }))
)
const NotFoundPage = lazy(() =>
  import('./pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage }))
)

function RouteFallback() {
  return (
    <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
      Loading view...
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AceProvider>
        <AppShell>
          <AppErrorBoundary>
            <Suspense fallback={<RouteFallback />}>
              <Routes>
                <Route path="/" element={<Navigate to="/sources" replace />} />
                <Route path="/sources" element={<AddSourcesPage />} />
                <Route path="/outputs" element={<ChooseOutputsPage />} />
                <Route path="/trace" element={<LiveTracePage />} />
                <Route path="/report" element={<ReportPage />} />
                <Route path="/learn" element={<LearnPage />} />
                <Route path="/plan" element={<StudyPlanPage />} />
                <Route path="/viva" element={<VoiceVivaPage />} />
                <Route path="/progress" element={<ProgressPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </Suspense>
          </AppErrorBoundary>
        </AppShell>
      </AceProvider>
    </BrowserRouter>
  )
}
