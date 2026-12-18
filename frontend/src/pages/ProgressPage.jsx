import { useEffect, useState } from 'react'
import { useAce } from '../context/AceContext'
import {
  QuizLineChart,
  StudyTimeBarChart,
  ConfidenceGroupedChart,
} from '../components/charts'
import { api } from '../lib/api'

const PERIODS = [
  { label: 'Last 4 weeks', param: '4w' },
  { label: 'Last 7 days', param: '7d' },
  { label: 'All time', param: 'all' },
]

export function ProgressPage() {
  const { mode, activeSessionId, progress, setProgress, readiness } = useAce()
  const [periodIdx, setPeriodIdx] = useState(0)
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const loadProgress = async () => {
    if (mode !== 'live' || !activeSessionId) return
    setLoading(true)
    setErrorMsg('')
    try {
      const data = await api.getProgress(activeSessionId, PERIODS[periodIdx].param)
      if (data) setProgress(data)
    } catch (err) {
      setErrorMsg(err?.message || 'Could not load learning progress.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (mode !== 'live' || !activeSessionId) return undefined
    loadProgress()
    return undefined
  }, [mode, activeSessionId, periodIdx]) // eslint-disable-line react-hooks/exhaustive-deps

  const displayReadiness =
    mode === 'live' && progress.readiness ? progress.readiness.overall : readiness.overall

  const maxMistakeCount = Math.max(
    1,
    ...(progress.mistakes?.byType || []).map((m) => m.count)
  )

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            LEARNING REPORT
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
              Your {PERIODS[periodIdx].label.toLowerCase()}
            </h1>
            <span className="inline-flex items-center rounded-full bg-accent-tint px-3 py-1 text-xs font-medium text-accent-deep">
              You are {displayReadiness}% exam-ready
            </span>
          </div>
          <p className="text-xs text-text-muted">
            {progress.focusNext?.length
              ? `Focus next: ${progress.focusNext.join(', ')} · Plan 40%, viva 40%, coverage 20%`
              : 'Plan 40%, viva 40%, coverage 20%'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 no-print">
          <button
            type="button"
            onClick={() => setPeriodIdx((prev) => (prev + 1) % PERIODS.length)}
            className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
          >
            {PERIODS[periodIdx].label}
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
          >
            Export
          </button>
        </div>
      </header>

      {loading && (
        <div className="rounded-2xl border border-border bg-surface p-4 text-sm text-text-muted">
          Calculating real learning analytics...
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger-tint px-4 py-3 flex items-center justify-between gap-3 text-sm font-medium text-danger"
        >
          <span>{errorMsg}</span>
          {mode === 'live' && activeSessionId && (
            <button
              type="button"
              onClick={loadProgress}
              className="min-h-[36px] rounded-lg border border-border bg-surface px-3 py-1 text-xs font-medium text-text cursor-pointer"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {mode === 'live' && !activeSessionId && (
        <div className="rounded-2xl border border-border bg-surface p-5 text-sm text-text-muted">
          Start a study session in Add sources to track real learning progress and analytics.
        </div>
      )}

      {mode === 'live' && progress.has_sufficient_data === false && (
        <div className="rounded-2xl border border-accent/60 bg-surface p-5 text-sm text-text-muted">
          No quiz checks, study tasks, or voice viva attempts recorded yet for this session. Complete any learning activity to populate real analytics.
        </div>
      )}

      {/* 3x2 grid of cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {/* 1. Topics mastered */}
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-4">
          <div>
            <h2 className="font-display text-base font-semibold text-text">
              Topics mastered
            </h2>
            <p className="mt-1 text-xs text-text-muted">
              {(progress.topicsMastered || []).length} of {progress.totalTopicsCount || 0} topics above 85%
            </p>
          </div>
          {(progress.topicsMastered || []).length === 0 ? (
            <p className="text-xs text-text-muted">No topics above 85% yet.</p>
          ) : (
            <ul className="space-y-3">
              {progress.topicsMastered.map((item) => (
                <li
                  key={item.topic}
                  className="grid grid-cols-[100px_1fr_auto] items-center gap-3"
                >
                  <span className="text-xs text-text truncate">{item.topic}</span>
                  <div className="h-2.5 w-full rounded-full bg-neutral-tint overflow-hidden">
                    <div
                      className="h-full rounded-full bg-success"
                      style={{ width: `${item.score}%` }}
                    />
                  </div>
                  <span className="text-xs font-medium text-text-muted w-6 text-right">
                    {item.score}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* 2. Concepts repeatedly forgotten */}
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-4">
          <h2 className="font-display text-base font-semibold text-text">
            Concepts repeatedly forgotten
          </h2>
          {(progress.repeatedlyForgotten || []).length === 0 ? (
            <p className="text-xs text-text-muted">No missed concepts recorded yet.</p>
          ) : (
            <ul className="space-y-3">
              {progress.repeatedlyForgotten.map((item) => (
                <li
                  key={item.concept}
                  className="flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-text truncate">
                      {item.concept}
                    </p>
                    <p className="text-xs text-text-muted">
                      Last missed {item.lastMissed}
                    </p>
                  </div>
                  <span className="inline-flex items-center rounded-full bg-warning-tint px-2.5 py-0.5 text-xs font-medium text-warning-text shrink-0">
                    {item.times} times
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* 3. Previous mistakes */}
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-4">
          <div>
            <h2 className="font-display text-base font-semibold text-text">
              Previous mistakes
            </h2>
            <p className="mt-1 text-xs text-text-muted">
              {progress.mistakes?.total ?? 0} mistakes by type
            </p>
          </div>
          {(progress.mistakes?.byType || []).length === 0 ? (
            <p className="text-xs text-text-muted">No mistakes recorded yet.</p>
          ) : (
            <ul className="space-y-3">
              {progress.mistakes.byType.map((m) => (
                <li
                  key={m.type}
                  className="grid grid-cols-[100px_1fr_auto] items-center gap-3"
                >
                  <span className="text-xs text-text truncate">{m.type}</span>
                  <div className="h-2.5 w-full rounded-full bg-neutral-tint overflow-hidden">
                    <div
                      className="h-full rounded-full bg-accent"
                      style={{
                        width: `${Math.round((m.count / maxMistakeCount) * 100)}%`,
                      }}
                    />
                  </div>
                  <span className="text-xs font-medium text-text-muted w-4 text-right">
                    {m.count}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-text-muted pt-1">
            Most repeated: {progress.mistakes?.mostRepeated || 'None yet'}
          </p>
        </section>

        {/* 4. Quiz performance */}
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
          <div>
            <h2 className="font-display text-base font-semibold text-text">
              Quiz performance
            </h2>
            <p className="mt-1 text-xs text-text-muted">
              {(progress.quizPerformance || []).length > 0
                ? `${progress.quizPerformance.length} check(s) recorded.`
                : 'Complete checks in Learn to track accuracy.'}
            </p>
          </div>
          {(progress.quizPerformance || []).length > 0 ? (
            <QuizLineChart data={progress.quizPerformance} />
          ) : (
            <p className="text-xs text-text-muted py-6">No quiz scores yet.</p>
          )}
        </section>

        {/* 5. Time spent learning */}
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
          <div>
            <h2 className="font-display text-base font-semibold text-text">
              Time spent learning
            </h2>
            <p className="mt-1 text-xs text-text-muted">
              {progress.timeSpent?.totalHours ?? 0} hours this period, best day{' '}
              {progress.timeSpent?.bestDay || 'None yet'}.
            </p>
          </div>
          <StudyTimeBarChart days={progress.timeSpent?.days || []} />
        </section>

        {/* 6. Confidence vs performance */}
        <section className="rounded-2xl border border-accent bg-surface p-5 space-y-3">
          <div>
            <h2 className="font-display text-base font-semibold text-text">
              Confidence vs performance
            </h2>
            <p className="mt-1 text-xs text-text-muted">
              {progress.confidenceVsPerformance?.callout}
            </p>
          </div>
          {(progress.confidenceVsPerformance?.topics || []).length > 0 ? (
            <>
              <ConfidenceGroupedChart
                topics={progress.confidenceVsPerformance.topics}
              />
              <div className="flex items-center gap-4 text-xs text-text-muted">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-sand inline-block" />
                  Confidence
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-accent inline-block" />
                  Actual score
                </span>
              </div>
            </>
          ) : (
            <p className="text-xs text-text-muted py-6">
              Rate confidence before answering in Learn or Voice Viva to see calibration.
            </p>
          )}
        </section>
      </div>

      {/* Recommendations */}
      {progress.recommendations?.length > 0 && (
        <section className="rounded-2xl border border-border bg-surface p-5 space-y-2">
          <h2 className="font-display text-base font-semibold text-text">
            Recommended next actions
          </h2>
          <ul className="list-disc pl-5 text-sm text-text-muted space-y-1">
            {progress.recommendations.map((rec, i) => (
              <li key={i}>{rec}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
