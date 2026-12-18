import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AceProvider } from './context/AceContext'
import { AppShell } from './components/AppShell'
import { AddSourcesPage } from './pages/AddSourcesPage'
import { ChooseOutputsPage } from './pages/ChooseOutputsPage'
import { LiveTracePage } from './pages/LiveTracePage'
import { ReportPage } from './pages/ReportPage'
import { LearnPage } from './pages/LearnPage'
import { StudyPlanPage } from './pages/StudyPlanPage'
import { VoiceVivaPage } from './pages/VoiceVivaPage'
import { ProgressPage } from './pages/ProgressPage'
import { NotFoundPage } from './pages/NotFoundPage'

export default function App() {
  return (
    <BrowserRouter>
      <AceProvider>
        <AppShell>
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
        </AppShell>
      </AceProvider>
    </BrowserRouter>
  )
}
