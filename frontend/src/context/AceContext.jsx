import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { SAMPLE_DATA } from '../lib/sampleData'
import { api } from '../lib/api'

const AceContext = createContext(null)

const SESSION_KEY = 'aceos_active_session_id'
const RUN_KEY = 'aceos_active_run_id'
const MODE_KEY = 'aceos_mode'
const DEMO_SESSION_KEY = 'aceos_demo_session_id'

const EMPTY_LIVE_TRACE = {
  id: null,
  goal: 'No active research run yet',
  status: 'idle',
  currentStep: 0,
  totalSteps: 0,
  isReplay: false,
  plan: [],
  events: [],
  approvalRequest: null,
  askUser: null,
  auditLog: [],
  report_id: null,
  error_message: null,
}

const EMPTY_LIVE_REPORT = {
  subject: 'Exam Intelligence Report',
  stats: { papersAnalysed: 0, questionsRead: 0, topicsScored: 0, conflictsFlagged: 0 },
  summaryClaims: [],
  heatmap: [],
  predictedQuestions: [],
  conflicts: [],
  openQuestions: [],
  sourceCounts: { papers: 0, syllabus: 0, web: 0, kb: 0, conflicts: 0 },
  followUps: [],
}

const EMPTY_LIVE_PLAN = {
  daysToExam: 12,
  dailyHours: 4,
  completedTasksCount: 0,
  totalTasksCount: 0,
  days: [],
  focusNext: [],
  reviewToday: [],
  readiness: { overall: 0, planCompletionPct: 0, vivaAvgPct: 0, coveragePct: 0 },
}

const EMPTY_LIVE_VIVA = {
  questions: [],
  initialIndex: 0,
  initialAttempts: [],
  initialDraftTranscript: '',
}

const EMPTY_LIVE_PROGRESS = {
  has_sufficient_data: false,
  readiness: { overall: 0, planCompletionPct: 0, vivaAvgPct: 0, coveragePct: 0 },
  focusNext: [],
  topicsMastered: [],
  totalTopicsCount: 0,
  repeatedlyForgotten: [],
  mistakes: { total: 0, byType: [], mostRepeated: null },
  quizPerformance: [],
  timeSpent: { totalHours: 0, bestDay: null, days: [] },
  confidenceVsPerformance: { callout: '', topics: [] },
  recommendations: [],
}

function clone(obj) {
  return JSON.parse(JSON.stringify(obj))
}

function mapRunEventToTimeline(evt) {
  const statusMap = {
    OK: 'OK',
    Running: 'Running',
    Waiting: 'Waiting',
    Warning: 'Retry 1',
    Failed: 'Failed',
    Stopped: 'Failed',
    Rejected: 'Failed',
  }
  return {
    id: evt.id,
    seq: evt.seq,
    event_type: evt.event_type,
    agent: evt.agent_name || evt.agent || 'Agent',
    summary: evt.description,
    tool: evt.event_type,
    toolArgs: null,
    status: statusMap[evt.status] || evt.status || 'OK',
    duration: null,
    observation: evt.description,
    inputJson: evt.metadata || null,
    outputJson: null,
  }
}

export function normalizeRunPayload(runData) {
  return {
    id: runData.id,
    goal: runData.goal,
    status: runData.status,
    currentStep: runData.currentStep ?? 0,
    totalSteps: runData.totalSteps ?? 8,
    isReplay: !!runData.isReplay,
    plan: runData.plan || [],
    events: (runData.events || []).map(mapRunEventToTimeline),
    approvalRequest: runData.approvalRequest || null,
    askUser: runData.askUser || null,
    auditLog: (runData.auditLog || []).map((a) => ({
      id: a.id,
      time: a.time,
      text: a.text,
    })),
    report_id: runData.report_id || null,
    error_message: runData.error_message || null,
  }
}

