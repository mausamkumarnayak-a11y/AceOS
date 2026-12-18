import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  FileText,
  LayoutGrid,
  HelpCircle,
  Calendar,
  Layers,
  CheckSquare,
  BookOpen,
  Mic,
  Check,
} from 'lucide-react'
import { normalizeRunPayload, useAce } from '../context/AceContext'
import { api } from '../lib/api'

const OUTPUT_TILES = [
  {
    id: 'cited_report',
    title: 'Cited report',
    description: 'Summary, findings, conflicts, open questions',
    icon: FileText,
  },
  {
    id: 'topic_heatmap',
    title: 'Topic heatmap',
    description: 'Weightage and frequency per topic',
    icon: LayoutGrid,
  },
  {
    id: 'predicted_questions',
    title: 'Predicted questions',
    description: 'Top 10 likely questions with confidence',
    icon: HelpCircle,
  },
  {
    id: 'study_plan',
    title: 'Study plan',
    description: 'Day-by-day schedule to your exam date',
    icon: Calendar,
  },
  {
    id: 'flashcards',
    title: 'Flashcards',
    description: 'Key terms and answers to flip through',
    icon: Layers,
  },
  {
    id: 'quiz',
    title: 'Quiz',
    description: 'Multiple choice practice with scoring',
    icon: CheckSquare,
  },
  {
    id: 'short_notes',
    title: 'Short notes',
    description: 'Revision notes for each unit',
    icon: BookOpen,
  },
  {
    id: 'voice_viva',
    title: 'Voice viva',
    description: 'Spoken questions, answers scored out of 10',
    icon: Mic,
  },
]

const LANGUAGES = ['English', 'Hindi', 'Hinglish']

export function ChooseOutputsPage() {
  const navigate = useNavigate()
  const {
    mode,
    ensureLiveSession,
    setActiveRunId,
    setTraceRun,
    session,
    setSession,
    runLiveOnSample,
  } = useAce()
  const [generating, setGenerating] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const selected = session.selectedOutputs || []

  const toggleOutput = (id) => {
    setSession((prev) => {
      const current = prev.selectedOutputs || []
      const exists = current.includes(id)
      return {
        ...prev,
        selectedOutputs: exists
          ? current.filter((item) => item !== id)
          : [...current, id],
      }
    })
  }

  const cycleLanguage = () => {
    const idx = LANGUAGES.indexOf(session.language || 'English')
    const next = LANGUAGES[(idx + 1) % LANGUAGES.length]
    setSession((prev) => ({ ...prev, language: next }))
  }

  const handleGenerate = async () => {
    if (selected.length === 0) return
    setErrorMsg('')
    setGenerating(true)

    try {
      if (mode === 'sample') {
        // Start a real backend run on sample materials if user clicks Generate
        await runLiveOnSample()
        navigate('/trace')
        return
      }

      const sid = await ensureLiveSession({ keepSources: true })
      await api.updateSession(sid, {
        selectedOutputs: selected,
        language: session.language || 'English',
      })
      const goal = `What will be asked in ${session.subject || 'your exam'}?`
      const runData = await api.startRun(sid, { goal })
      setActiveRunId(runData.id)
      setTraceRun(normalizeRunPayload(runData))
      navigate('/trace')
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to start research run.')
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div className="space-y-6">
      <header className="space-y-1.5">
        <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
          STEP 2 OF 2
        </p>
        <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
          What should we make?
        </h1>
        <p className="text-sm sm:text-base text-text-muted">
          Pick one or more. The research agent runs once and builds them all.
        </p>
      </header>

      {/* 4x2 grid of multi-select toggle tiles */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {OUTPUT_TILES.map((tile) => {
          const Icon = tile.icon
          const isSelected = selected.includes(tile.id)
          return (
            <button
              key={tile.id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => toggleOutput(tile.id)}
              className={`relative flex flex-col justify-between rounded-2xl p-5 text-left min-h-[144px] transition cursor-pointer ${
                isSelected
                  ? 'border-2 border-accent bg-accent-tint'
                  : 'border border-border bg-surface hover:border-border-input'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span
                  className={isSelected ? 'text-accent-deep' : 'text-text-muted'}
                  aria-hidden="true"
                >
                  <Icon className="h-5 w-5" />
                </span>
                <span
                  aria-hidden="true"
                  className={`inline-flex h-5 w-5 items-center justify-center rounded-md border transition ${
                    isSelected
                      ? 'border-accent bg-accent text-on-accent'
                      : 'border-border-input bg-surface'
                  }`}
                >
                  {isSelected && <Check className="h-3.5 w-3.5 stroke-[2.5]" />}
                </span>
              </div>

              <div className="mt-5">
                <h2 className="font-display text-base font-semibold text-text">
                  {tile.title}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-text-muted">
                  {tile.description}
                </p>
              </div>
            </button>
          )
        })}
      </div>

      {errorMsg && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger-tint px-4 py-3 text-sm font-medium text-danger"
        >
          {errorMsg}
        </p>
      )}

      {/* Footer */}
      <footer className="flex flex-wrap items-center justify-between gap-4 pt-2">
        <div className="flex items-center gap-4">
          <span className="text-sm text-text-muted">
            {selected.length} selected
          </span>
          <button
            type="button"
            onClick={cycleLanguage}
            className="min-h-[44px] rounded-xl border border-border bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
          >
            {session.language || 'English'}
          </button>
        </div>

        <button
          type="button"
          onClick={handleGenerate}
          disabled={selected.length === 0 || generating}
          className="min-h-[44px] rounded-xl bg-accent px-6 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 transition cursor-pointer"
        >
          {generating ? 'Planning run...' : 'Generate'}
        </button>
      </footer>
    </div>
  )
}
