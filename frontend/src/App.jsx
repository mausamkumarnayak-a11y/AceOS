import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AceProvider } from './context/AceContext'
import { AppShell } from './components/AppShell'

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
        </AppShell>
      </AceProvider>
    </BrowserRouter>
  )
}