export function AceProvider({ children }) {
  const [mode, setMode] = useState(() => sessionStorage.getItem(MODE_KEY) || 'live')
  const [activeSessionId, setActiveSessionId] = useState(
    () => sessionStorage.getItem(SESSION_KEY) || null
  )
  // Id of the built-in demo (sample-data) session, if this tab created one.
  const [demoSessionId, setDemoSessionId] = useState(
    () => sessionStorage.getItem(DEMO_SESSION_KEY) || null
  )
  const isDemoSession = Boolean(activeSessionId && demoSessionId === activeSessionId)
  const [activeRunId, setActiveRunId] = useState(
    () => sessionStorage.getItem(RUN_KEY) || null
  )

  const isExplicitSample =
    typeof window !== 'undefined' && sessionStorage.getItem(MODE_KEY) === 'sample'

  const [session, setSession] = useState(() =>
    isExplicitSample
      ? clone(SAMPLE_DATA.session)
      : {
          id: sessionStorage.getItem(SESSION_KEY) || 'new',
          subject: '',
          examDate: '2026-12-30',
          daysToExam: 12,
          studyHoursPerDay: 4,
          topicPrompt: '',
          language: 'English',
          selectedOutputs: ['cited_report', 'topic_heatmap', 'predicted_questions', 'study_plan'],
          sources: [],
        }
  )
  const [traceRun, setTraceRun] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.traceRun) : clone(EMPTY_LIVE_TRACE)
  )
  const [sourcesCatalog, setSourcesCatalog] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.sourcesCatalog) : {}
  )
  const [report, setReport] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.report) : clone(EMPTY_LIVE_REPORT)
  )
  const [learnConcepts, setLearnConcepts] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.learnConcepts) : []
  )
  const [studyPlan, setStudyPlan] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.studyPlan) : clone(EMPTY_LIVE_PLAN)
  )
  const [vivaData, setVivaData] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.viva) : clone(EMPTY_LIVE_VIVA)
  )
  const [progress, setProgress] = useState(() =>
    isExplicitSample ? clone(SAMPLE_DATA.progress) : clone(EMPTY_LIVE_PROGRESS)
  )
  const [reviewQueue, setReviewQueue] = useState(() =>
    isExplicitSample ? ['AVL rotations', 'Dijkstra relaxation'] : []
  )
  const [flaggedClaims, setFlaggedClaims] = useState([])
  const [sampleModalOpen, setSampleModalOpen] = useState(false)
  const [bootingSession, setBootingSession] = useState(
    () => !isExplicitSample && Boolean(sessionStorage.getItem(SESSION_KEY))
  )

  const [drawer, setDrawer] = useState({
    open: false,
    mode: 'claim',
    claimId: null,
    claimTitle: '',
    supportsCount: 2,
    sourceIds: [],
  })

  // Persist live IDs cleanly
  useEffect(() => {
    sessionStorage.setItem(MODE_KEY, mode)
    if (activeSessionId) sessionStorage.setItem(SESSION_KEY, activeSessionId)
    else sessionStorage.removeItem(SESSION_KEY)
    if (activeRunId) sessionStorage.setItem(RUN_KEY, activeRunId)
    else sessionStorage.removeItem(RUN_KEY)
    if (demoSessionId) sessionStorage.setItem(DEMO_SESSION_KEY, demoSessionId)
    else sessionStorage.removeItem(DEMO_SESSION_KEY)
  }, [mode, activeSessionId, activeRunId, demoSessionId])

  // Boot: restore live session if saved, otherwise load /api/sample
  useEffect(() => {
    let active = true
    if (mode === 'live' && activeSessionId) {
      const sessionReq = api.getSession(activeSessionId)
      const runReq = activeRunId ? api.getRun(activeRunId).catch(() => null) : Promise.resolve(null)
      Promise.all([sessionReq, runReq])
        .then(([sess, r]) => {
          if (!active) return
          setSession({
            id: sess.id,
            subject: sess.subject,
            examDate: sess.exam_date || '2026-12-30',
            daysToExam: sess.days_to_exam,
            studyHoursPerDay: sess.study_hours_per_day,
            topicPrompt: sess.topic_prompt,
            language: sess.language,
            selectedOutputs: sess.selected_outputs || [],
            sources: (sess.sources || []).map((d) => ({
              id: d.id,
              kind: d.kind,
              name: d.title,
              meta: d.meta_label || d.mime_type || d.kind,
              url: d.url,
              accessedAt: d.accessed_at,
              chunkCount: d.chunk_count,
              extractionNote: d.extraction_note,
            })),
          })
          if (r) {
            setTraceRun(normalizeRunPayload(r))
            if (r.status === 'completed' && r.report_id && activeRunId) {
              api
                .getReport(activeRunId)
                .then((rep) => {
                  if (!active || !rep) return
                  setReport(rep)
                  if (rep.sourcesCatalog) setSourcesCatalog(rep.sourcesCatalog)
                  if (Array.isArray(rep.flaggedClaimIds)) {
                    setFlaggedClaims(rep.flaggedClaimIds)
                  }
                })
                .catch(() => {})
            }
          }
        })
        .catch((err) => {
          if (!active) return
          // If saved session expired/missing, clear IDs and stay in clean empty live state
          if (err?.status === 404 || err?.status === 403) {
            setActiveSessionId(null)
            setActiveRunId(null)
            setSession({
              id: 'new',
              subject: '',
              examDate: '2026-12-30',
              daysToExam: 12,
              studyHoursPerDay: 4,
              topicPrompt: '',
              language: 'English',
              selectedOutputs: ['cited_report', 'topic_heatmap', 'predicted_questions', 'study_plan'],
              sources: [],
            })
            setTraceRun(clone(EMPTY_LIVE_TRACE))
            setSourcesCatalog({})
            setReport(clone(EMPTY_LIVE_REPORT))
            setStudyPlan(clone(EMPTY_LIVE_PLAN))
            setVivaData(clone(EMPTY_LIVE_VIVA))
            setProgress(clone(EMPTY_LIVE_PROGRESS))
            setReviewQueue([])
          }
        })
        .finally(() => {
          if (active) setBootingSession(false)
        })
    } else {
      setBootingSession(false)
    }
    return () => {
      active = false
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const readiness = useMemo(() => {
    if (mode === 'live') {
      return (
        studyPlan?.readiness ||
        progress?.readiness || {
          overall: 0,
          planCompletionPct: 0,
          vivaAvgPct: 0,
          coveragePct: 0,
        }
      )
    }
    const planPct =
      studyPlan.totalTasksCount > 0
        ? Math.round((studyPlan.completedTasksCount / studyPlan.totalTasksCount) * 100)
        : 0
    const attempts = vivaData.initialAttempts || []
    const vivaAvgPct =
      attempts.length > 0
        ? Math.round(
            (attempts.reduce((acc, a) => acc + a.score, 0) / (attempts.length * 10)) * 100
          )
        : progress.readiness.vivaAvgPct
    const coveragePct = progress.readiness.coveragePct ?? 100
    const overall = Math.round(planPct * 0.4 + vivaAvgPct * 0.4 + coveragePct * 0.2)
    return {
      overall,
      planCompletionPct: planPct,
      vivaAvgPct,
      coveragePct,
    }
  }, [mode, studyPlan, vivaData.initialAttempts, progress.readiness])

  const resetLiveDataSlices = useCallback(() => {
    setTraceRun(clone(EMPTY_LIVE_TRACE))
    setSourcesCatalog({})
    setReport(clone(EMPTY_LIVE_REPORT))
    setStudyPlan(clone(EMPTY_LIVE_PLAN))
    setVivaData(clone(EMPTY_LIVE_VIVA))
    setProgress(clone(EMPTY_LIVE_PROGRESS))
    setReviewQueue([])
    setFlaggedClaims([])
  }, [])

  const ensureLiveSession = useCallback(
    async (overrides = {}) => {
      // Never reuse the demo session: it holds the demo files, which would leak into the
      // student's own subject (e.g. Data Structures papers showing up for Geography).
      if (mode === 'live' && activeSessionId && !isDemoSession) {
        return activeSessionId
      }
      const created = await api.createSession({
        subject: overrides.subject ?? (mode === 'sample' ? 'Untitled Subject' : session.subject) ?? 'Untitled Subject',
        examDate: overrides.examDate ?? session.examDate ?? '2026-12-30',
        daysToExam: overrides.daysToExam ?? session.daysToExam ?? 12,
        studyHoursPerDay: overrides.studyHoursPerDay ?? session.studyHoursPerDay ?? 4,
        topicPrompt: overrides.topicPrompt ?? (mode === 'sample' ? '' : session.topicPrompt) ?? '',
        language: overrides.language ?? session.language ?? 'English',
        selectedOutputs:
          overrides.selectedOutputs ??
          session.selectedOutputs ?? [
            'cited_report',
            'topic_heatmap',
            'predicted_questions',
            'study_plan',
          ],
      })
      setMode('live')
      setDemoSessionId(null)
      setActiveSessionId(created.id)
      setActiveRunId(null)
      resetLiveDataSlices()
      setSession((prev) => ({
        ...prev,
        id: created.id,
        subject: created.subject,
        topicPrompt: created.topic_prompt,
        sources: overrides.keepSources && !isDemoSession ? prev.sources : [],
      }))
      return created.id
    },
    [mode, activeSessionId, isDemoSession, session, resetLiveDataSlices]
  )

  const startFreshSession = useCallback(() => {
    setMode('live')
    setDemoSessionId(null)
    setActiveSessionId(null)
    setActiveRunId(null)
    resetLiveDataSlices()
    setSession({
      id: 'new',
      subject: '',
      examDate: '2026-12-30',
      daysToExam: 12,
      studyHoursPerDay: 4,
      topicPrompt: '',
      language: 'English',
      selectedOutputs: [
        'cited_report',
        'topic_heatmap',
        'predicted_questions',
        'study_plan',
      ],
      sources: [],
    })
  }, [resetLiveDataSlices])

  const openClaimSources = ({ claimId, claimTitle, sourceIds, supportsCount = 2 }) => {
    setDrawer({
      open: true,
      mode: 'claim',
      claimId: claimId || null,
      claimTitle: claimTitle || 'Claim verification',
      supportsCount,
      sourceIds: sourceIds || [],
    })
  }

  const openAllSources = () => {
    setDrawer({
      open: true,
      mode: 'all',
      claimId: null,
      claimTitle: 'All sources used in this report',
      supportsCount: Object.keys(sourcesCatalog).length,
      sourceIds: Object.keys(sourcesCatalog),
    })
  }

  const closeDrawer = () => {
    setDrawer((prev) => ({ ...prev, open: false }))
  }

  const flagClaimAsWrong = async (claimId, sourceTitle, sourceIds = []) => {
    if (mode === 'live' && activeRunId && claimId) {
      const res = await api.flagClaim(activeRunId, {
        claim_id: claimId,
        source_ids: sourceIds,
        source_title: sourceTitle || null,
        flagged: true,
      })
      setFlaggedClaims(res.flaggedClaimIds || [claimId])
      const refreshed = await api.getRun(activeRunId).catch(() => null)
      if (refreshed) setTraceRun(normalizeRunPayload(refreshed))
      closeDrawer()
      return
    }
    if (claimId) {
      setFlaggedClaims((prev) => (prev.includes(claimId) ? prev : [...prev, claimId]))
    }
    const now = new Date()
    const time = now.toTimeString().slice(0, 5)
    setTraceRun((prev) => ({
      ...prev,
      auditLog: [
        ...prev.auditLog,
        {
          id: `log-${Date.now()}`,
          time,
          text: `Flagged source claim (${sourceTitle || claimId})`,
        },
      ],
    }))
    closeDrawer()
  }

  const loadSampleReplay = () => {
    setMode('sample')
    setActiveSessionId(null)
    setActiveRunId(null)
    setSession(clone(SAMPLE_DATA.session))
    setTraceRun(clone(SAMPLE_DATA.traceRun))
    setSourcesCatalog(clone(SAMPLE_DATA.sourcesCatalog))
    setReport(clone(SAMPLE_DATA.report))
    setLearnConcepts(clone(SAMPLE_DATA.learnConcepts))
    setStudyPlan(clone(SAMPLE_DATA.studyPlan))
    setVivaData(clone(SAMPLE_DATA.viva))
    setProgress(clone(SAMPLE_DATA.progress))
    setFlaggedClaims([])
    setSampleModalOpen(false)
  }

  const runLiveOnSample = async () => {
    const created = await api.createSession({
      subject: 'Data Structures',
      examDate: '2026-12-30',
      daysToExam: 12,
      studyHoursPerDay: 4,
      topicPrompt:
        'Analyze Data Structures past papers and syllabus for Trees, AVL rotations, Graphs, and Sorting.',
      language: 'English',
      selectedOutputs: [
        'cited_report',
        'topic_heatmap',
        'predicted_questions',
        'study_plan',
      ],
    })

    const formData = new FormData()
    formData.append(
      'files',
      new File(
        [
          'Unit 1: Trees, AVL rotations, balance factor\nUnit 2: Graphs, BFS and DFS\nUnit 3: Sorting, Quicksort, Mergesort\nUnit 4: Hashing, collision chaining',
        ],
        'Syllabus_DataStructures.txt',
        { type: 'text/plain' }
      )
    )
    formData.append(
      'files',
      new File(
        [
          'Q3. Explain AVL rotations (LL, RR, LR, RL) with a suitable example (8 marks).\nQ4. Compare BFS and DFS with complexity (10 marks).',
        ],
        'Paper_2022.txt',
        { type: 'text/plain' }
      )
    )
    formData.append(
      'files',
      new File(
        [
          'Q2. Trace AVL tree insertions 10, 20, 30 and show balance factor updates (8 marks).\nQ5. Trace Quicksort and analyze worst-case O(n^2) complexity (10 marks).',
        ],
        'Paper_2023.txt',
        { type: 'text/plain' }
      )
    )

    const uploadedRes = await api.uploadFiles(created.id, formData)
    const runRes = await api.startRun(created.id, {
      goal: 'What will be asked in Data Structures?',
    })

    setMode('live')
    setDemoSessionId(created.id)
    setActiveSessionId(created.id)
    setActiveRunId(runRes.id)
    resetLiveDataSlices()
    setSession({
      id: created.id,
      subject: created.subject,
      examDate: created.exam_date || '2026-12-30',
      daysToExam: created.days_to_exam,
      studyHoursPerDay: created.study_hours_per_day,
      topicPrompt: created.topic_prompt,
      language: created.language,
      selectedOutputs: created.selected_outputs || [],
      sources: (uploadedRes.uploaded || []).map((d) => ({
        id: d.id,
        kind: d.kind,
        name: d.title,
        meta: d.meta_label || 'Text',
        url: d.url,
        accessedAt: d.accessed_at,
        chunkCount: d.chunk_count,
      })),
    })
    setTraceRun(normalizeRunPayload(runRes))
    setSampleModalOpen(false)
  }

  const startNewRun = (goalText) => {
    const goal = goalText || `What will be asked in ${session.subject || 'your exam'}?`
    setTraceRun({
      id: `run-${Date.now()}`,
      goal,
      status: 'running',
      currentStep: 1,
      totalSteps: 8,
      isReplay: false,
      plan: [
        { id: 'step-1', title: 'Extract syllabus units', status: 'Running' },
        { id: 'step-2', title: 'Count topic frequencies', status: 'Pending' },
        { id: 'step-3', title: 'Find high-weightage questions', status: 'Pending' },
      ],
      events: [],
      approvalRequest: null,
      askUser: null,
      auditLog: [
        {
          id: `log-${Date.now()}`,
          time: new Date().toTimeString().slice(0, 5),
          text: 'Plan created',
        },
      ],
    })
  }

  const toggleTaskDone = async (dayId, taskId) => {
    if (mode === 'live' && activeSessionId) {
      let targetDone = true
      for (const d of studyPlan.days || []) {
        const found = (d.tasks || []).find((t) => t.id === taskId)
        if (found) {
          targetDone = !found.done
          break
        }
      }
      await api.togglePlanTask(taskId, { done: targetDone })
      const freshPlan = await api.getStudyPlan(activeSessionId)
      setStudyPlan(freshPlan)
      return
    }

    setStudyPlan((prev) => {
      let delta = 0
      const nextDays = prev.days.map((day) => {
        if (day.id !== dayId) return day
        return {
          ...day,
          tasks: day.tasks.map((task) => {
            if (task.id !== taskId) return task
            const nextDone = !task.done
            delta = nextDone ? 1 : -1
            return { ...task, done: nextDone }
          }),
        }
      })
      return {
        ...prev,
        completedTasksCount: Math.max(0, prev.completedTasksCount + delta),
        days: nextDays,
      }
    })
  }

  const addToReviewQueue = (conceptTitle) => {
    setReviewQueue((prev) =>
      prev.includes(conceptTitle) ? prev : [conceptTitle, ...prev]
    )
    setStudyPlan((prev) => {
      if ((prev.reviewToday || []).some((r) => r.concept === conceptTitle)) return prev
      return {
        ...prev,
        reviewToday: [{ concept: conceptTitle, minutes: 10 }, ...(prev.reviewToday || [])],
      }
    })
  }

  const value = {
    isDemoSession,
    mode,
    setMode,
    activeSessionId,
    setActiveSessionId,
    activeRunId,
    setActiveRunId,
    ensureLiveSession,
    startFreshSession,
    session,
    setSession,
    traceRun,
    setTraceRun,
    sourcesCatalog,
    setSourcesCatalog,
    report,
    setReport,
    learnConcepts,
    setLearnConcepts,
    studyPlan,
    setStudyPlan,
    vivaData,
    setVivaData,
    progress,
    setProgress,
    readiness,
    reviewQueue,
    addToReviewQueue,
    flaggedClaims,
    setFlaggedClaims,
    flagClaimAsWrong,
    drawer,
    openClaimSources,
    openAllSources,
    closeDrawer,
    toggleTaskDone,
    loadSampleReplay,
    runLiveOnSample,
    startNewRun,
    sampleModalOpen,
    setSampleModalOpen,
    bootingSession,
  }

  return <AceContext.Provider value={value}>{children}</AceContext.Provider>
}

export function useAce() {
  const ctx = useContext(AceContext)
  if (!ctx) throw new Error('useAce must be used within AceProvider')
  return ctx
}
