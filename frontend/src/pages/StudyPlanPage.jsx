import { useEffect, useState } from 'react'
import { Check, ChevronDown, ChevronRight } from 'lucide-react'
import { useAce } from '../context/AceContext'
import { ReadinessRing } from '../components/charts'
import { ErrorTypePill } from '../components/ErrorTypePill'
import { api } from '../lib/api'

export function StudyPlanPage() {
  const {
    mode,
    activeSessionId,
    studyPlan,
    setStudyPlan,
    toggleTaskDone,
    readiness,
  } = useAce()
  const [expandedDayIds, setExpandedDayIds] = useState({})
  const [confirmRegen, setConfirmRegen] = useState(false)
  const [customDailyHours, setCustomDailyHours] = useState(
    studyPlan.dailyHours || 4
  )
  const [customDaysToExam, setCustomDaysToExam] = useState(
    studyPlan.daysToExam || 12
  )
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const loadPlan = async () => {
    if (mode !== 'live' || !activeSessionId) return
    setLoading(true)
    setErrorMsg('')
    try {
      const plan = await api.getStudyPlan(activeSessionId)
      setStudyPlan(plan)
      setCustomDailyHours(plan.dailyHours || 4)
      setCustomDaysToExam(plan.daysToExam || 12)
    } catch (err) {
      setErrorMsg(err?.message || 'Failed to load study plan.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (mode !== 'live' || !activeSessionId) return undefined
    loadPlan()
    return undefined
  }, [mode, activeSessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  const pct =
    studyPlan.totalTasksCount > 0
      ? Math.round(
          (studyPlan.completedTasksCount / studyPlan.totalTasksCount) * 100
        )
      : 0

  const toggleDayExpand = (dayId) => {
    setExpandedDayIds((prev) => ({ ...prev, [dayId]: !prev[dayId] }))
  }

  const handleApproveRegenerate = async () => {
    setErrorMsg('')
    if (mode === 'live' && activeSessionId) {
      setLoading(true)
      try {
        const fresh = await api.regeneratePlan(activeSessionId, {
          approved: true,
          study_hours_per_day: Number(customDailyHours) || 4,
          days_to_exam: Number(customDaysToExam) || 12,
        })
        setStudyPlan(fresh)
        setConfirmRegen(false)
      } catch (err) {
        setErrorMsg(err?.message || 'Could not regenerate study plan.')
      } finally {
        setLoading(false)
      }
      return
    }

    setStudyPlan((prev) => ({
      ...prev,
      completedTasksCount: 0,
      days: prev.days.map((d) => ({
        ...d,
        tasks: d.tasks.map((t) => ({ ...t, done: false })),
      })),
    }))
    setConfirmRegen(false)
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            STUDY PLAN
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            {studyPlan.daysToExam} days to your exam
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-3 no-print">
          <button
            type="button"
            onClick={() => setConfirmRegen(true)}
            className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
          >
            Regenerate plan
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
          Updating personalized study schedule...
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
              onClick={loadPlan}
              className="min-h-[36px] rounded-lg border border-border bg-surface px-3 py-1 text-xs font-medium text-text cursor-pointer"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {mode === 'live' && !activeSessionId && (
        <div className="rounded-2xl border border-border bg-surface p-5 text-sm text-text-muted">
          Create or open a study session in Add sources to generate a personalized study plan.
        </div>
      )}

      {/* Approval prompt when regenerating */}
      {confirmRegen && (
        <section
          role="alertdialog"
          aria-labelledby="regen-approval-title"
          className="rounded-2xl border-2 border-accent bg-surface p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
        >
          <div className="space-y-2">
            <h2
              id="regen-approval-title"
              className="font-display text-base font-semibold text-text"
            >
              Approve plan regeneration?
            </h2>
            <p className="text-sm text-text-muted">
              This replaces your {studyPlan.completedTasksCount} ticked tasks with a fresh schedule from the deterministic planner.
            </p>
            {mode === 'live' && (
              <div className="flex flex-wrap items-center gap-4 pt-1">
                <div className="flex items-center gap-2">
                  <label htmlFor="regen-hours" className="text-xs font-medium text-text">
                    Daily hours:
                  </label>
                  <input
                    id="regen-hours"
                    type="number"
                    min={1}
                    max={16}
                    step={0.5}
                    value={customDailyHours}
                    onChange={(e) => setCustomDailyHours(e.target.value)}
                    className="w-20 min-h-[36px] rounded-lg border border-border-input bg-surface-2 px-2.5 py-1 text-xs text-text"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <label htmlFor="regen-days" className="text-xs font-medium text-text">
                    Days to exam:
                  </label>
                  <input
                    id="regen-days"
                    type="number"
                    min={1}
                    max={365}
                    step={1}
                    value={customDaysToExam}
                    onChange={(e) => setCustomDaysToExam(e.target.value)}
                    className="w-20 min-h-[36px] rounded-lg border border-border-input bg-surface-2 px-2.5 py-1 text-xs text-text"
                  />
                </div>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              disabled={loading}
              onClick={handleApproveRegenerate}
              className="min-h-[44px] rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
            >
              Approve
            </button>
            <button
              type="button"
              onClick={() => setConfirmRegen(false)}
              className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
            >
              Cancel
            </button>
          </div>
        </section>
      )}

      {/* Overall progress */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs text-text-muted">
          <span>
            {studyPlan.completedTasksCount} of {studyPlan.totalTasksCount} tasks done
          </span>
          <span>{pct}%</span>
        </div>
        <div
          className="h-2 w-full rounded-full bg-neutral-tint overflow-hidden"
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Study plan completion"
        >
          <div
            className="h-full rounded-full bg-accent transition-all duration-300"
            style={{ width: `${pct}%` }}
          />
        </div>
      </div>

      {/* Two-column body */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: day cards */}
        <div className="lg:col-span-8 space-y-4">
          {(studyPlan.days || []).map((day) => {
            const isExpanded = day.isToday || !!expandedDayIds[day.id]
            return (
              <section
                key={day.id}
                className={`rounded-2xl bg-surface p-5 space-y-3 ${
                  day.isToday
                    ? 'border border-accent'
                    : 'border border-border'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => !day.isToday && toggleDayExpand(day.id)}
                    className={`flex items-center gap-2 text-left ${
                      day.isToday ? 'cursor-default' : 'cursor-pointer'
                    }`}
                  >
                    {!day.isToday && (
                      <span className="text-text-muted" aria-hidden="true">
                        {isExpanded ? (
                          <ChevronDown className="h-4 w-4" />
                        ) : (
                          <ChevronRight className="h-4 w-4" />
                        )}
                      </span>
                    )}
                    <h2 className="font-display text-base font-semibold text-text">
                      {day.dateLabel}
                    </h2>
                  </button>

                  {day.isToday ? (
                    <span className="inline-flex items-center rounded-full bg-accent px-3 py-1 text-xs font-medium text-on-accent">
                      {day.hoursLabel}
                    </span>
                  ) : (
                    <span className="text-xs text-text-muted">
                      {day.hoursLabel}
                    </span>
                  )}
                </div>

                <p className="text-sm text-text-muted">Goal: {day.goal}</p>

                {isExpanded && day.tasks?.length > 0 && (
                  <ul className="space-y-2.5 pt-1">
                    {day.tasks.map((task) => (
                      <li key={task.id}>
                        <label className="flex min-h-[48px] items-center justify-between gap-3 rounded-xl bg-surface-2 px-4 py-3 border border-border/60 cursor-pointer hover:border-border-input transition">
                          <span className="flex items-center gap-3 min-w-0">
                            <input
                              type="checkbox"
                              checked={task.done}
                              onChange={() =>
                                toggleTaskDone(day.id, task.id).catch((e) =>
                                  setErrorMsg(e?.message || 'Failed to update task.')
                                )
                              }
                              className="sr-only peer"
                            />
                            <span
                              aria-hidden="true"
                              className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md border transition ${
                                task.done
                                  ? 'border-accent bg-accent text-on-accent'
                                  : 'border-border-input bg-surface'
                              }`}
                            >
                              {task.done && <Check className="h-3.5 w-3.5 stroke-[2.5]" />}
                            </span>
                            <span
                              className={`text-sm ${
                                task.done ? 'text-text-muted line-through' : 'text-text'
                              }`}
                            >
                              {task.topic}
                            </span>
                          </span>
                          <span className="text-xs text-text-muted shrink-0">
                            {task.hours} h
                          </span>
                        </label>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )
          })}
        </div>

        {/* Right column */}
        <div className="lg:col-span-4 space-y-4">
          {/* Readiness ring */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Readiness
            </h2>
            <div className="flex items-center gap-4">
              <ReadinessRing percentage={readiness.overall} />
              <p className="text-sm text-text-muted leading-relaxed">
                You are {readiness.overall}% exam-ready. Plan 40%, viva 40%, coverage 20%.
              </p>
            </div>
          </section>

          {/* Focus next */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Focus next
            </h2>
            {(studyPlan.focusNext || []).length === 0 ? (
              <p className="text-xs text-text-muted">
                No weak areas flagged yet. Complete checks or viva to surface focus areas.
              </p>
            ) : (
              <ul className="space-y-2.5">
                {studyPlan.focusNext.map((item) => (
                  <li
                    key={item.topic}
                    className="flex items-center justify-between gap-2 text-sm"
                  >
                    <span className="text-text">{item.topic}</span>
                    <ErrorTypePill type={item.tag} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Review today */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Review today
            </h2>
            <p className="text-xs text-text-muted">
              Repeated mistakes return to the plan automatically.
            </p>
            {(studyPlan.reviewToday || []).length === 0 ? (
              <p className="text-xs text-text-muted">No spaced review items pending today.</p>
            ) : (
              <ul className="space-y-2">
                {studyPlan.reviewToday.map((rev) => (
                  <li
                    key={rev.concept}
                    className="flex items-center justify-between gap-2 text-sm"
                  >
                    <span className="text-text">{rev.concept}</span>
                    <span className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs font-medium text-neutral-text">
                      {rev.minutes} min
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Before you regenerate */}
          <section className="rounded-2xl border border-accent/60 bg-surface p-5 space-y-2">
            <h2 className="font-display text-base font-semibold text-text">
              Before you regenerate
            </h2>
            <p className="text-sm text-text-muted leading-relaxed">
              This replaces your ticked tasks. AceOS will ask you to approve it first.
            </p>
          </section>
        </div>
      </div>
    </div>
  )
}
