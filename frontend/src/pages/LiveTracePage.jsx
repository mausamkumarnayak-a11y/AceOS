import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { normalizeRunPayload, useAce } from '../context/AceContext'
import { TraceTimeline } from '../components/TraceTimeline'
import { ApprovalCard } from '../components/ApprovalCard'
import { api, streamRunEvents } from '../lib/api'

function getPlanBadgeStyle(status) {
  if (status === 'Done') return 'bg-success-tint text-success-text'
  if (status === 'Running') return 'bg-accent text-on-accent'
  if (status === 'Failed') return 'bg-warning-tint text-warning-text'
  return 'bg-neutral-tint text-neutral-text'
}

export function LiveTracePage() {
  const navigate = useNavigate()
  const {
    mode,
    activeRunId,
    traceRun,
    setTraceRun,
    setReport,
    setSourcesCatalog,
    setFlaggedClaims,
  } = useAce()

  const [editingPlan, setEditingPlan] = useState(false)
  const [newStepTitle, setNewStepTitle] = useState('')
  const [answerInput, setAnswerInput] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const [loadingRun, setLoadingRun] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [streamNonce, setStreamNonce] = useState(0)

  const syncRun = async () => {
    if (mode !== 'live' || !activeRunId) return null
    setLoadingRun(true)
    try {
      const fresh = await api.getRun(activeRunId)
      const normalized = normalizeRunPayload(fresh)
      setTraceRun(normalized)
      setErrorMsg('')

      if (fresh.status === 'completed' && fresh.report_id) {
        const rep = await api.getReport(activeRunId)
        if (rep) {
          setReport(rep)
          if (rep.sourcesCatalog) setSourcesCatalog(rep.sourcesCatalog)
          if (Array.isArray(rep.flaggedClaimIds)) {
            setFlaggedClaims(rep.flaggedClaimIds)
          }
        }
      }
      return normalized
    } catch (err) {
      setErrorMsg(err?.message || 'Could not load research run.')
      return null
    } finally {
      setLoadingRun(false)
    }
  }

  // Sync live run state + manage single deduplicated SSE stream when mode === 'live'
  useEffect(() => {
    if (mode !== 'live' || !activeRunId) return undefined

    let cancelled = false
    const controller = new AbortController()

    syncRun().then((initial) => {
      if (cancelled || !initial) return
      if (['completed', 'failed', 'stopped', 'rejected'].includes(initial.status)) {
        return
      }
      const lastSeq =
        initial.events?.length > 0
          ? initial.events[initial.events.length - 1].seq || 0
          : 0

      streamRunEvents(activeRunId, {
        afterSeq: lastSeq,
        signal: controller.signal,
        onEvent: (evt) => {
          if (cancelled) return
          setTraceRun((prev) => {
            const exists = (prev.events || []).some(
              (e) =>
                (evt.id && e.id === evt.id) ||
                (evt.seq != null && e.seq === evt.seq)
            )
            if (exists) return prev
            const mapped = {
              id: evt.id,
              seq: evt.seq,
              event_type: evt.event_type,
              agent: evt.agent_name || 'Agent',
              summary: evt.description,
              tool: evt.event_type,
              toolArgs: null,
              status: evt.status === 'Warning' ? 'Retry 1' : evt.status || 'OK',
              duration: null,
              observation: evt.description,
              inputJson: evt.metadata || null,
              outputJson: null,
            }
            const nextEvents = [...(prev.events || []), mapped].sort(
              (a, b) => (a.seq ?? 0) - (b.seq ?? 0)
            )
            const nextStatus =
              evt.event_type === 'report_generated'
                ? 'completed'
                : evt.event_type === 'research_stopped'
                  ? 'stopped'
                  : evt.event_type === 'research_failed'
                    ? 'failed'
                    : prev.status
            return {
              ...prev,
              status: nextStatus,
              events: nextEvents,
            }
          })
          if (
            [
              'report_generated',
              'research_stopped',
              'research_failed',
              'analysis_completed',
              'approval_requested',
              'plan_approved',
            ].includes(evt.event_type)
          ) {
            syncRun()
          }
        },
        onError: (err) => {
          if (!cancelled) {
            setErrorMsg(err?.message || 'Live stream disconnected. Syncing state...')
            syncRun()
          }
        },
        onClose: () => {
          if (!cancelled) syncRun()
        },
      })
    })

    return () => {
      cancelled = true
      controller.abort()
    }
  }, [mode, activeRunId, streamNonce]) // eslint-disable-line react-hooks/exhaustive-deps

  const progressPct = Math.min(
    100,
    Math.round((traceRun.currentStep / Math.max(1, traceRun.totalSteps)) * 100)
  )

  const appendAudit = (text, nextFields = {}) => {
    const time = new Date().toTimeString().slice(0, 5)
    setTraceRun((prev) => ({
      ...prev,
      ...nextFields,
      auditLog: [
        ...prev.auditLog,
        { id: `log-${Date.now()}`, time, text },
      ],
    }))
  }

  const handleStopRun = async () => {
    setErrorMsg('')
    if (mode === 'live' && activeRunId) {
      setActionBusy(true)
      try {
        const res = await api.stopRun(activeRunId)
        setTraceRun(normalizeRunPayload(res))
      } catch (err) {
        setErrorMsg(err?.message || 'Failed to stop run.')
      } finally {
        setActionBusy(false)
      }
      return
    }

    appendAudit('Run stopped by user', {
      status: 'stopped',
      plan: traceRun.plan.map((s) =>
        s.status === 'Running' ? { ...s, status: 'Failed' } : s
      ),
      events: traceRun.events.map((e) =>
        e.status === 'Running'
          ? { ...e, status: 'Failed', observation: 'Stopped by user.' }
          : e
      ),
    })
  }

  const handleApprove = async () => {
    setErrorMsg('')
    if (mode === 'live' && activeRunId) {
      setActionBusy(true)
      try {
        const res = await api.approveAction(activeRunId, {
          decision: 'approve',
          edited_plan: traceRun.plan,
          wait: false,
        })
        setTraceRun(normalizeRunPayload(res))
        setStreamNonce((n) => n + 1)
      } catch (err) {
        setErrorMsg(err?.message || 'Approval failed.')
      } finally {
        setActionBusy(false)
      }
      return
    }

    const time = new Date().toTimeString().slice(0, 5)
    setTraceRun((prev) => ({
      ...prev,
      status: 'completed',
      currentStep: prev.totalSteps,
      approvalRequest: { ...prev.approvalRequest, status: 'approved' },
      plan: prev.plan.map((s) => ({ ...s, status: 'Done' })),
      events: [
        ...prev.events.map((e) =>
          e.status === 'Running'
            ? {
                ...e,
                status: 'OK',
                duration: '0.4 s',
                observation: 'Observed: Matched P2021-Q4 to Syllabus Unit 3.',
              }
            : e
        ),
        {
          id: `evt-${Date.now()}`,
          agent: 'Verifier',
          tool: 'verify_citations',
          toolArgs: '"Data Structures report"',
          status: 'OK',
          duration: '0.3 s',
          observation: 'Observed: All claims linked to stored chunk IDs; 2 conflicts flagged.',
          inputJson: { claimsChecked: 11 },
          outputJson: { verified: 9, openQuestions: 2, conflicts: 2 },
        },
      ],
      auditLog: [
        ...prev.auditLog,
        { id: `log-${Date.now()}`, time, text: 'Approved URL fetch' },
        { id: `log-${Date.now() + 1}`, time, text: 'Report verified' },
      ],
    }))
  }

  const handleReject = async () => {
    setErrorMsg('')
    if (mode === 'live' && activeRunId) {
      setActionBusy(true)
      try {
        const res = await api.approveAction(activeRunId, {
          decision: 'reject',
          reason: 'Rejected by user',
        })
        setTraceRun(normalizeRunPayload(res))
      } catch (err) {
        setErrorMsg(err?.message || 'Rejection failed.')
      } finally {
        setActionBusy(false)
      }
      return
    }

    const time = new Date().toTimeString().slice(0, 5)
    setTraceRun((prev) => ({
      ...prev,
      status: 'running',
      approvalRequest: { ...prev.approvalRequest, status: 'rejected' },
      events: [
        ...prev.events,
        {
          id: `evt-${Date.now()}`,
          agent: 'Researcher',
          tool: 'lookup_knowledge_base',
          toolArgs: '"AVL tree scope"',
          status: 'Fallback',
          duration: '0.2 s',
          observation: 'URL fetch rejected by user; used local knowledge base instead.',
        },
      ],
      auditLog: [
        ...prev.auditLog,
        { id: `log-${Date.now()}`, time, text: 'Rejected URL fetch (fallback used)' },
      ],
    }))
  }

  const handleAnswerSubmit = async (e) => {
    e.preventDefault()
    if (!answerInput.trim()) return
    const val = answerInput.trim()

    if (mode === 'live' && activeRunId) {
      setActionBusy(true)
      try {
        const res = await api.answerQuestion(activeRunId, {
          answer: val,
          document_id: traceRun.askUser?.document_id,
        })
        setTraceRun(normalizeRunPayload(res))
        setAnswerInput('')
      } catch (err) {
        setErrorMsg(err?.message || 'Could not submit answer.')
      } finally {
        setActionBusy(false)
      }
      return
    }

    const time = new Date().toTimeString().slice(0, 5)
    setTraceRun((prev) => ({
      ...prev,
      askUser: { ...prev.askUser, answeredValue: val },
      auditLog: [
        ...prev.auditLog,
        { id: `log-${Date.now()}`, time, text: `Answered paper_3.pdf year: ${val}` },
      ],
    }))
    setAnswerInput('')
  }

  const renameStep = (id, title) => {
    setTraceRun((prev) => ({
      ...prev,
      plan: prev.plan.map((s) => (s.id === id ? { ...s, title } : s)),
    }))
  }

  const moveStep = (index, dir) => {
    const target = index + dir
    if (target < 0 || target >= traceRun.plan.length) return
    setTraceRun((prev) => {
      const next = [...prev.plan]
      const [item] = next.splice(index, 1)
      next.splice(target, 0, item)
      return { ...prev, plan: next }
    })
  }

  const deleteStep = (id) => {
    setTraceRun((prev) => ({
      ...prev,
      plan: prev.plan.filter((s) => s.id !== id),
    }))
  }

  const addStep = () => {
    if (!newStepTitle.trim()) return
    setTraceRun((prev) => ({
      ...prev,
      plan: [
        ...prev.plan,
        { id: `step-${Date.now()}`, title: newStepTitle.trim(), status: 'Pending' },
      ],
    }))
    setNewStepTitle('')
  }

  const handleToggleEditPlan = async () => {
    if (editingPlan) {
      const cleaned = (traceRun.plan || []).filter((s) => (s.title || '').trim().length > 0)
      if (cleaned.length === 0) {
        setErrorMsg('Keep at least one non-empty step in the research plan.')
        return
      }
      setErrorMsg('')
      if (mode === 'live' && activeRunId) {
        setActionBusy(true)
        try {
          const res = await api.updatePlan(activeRunId, cleaned)
          setTraceRun(normalizeRunPayload(res))
        } catch (err) {
          setErrorMsg(err?.message || 'Failed to save plan.')
          setActionBusy(false)
          return
        } finally {
          setActionBusy(false)
        }
      } else {
        appendAudit('Plan updated by user')
      }
    }
    setEditingPlan((prev) => !prev)
  }

  if (mode === 'live' && !activeRunId) {
    return (
      <div className="space-y-6">
        <header className="space-y-1.5">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            RESEARCH RUN
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Live agent trace
          </h1>
        </header>
        <section className="rounded-2xl border border-border bg-surface p-6 space-y-3">
          <p className="text-sm text-text-muted">
            No active research run for this session yet. Add your study sources and choose outputs to start planning.
          </p>
          <button
            type="button"
            onClick={() => navigate('/outputs')}
            className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
          >
            Choose outputs
          </button>
        </section>
      </div>
    )
  }

  const statusLabel =
    traceRun.status === 'completed'
      ? `Completed, ${traceRun.totalSteps} of ${traceRun.totalSteps}`
      : traceRun.status === 'awaiting_approval'
        ? `Awaiting approval, step ${traceRun.currentStep} of ${traceRun.totalSteps}`
        : traceRun.status === 'stopped' || traceRun.status === 'rejected'
          ? `Stopped at step ${traceRun.currentStep} of ${traceRun.totalSteps}`
          : `Running, step ${traceRun.currentStep} of ${traceRun.totalSteps}`

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            RESEARCH RUN
          </p>
          {traceRun.isReplay && (
            <span className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs font-medium text-neutral-text">
              Sample run replay
            </span>
          )}
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-text">
            {traceRun.goal}
          </h1>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <span className="inline-flex min-h-[36px] items-center rounded-full bg-accent-tint px-3.5 py-1 text-xs font-medium text-accent-deep">
              {statusLabel}
            </span>

            {traceRun.status === 'completed' ? (
              <button
                type="button"
                onClick={() => navigate('/report')}
                className="min-h-[44px] rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
              >
                View report
              </button>
            ) : (
              <button
                type="button"
                onClick={handleStopRun}
                disabled={
                  actionBusy ||
                  traceRun.status === 'stopped' ||
                  traceRun.status === 'rejected'
                }
                className="min-h-[44px] rounded-xl bg-danger px-4 py-2 text-sm font-medium text-on-accent hover:bg-danger-hover disabled:opacity-50 transition cursor-pointer"
              >
                Stop run
              </button>
            )}
          </div>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="rounded-xl border border-danger/30 bg-danger-tint px-4 py-2.5 flex items-center justify-between gap-3 text-xs font-medium text-danger"
          >
            <span>{errorMsg}</span>
            {mode === 'live' && activeRunId && (
              <button
                type="button"
                onClick={() => setStreamNonce((n) => n + 1)}
                className="min-h-[32px] rounded-lg border border-border bg-surface px-3 py-1 text-xs font-medium text-text cursor-pointer"
              >
                Retry sync
              </button>
            )}
          </div>
        )}

        {loadingRun && (
          <p className="text-xs text-text-muted">Syncing live research state...</p>
        )}

        {/* Thin progress bar */}
        <div
          className="h-1.5 w-full rounded-full bg-neutral-tint overflow-hidden"
          role="progressbar"
          aria-valuenow={progressPct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Research run progress"
        >
          <div
            className="h-full rounded-full bg-accent transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </header>

      {/* Three-column workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: Plan (editable) */}
        <section className="lg:col-span-4 rounded-2xl border border-border bg-surface p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-semibold text-text">
              Plan (editable)
            </h2>
            {editingPlan && (
              <span className="text-xs font-medium text-accent-deep">Editing</span>
            )}
          </div>

          <ol className="space-y-2.5">
            {traceRun.plan.map((step, idx) => (
              <li
                key={step.id}
                className="flex items-center justify-between gap-2 rounded-xl bg-surface-2 px-3 py-2.5 border border-border/60"
              >
                {editingPlan ? (
                  <div className="flex-1 flex items-center gap-1.5 min-w-0">
                    <input
                      type="text"
                      value={step.title}
                      aria-label={`Step ${idx + 1} title`}
                      onChange={(e) => renameStep(step.id, e.target.value)}
                      className="flex-1 min-w-0 rounded-lg border border-border-input bg-surface px-2.5 py-1.5 text-xs text-text"
                    />
                    <button
                      type="button"
                      onClick={() => moveStep(idx, -1)}
                      aria-label={`Move step ${idx + 1} up`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg hover:bg-surface text-text-muted cursor-pointer"
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveStep(idx, 1)}
                      aria-label={`Move step ${idx + 1} down`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg hover:bg-surface text-text-muted cursor-pointer"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => deleteStep(step.id)}
                      aria-label={`Delete step ${idx + 1}`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg hover:bg-surface text-danger cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <>
                    <span className="text-sm text-text truncate">
                      {idx + 1}. {step.title}
                    </span>
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium shrink-0 ${getPlanBadgeStyle(
                        step.status
                      )}`}
                    >
                      {step.status}
                    </span>
                  </>
                )}
              </li>
            ))}
          </ol>

          {editingPlan && (
            <div className="flex gap-2">
              <input
                type="text"
                value={newStepTitle}
                onChange={(e) => setNewStepTitle(e.target.value)}
                placeholder="Add sub-question..."
                className="flex-1 min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-xs text-text"
              />
              <button
                type="button"
                onClick={addStep}
                aria-label="Add plan step"
                className="inline-flex min-h-[44px] items-center justify-center rounded-xl bg-accent px-3 text-on-accent hover:bg-accent-hover cursor-pointer"
              >
                <Plus className="h-4 w-4" />
              </button>
            </div>
          )}

          <button
            type="button"
            disabled={actionBusy || traceRun.status === 'completed'}
            onClick={handleToggleEditPlan}
            className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 disabled:opacity-50 transition cursor-pointer"
          >
            {editingPlan ? 'Save plan' : 'Edit plan'}
          </button>
        </section>

        {/* Center: Agent trace */}
        <section className="lg:col-span-5 rounded-2xl border border-border bg-surface p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-base font-semibold text-text">
              Agent trace
            </h2>
            <span className="text-xs text-text-muted">Click any event for JSON</span>
          </div>
          <TraceTimeline events={traceRun.events} />
        </section>

        {/* Right: Approval, Question for you, Audit log */}
        <div className="lg:col-span-3 space-y-4">
          <ApprovalCard
            approval={traceRun.approvalRequest}
            onApprove={handleApprove}
            onReject={handleReject}
            busy={actionBusy}
          />

          {traceRun.askUser && (
            <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
              <h2 className="font-display text-base font-semibold text-text">
                Question for you
              </h2>
              <p className="text-sm text-text leading-relaxed">
                {traceRun.askUser.question}
              </p>
              {traceRun.askUser.answeredValue ? (
                <div className="rounded-xl bg-success-tint px-3.5 py-2.5 text-xs font-medium text-success-text">
                  Answered: {traceRun.askUser.answeredValue}
                </div>
              ) : (
                <form onSubmit={handleAnswerSubmit} className="space-y-2.5">
                  <input
                    type="text"
                    value={answerInput}
                    onChange={(e) => setAnswerInput(e.target.value)}
                    placeholder={traceRun.askUser.placeholder || 'e.g. 2023'}
                    aria-label={traceRun.askUser.question}
                    className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3.5 py-2 text-sm text-text placeholder:text-text-muted"
                  />
                  {answerInput.trim() && (
                    <button
                      type="submit"
                      disabled={actionBusy}
                      className="w-full min-h-[44px] rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
                    >
                      Submit answer
                    </button>
                  )}
                </form>
              )}
            </section>
          )}

          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Audit log
            </h2>
            <ul className="space-y-1.5 text-xs text-text-muted">
              {traceRun.auditLog.map((item) => (
                <li key={item.id} className="flex gap-2">
                  <span className="font-mono text-text-muted shrink-0">
                    {item.time}
                  </span>
                  <span className="text-text">{item.text}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  )
}
