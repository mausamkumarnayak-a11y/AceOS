import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Send } from 'lucide-react'
import { useAce } from '../context/AceContext'
import { Heatmap } from '../components/Heatmap'
import { CitationChip } from '../components/CitationChip'
import { api } from '../lib/api'

export function ReportPage() {
  const navigate = useNavigate()
  const {
    mode,
    activeSessionId,
    activeRunId,
    report,
    setReport,
    setSourcesCatalog,
    readiness,
    flaggedClaims,
    setFlaggedClaims,
    openAllSources,
  } = useAce()
  const [followUpInput, setFollowUpInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [askingFollowUp, setAskingFollowUp] = useState(false)

  const fetchReport = async () => {
    if (mode !== 'live' || !activeRunId) return
    setLoading(true)
    setLoadError('')
    try {
      const rep = await api.getReport(activeRunId)
      setReport(rep)
      if (rep.sourcesCatalog) {
        setSourcesCatalog(rep.sourcesCatalog)
      }
      if (Array.isArray(rep.flaggedClaimIds)) {
        setFlaggedClaims(rep.flaggedClaimIds)
      }
    } catch (err) {
      setLoadError(err?.message || 'Report is not ready yet. Complete the research run first.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchReport()
  }, [mode, activeRunId]) // eslint-disable-line react-hooks/exhaustive-deps

  const visibleSummary = (report.summaryClaims || []).filter(
    (c) => !flaggedClaims.includes(c.id)
  )

  const handleFollowUp = async (e) => {
    e.preventDefault()
    const q = followUpInput.trim()
    if (!q) return

    if (mode === 'live' && activeSessionId) {
      setAskingFollowUp(true)
      try {
        const res = await api.askFollowup(activeSessionId, q, activeRunId)
        if (res.citations?.length > 0) {
          setSourcesCatalog((prev) => {
            const next = { ...prev }
            res.citations.forEach((cit) => {
              if (cit.chunk_id && !next[cit.chunk_id]) {
                next[cit.chunk_id] = {
                  id: cit.chunk_id,
                  kind: cit.source_kind || 'paper',
                  kindLabel: (cit.source_kind || 'Source').toUpperCase(),
                  title: cit.source_title,
                  location: `Page ${cit.page_number || 1}`,
                  url: null,
                  accessedAt: null,
                  snippet: cit.snippet,
                  conflictNote: cit.conflict_note,
                }
              }
            })
            return next
          })
        }
        setReport((prev) => ({
          ...prev,
          followUps: [res, ...(prev.followUps || [])],
        }))
        setFollowUpInput('')
      } catch (err) {
        setLoadError(err?.message || 'Could not answer follow-up question.')
      } finally {
        setAskingFollowUp(false)
      }
      return
    }

    const newItem = {
      id: `fu-${Date.now()}`,
      question: q,
      answer:
        'Based on the stored papers and syllabus, Trees (especially AVL rotations in P2022 Q3) and Graphs (BFS/DFS in P2023 Q5) carry the highest expected marks.',
      traceNote: 'search_documents -> verify_citations (0.3 s)',
      sourceIds: ['src-p2022', 'src-p2023', 'src-syl'],
    }

    setReport((prev) => ({
      ...prev,
      followUps: [newItem, ...(prev.followUps || [])],
    }))
    setFollowUpInput('')
  }

  if (mode === 'live' && !activeRunId) {
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            EXAM INTELLIGENCE REPORT
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            No report generated yet
          </h1>
        </header>
        <section className="rounded-2xl border border-border bg-surface p-6 space-y-3">
          <p className="text-sm text-text-muted">
            Start and approve a research run from your uploaded sources to generate a verified, citation-backed exam intelligence report.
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

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            EXAM INTELLIGENCE REPORT
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
              {report.subject}
            </h1>
            <span className="inline-flex items-center rounded-full bg-accent-tint px-3 py-1 text-xs font-medium text-accent-deep">
              You are {readiness.overall}% exam-ready
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={() => navigate('/viva')}
            className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
          >
            Start viva
          </button>
          <button
            type="button"
            onClick={() => navigate('/plan')}
            className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
          >
            Open study plan
          </button>
        </div>
      </header>

      {loading && (
        <div className="rounded-2xl border border-border bg-surface p-5 text-sm text-text-muted">
          Loading verified exam intelligence report...
        </div>
      )}

      {loadError && (
        <div
          role="alert"
          className="rounded-2xl border border-danger/30 bg-danger-tint p-4 flex items-center justify-between gap-3 text-sm text-danger"
        >
          <span>{loadError}</span>
          <button
            type="button"
            onClick={fetchReport}
            className="min-h-[36px] rounded-xl bg-surface px-3 py-1 text-xs font-medium text-text border border-border cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {/* Stats row */}
      <section aria-label="Report metrics" className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs text-text-muted">Papers analysed</p>
          <p className="mt-2 font-display text-3xl font-bold text-text">
            {report.stats?.papersAnalysed ?? 0}
          </p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs text-text-muted">Questions read</p>
          <p className="mt-2 font-display text-3xl font-bold text-text">
            {report.stats?.questionsRead ?? 0}
          </p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs text-text-muted">Topics scored</p>
          <p className="mt-2 font-display text-3xl font-bold text-text">
            {report.stats?.topicsScored ?? 0}
          </p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs text-text-muted">Conflicts flagged</p>
          <p className="mt-2 font-display text-3xl font-bold text-accent">
            {report.stats?.conflictsFlagged ?? 0}
          </p>
        </div>
      </section>

      {/* Main 2-column grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left column */}
        <div className="lg:col-span-8 space-y-5">
          {/* Summary */}
          <section className="rounded-2xl border border-border bg-surface p-6 space-y-3">
            <h2 className="font-display text-lg font-semibold text-text">Summary</h2>
            {visibleSummary.length === 0 ? (
              <p className="text-sm text-text-muted">
                No verified summary claims available yet.
              </p>
            ) : (
              <div className="space-y-2.5 text-sm leading-relaxed text-text">
                {visibleSummary.map((claim) => (
                  <p key={claim.id} className="flex flex-wrap items-baseline gap-2">
                    <span>{claim.text}</span>
                    {claim.sourceIds?.length > 0 && (
                      <CitationChip
                        label={`${claim.sourceIds.length} sources`}
                        claimId={claim.id}
                        claimTitle={claim.claimTitle}
                        sourceIds={claim.sourceIds}
                        supportsCount={claim.supportsCount}
                      />
                    )}
                  </p>
                ))}
              </div>
            )}
          </section>

          {/* Topic heatmap */}
          <section className="rounded-2xl border border-border bg-surface p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-lg font-semibold text-text">
                Topic heatmap
              </h2>
              <span className="text-xs text-text-muted">
                Based on frequency &amp; marks
              </span>
            </div>
            {report.heatmap?.length > 0 ? (
              <Heatmap items={report.heatmap} />
            ) : (
              <p className="text-sm text-text-muted">
                Upload syllabus or past papers to compute topic weights.
              </p>
            )}
          </section>

          {/* Predicted questions */}
          <section className="rounded-2xl border border-border bg-surface p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-lg font-semibold text-text">
                Predicted questions
              </h2>
              <span className="text-xs text-text-muted">
                Evidence-based estimates
              </span>
            </div>
            {report.predictedQuestions?.length > 0 ? (
              <ul className="space-y-3">
                {report.predictedQuestions.map((pq) => (
                  <li
                    key={pq.id}
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl bg-surface-2 px-4 py-3.5 border border-border/60"
                  >
                    <div className="space-y-1">
                      <p className="text-sm font-medium text-text">
                        {pq.question}
                      </p>
                      {pq.reason && (
                        <p className="text-xs text-text-muted">{pq.reason}</p>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <CitationChip
                        label={pq.citationLabel}
                        claimId={pq.id}
                        claimTitle={pq.question}
                        sourceIds={pq.sourceIds}
                        supportsCount={pq.sourceIds?.length || 1}
                      />
                      <span
                        className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          pq.confidence === 'High'
                            ? 'bg-success-tint text-success-text'
                            : 'bg-warning-tint text-warning-text'
                        }`}
                      >
                        {pq.confidence}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-text-muted">
                No predicted questions generated yet.
              </p>
            )}
          </section>
        </div>

        {/* Right column */}
        <div className="lg:col-span-4 space-y-5">
          {/* Conflicting information */}
          <section className="rounded-2xl border border-accent bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Conflicting information
            </h2>
            {report.conflicts?.length > 0 ? (
              <ul className="space-y-3 text-sm text-text leading-relaxed">
                {report.conflicts.map((conf) => (
                  <li key={conf.id} className="space-y-1.5">
                    <p>{conf.text}</p>
                    {conf.sourceIds?.length > 0 && (
                      <CitationChip
                        label="Inspect sources"
                        claimId={conf.id}
                        claimTitle={conf.text}
                        sourceIds={conf.sourceIds}
                        supportsCount={conf.sourceIds.length}
                        tone="accent"
                      />
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-text-muted">No source conflicts flagged.</p>
            )}
          </section>

          {/* Open questions */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Open questions
            </h2>
            {report.openQuestions?.length > 0 ? (
              <ul className="space-y-2.5 text-sm text-text-muted leading-relaxed">
                {report.openQuestions.map((oq) => (
                  <li key={oq.id}>{oq.text}</li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-text-muted">All research questions resolved.</p>
            )}
          </section>

          {/* Sources used */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-base font-semibold text-text">
                Sources used
              </h2>
              <span className="inline-flex items-center rounded-full bg-warning-tint px-2.5 py-0.5 text-xs font-medium text-warning-text">
                {report.sourceCounts?.conflicts ?? 0} conflict
              </span>
            </div>

            <dl className="space-y-2 text-sm">
              <div className="flex items-center justify-between">
                <dt className="text-text-muted">Uploaded papers</dt>
                <dd className="font-medium text-text">{report.sourceCounts?.papers ?? 0}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-text-muted">Syllabus</dt>
                <dd className="font-medium text-text">{report.sourceCounts?.syllabus ?? 0}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-text-muted">Web pages</dt>
                <dd className="font-medium text-text">{report.sourceCounts?.web ?? 0}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-text-muted">Knowledge base</dt>
                <dd className="font-medium text-text">{report.sourceCounts?.kb ?? 0}</dd>
              </div>
            </dl>

            <button
              type="button"
              onClick={openAllSources}
              className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
            >
              View all sources
            </button>
          </section>

          {/* Ask a follow-up */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Ask a follow-up
            </h2>
            <form onSubmit={handleFollowUp} className="flex gap-2">
              <input
                type="text"
                value={followUpInput}
                onChange={(e) => setFollowUpInput(e.target.value)}
                placeholder="Ask about marks, gaps, or topics..."
                aria-label="Ask a follow-up question"
                className="flex-1 min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text placeholder:text-text-muted"
              />
              <button
                type="submit"
                disabled={askingFollowUp || !followUpInput.trim()}
                aria-label="Send follow-up question"
                className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accent text-on-accent hover:bg-accent-hover disabled:opacity-50 transition cursor-pointer"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>

            {report.followUps?.length > 0 && (
              <div className="space-y-3 pt-1">
                {report.followUps.map((fu) => (
                  <div
                    key={fu.id}
                    className="rounded-xl bg-surface-2 p-3.5 border border-border space-y-1.5"
                  >
                    <p className="text-xs font-semibold text-text">{fu.question}</p>
                    <p className="text-xs text-text-muted leading-relaxed">
                      {fu.answer}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <span className="font-mono text-[11px] text-text-muted">
                        Trace: {fu.traceNote}
                      </span>
                      {fu.sourceIds?.length > 0 && (
                        <CitationChip
                          label="Sources"
                          claimId={fu.id}
                          claimTitle={fu.question}
                          sourceIds={fu.sourceIds}
                        />
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
