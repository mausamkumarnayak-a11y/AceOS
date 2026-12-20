import { useEffect, useRef, useState } from 'react'
import { Check, Layers, RotateCw, Search } from 'lucide-react'
import { useAce } from '../context/AceContext'
import { CitationChip } from '../components/CitationChip'
import { ErrorTypePill } from '../components/ErrorTypePill'
import { api } from '../lib/api'

const TRACKED_ERROR_TYPES = [
  'Misconception',
  'Memory lapse',
  'Careless slip',
  'Incomplete reasoning',
  'Overconfidence',
]

const LEARNING_TABS = [
  { id: 'concept', label: 'Concept tutor', output: null },
  { id: 'flashcards', label: 'Flashcards', output: 'flashcards' },
  { id: 'quiz', label: 'Quiz', output: 'quiz' },
  { id: 'notes', label: 'Short notes', output: 'short_notes' },
]

const EXPLAIN_MODES = [
  { id: 'simple', label: 'Simple' },
  { id: 'detailed', label: 'Detailed' },
  { id: 'exam', label: 'Exam' },
  { id: 'real_world', label: 'Real-world' },
]

// Lives outside the component so explanations survive navigating to another page and back.
const explainCacheRef = { current: {} }

export function LearnPage() {
  const {
    mode,
    activeSessionId,
    session,
    learnConcepts,
    setSourcesCatalog,
    addToReviewQueue,
    reviewQueue,
  } = useAce()

  const [activeTab, setActiveTab] = useState('concept')
  const [conceptIndex, setConceptIndex] = useState(0)
  const [realWorldMode, setRealWorldMode] = useState(true)
  const [explainMode, setExplainMode] = useState('simple')
  const [explainLevel, setExplainLevel] = useState('intermediate')
  const [customConcept, setCustomConcept] = useState('')
  const [liveConcept, setLiveConcept] = useState(null)
  const [loadingExplain, setLoadingExplain] = useState(false)
  const [learnError, setLearnError] = useState('')
  const activeExplainReqRef = useRef('')

  const concept =
    mode === 'live'
      ? liveConcept
      : learnConcepts[conceptIndex] || learnConcepts[0]

  const [confidence, setConfidence] = useState(concept?.initialConfidence ?? 90)
  const [selectedOption, setSelectedOption] = useState(null)
  const [errorCheck, setErrorCheck] = useState(
    concept?.initialErrorCheck || {
      studentAnswer: 'Select an option under Check yourself to run cognitive error detection.',
      errorType: null,
      why: 'AceOS evaluates your answer alongside your pre-answer confidence rating.',
      fix: 'Rate how sure you are before choosing an option.',
      pattern: 'Ready for check.',
    }
  )
  const [confidenceNote, setConfidenceNote] = useState(
    `Rate how sure you are before answering.`
  )

  // Flashcards, Quiz, Notes state
  const [flashcards, setFlashcards] = useState([])
  const [flippedCardIds, setFlippedCardIds] = useState({})
  const [quizItems, setQuizItems] = useState([])
  const [quizDifficulty, setQuizDifficulty] = useState('medium')
  const [quizAnswers, setQuizAnswers] = useState({})
  const [quizResults, setQuizResults] = useState({})
  const [notes, setNotes] = useState([])
  const [creatingNote, setCreatingNote] = useState(false)
  const [newNoteForm, setNewNoteForm] = useState({ topic: '', title: '', summary: '' })
  const [editingNoteId, setEditingNoteId] = useState(null)
  const [editNoteForm, setEditNoteForm] = useState({ title: '', summary: '' })
  const [toolLoading, setToolLoading] = useState(false)

  const loadLiveExplanation = async (targetConcept, nextMode = explainMode, nextLevel = explainLevel) => {
    if (mode !== 'live' || !activeSessionId) return
    const key = `${activeSessionId}::${String(targetConcept).trim().toLowerCase()}::${nextMode}::${nextLevel}`
    const cached = explainCacheRef.current[key]
    if (cached) {
      setLiveConcept(cached)
      setSelectedOption(null)
      setLearnError('')
      return
    }
    if (activeExplainReqRef.current === key) return
    activeExplainReqRef.current = key
    setLoadingExplain(true)
    setLearnError('')
    try {
      const res = await api.explainConcept({
        session_id: activeSessionId,
        concept: targetConcept,
        mode: nextMode,
        level: nextLevel,
      })
      explainCacheRef.current[key] = res
      setLiveConcept(res)
      if (res.sourcesCatalog) {
        setSourcesCatalog((prev) => ({ ...prev, ...res.sourcesCatalog }))
      }
      setSelectedOption(null)
    } catch (err) {
      setLearnError(err?.message || 'Could not load concept explanation.')
    } finally {
      if (activeExplainReqRef.current === key) {
        activeExplainReqRef.current = ''
      }
      setLoadingExplain(false)
    }
  }

  const [flashcardsLoaded, setFlashcardsLoaded] = useState(false)
  const [notesLoaded, setNotesLoaded] = useState(false)

  useEffect(() => {
    if (mode !== 'live' || !activeSessionId) return
    setFlashcardsLoaded(false)
    setNotesLoaded(false)
    const rawFirstLine = session.topicPrompt?.split(/[,\n.]/)[0]?.trim() || ''
    const cleanedTopic = rawFirstLine.replace(
      /^(?:i\s+(?:want|need|would like)\s+to\s+(?:learn|study|understand|master|revise|prepare(?:\s+for)?)|(?:teach|help)\s+me(?:\s+(?:learn|understand|with))?|(?:explain|summarize|research|cover|learn|study|prepare(?:\s+for)?)\s+(?:about\s+)?)\s*/i,
      ''
    ).trim()
    const defaultTopic = cleanedTopic || session.subject || 'Core concept'
    loadLiveExplanation(defaultTopic, explainMode, explainLevel)
  }, [mode, activeSessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (mode !== 'live' || !activeSessionId) return
    if (activeTab === 'flashcards' && !flashcardsLoaded) {
      setFlashcardsLoaded(true)
      api.listFlashcards(activeSessionId).then(setFlashcards).catch(() => {})
    } else if (activeTab === 'notes' && !notesLoaded) {
      setNotesLoaded(true)
      api.listNotes(activeSessionId).then(setNotes).catch(() => {})
    }
  }, [mode, activeSessionId, activeTab, flashcardsLoaded, notesLoaded])

  const switchConcept = (nextIdx) => {
    const next = learnConcepts[nextIdx]
    setLiveConcept(null)
    setConceptIndex(nextIdx)
    setSelectedOption(null)
    setConfidence(next.initialConfidence ?? 80)
    setErrorCheck(next.initialErrorCheck)
    setConfidenceNote(
      `You rated yourself ${next.initialConfidence ?? 80}% sure, but the answer was wrong. This counts toward your overconfidence trend.`
    )
  }

  const handleSelectOption = async (idx) => {
    setSelectedOption(idx)
    const chosenText = concept.checkYourself.options[idx]
    const correctText =
      concept.checkYourself.options[concept.checkYourself.correctIndex]

    if (mode === 'live' && activeSessionId) {
      try {
        const res = await api.checkConcept({
          session_id: activeSessionId,
          concept: concept.title,
          question: concept.checkYourself.question,
          selected_answer: chosenText,
          correct_answer: correctText,
          confidence_pct: confidence,
          explanation_hint: concept.checkYourself.explanation,
        })
        setErrorCheck({
          studentAnswer: res.studentAnswer,
          errorType: res.errorType,
          why: res.why,
          fix: res.fix,
          pattern: res.pattern,
        })
        setConfidenceNote(res.confidenceNote)
      } catch (err) {
        setLearnError(err?.message || 'Could not evaluate answer.')
      }
      return
    }

    const isCorrect = idx === concept.checkYourself.correctIndex
    if (isCorrect) {
      setErrorCheck({
        studentAnswer: `"${chosenText}"`,
        errorType: null,
        why: concept.checkYourself.explanation,
        fix: 'Great — lock this in by explaining the balance factor invariant aloud.',
        pattern: 'Verified correct on this check.',
      })
      setConfidenceNote(
        `You rated yourself ${confidence}% sure and answered correctly. Confidence is well calibrated.`
      )
    } else {
      const detectedType = confidence >= 75 ? 'Overconfidence' : 'Misconception'
      setErrorCheck({
        studentAnswer: `"${chosenText}"`,
        errorType: detectedType,
        why: concept.checkYourself.explanation,
        fix: `Correct choice: "${correctText}".`,
        pattern: 'Repeated check error on this concept.',
      })
      setConfidenceNote(
        confidence >= 75
          ? `You rated yourself ${confidence}% sure, but the answer was wrong. This counts toward your overconfidence trend.`
          : `You rated yourself ${confidence}% sure and missed this check. Review the rule above before retrying.`
      )
    }
  }

  const handleGenerateFlashcards = async () => {
    if (mode !== 'live' || !activeSessionId) return
    setToolLoading(true)
    setLearnError('')
    try {
      const created = await api.generateFlashcards(activeSessionId, {
        topic: customConcept.trim() || concept?.title || session.subject || 'Core concept',
        count: 6,
      })
      setFlashcards((prev) => [...created, ...prev])
    } catch (err) {
      setLearnError(err?.message || 'Could not generate flashcards.')
    } finally {
      setToolLoading(false)
    }
  }

  const handleCardStatus = async (cardId, status) => {
    try {
      const updated = await api.updateFlashcard(cardId, status)
      setFlashcards((prev) => prev.map((c) => (c.id === cardId ? updated : c)))
    } catch (err) {
      setLearnError(err?.message || 'Could not update flashcard status.')
    }
  }

  const handleGenerateQuiz = async () => {
    if (mode !== 'live' || !activeSessionId) return
    setToolLoading(true)
    setLearnError('')
    try {
      const items = await api.generateQuizzes(activeSessionId, {
        topic: customConcept.trim() || concept?.title || session.subject || 'Core concept',
        count: 4,
        difficulty: quizDifficulty,
      })
      setQuizItems(items)
      setQuizAnswers({})
      setQuizResults({})
    } catch (err) {
      setLearnError(err?.message || 'Could not generate quiz.')
    } finally {
      setToolLoading(false)
    }
  }

  const handleSubmitQuizItem = async (item) => {
    const ans = (quizAnswers[item.id] || '').trim()
    if (!ans || !activeSessionId) return
    try {
      const res = await api.checkConcept({
        session_id: activeSessionId,
        concept: item.topic,
        question: item.question,
        selected_answer: ans,
        correct_answer: item.correct_answer,
        confidence_pct: confidence,
        explanation_hint: item.explanation,
      })
      setQuizResults((prev) => ({ ...prev, [item.id]: res }))
    } catch (err) {
      setLearnError(err?.message || 'Could not grade quiz response.')
    }
  }

  const handleGenerateNotes = async () => {
    if (mode !== 'live' || !activeSessionId) return
    setToolLoading(true)
    setLearnError('')
    try {
      const created = await api.generateNotes(activeSessionId, {
        topic: customConcept.trim() || undefined,
      })
      setNotes((prev) => [...created, ...prev])
    } catch (err) {
      setLearnError(err?.message || 'Could not generate short notes.')
    } finally {
      setToolLoading(false)
    }
  }

  const handleSaveCustomNote = async (e) => {
    e.preventDefault()
    if (mode !== 'live' || !activeSessionId) return
    if (!newNoteForm.title.trim() || !newNoteForm.summary.trim()) return
    setToolLoading(true)
    setLearnError('')
    try {
      const saved = await api.createNote(activeSessionId, {
        topic: newNoteForm.topic.trim() || concept?.title || session.subject || 'General',
        title: newNoteForm.title.trim(),
        summary: newNoteForm.summary.trim(),
      })
      setNotes((prev) => [saved, ...prev])
      setNewNoteForm({ topic: '', title: '', summary: '' })
      setCreatingNote(false)
    } catch (err) {
      setLearnError(err?.message || 'Could not save revision note.')
    } finally {
      setToolLoading(false)
    }
  }

  const handleUpdateNote = async (noteId) => {
    if (!editNoteForm.title.trim() || !editNoteForm.summary.trim()) return
    setToolLoading(true)
    setLearnError('')
    try {
      const updated = await api.updateNote(noteId, {
        title: editNoteForm.title.trim(),
        summary: editNoteForm.summary.trim(),
      })
      setNotes((prev) => prev.map((n) => (n.id === noteId ? updated : n)))
      setEditingNoteId(null)
    } catch (err) {
      setLearnError(err?.message || 'Could not update note.')
    } finally {
      setToolLoading(false)
    }
  }

  const handleDeleteNote = async (noteId) => {
    setToolLoading(true)
    setLearnError('')
    try {
      await api.deleteNote(noteId)
      setNotes((prev) => prev.filter((n) => n.id !== noteId))
    } catch (err) {
      setLearnError(err?.message || 'Could not delete note.')
    } finally {
      setToolLoading(false)
    }
  }

  const isInReview = concept ? reviewQueue.includes(concept.title) : false

  if (mode === 'live' && !activeSessionId) {
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            CONCEPT TUTOR
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Start a study session to learn
          </h1>
        </header>
        <section className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
          Upload study materials or enter a topic in Add sources first so AceOS can ground explanations, flashcards, quizzes, and short notes in your sources.
        </section>
      </div>
    )
  }

  if (mode === 'live' && !concept) {
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            {session.subject || 'CONCEPT TUTOR'}
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            {loadingExplain ? 'Loading concept explanation...' : 'Concept tutor'}
          </h1>
        </header>
        {learnError && (
          <div
            role="alert"
            className="rounded-2xl border border-danger/30 bg-danger-tint p-4 flex items-center justify-between gap-3 text-sm text-danger"
          >
            <span>{learnError}</span>
            <button
              type="button"
              onClick={() =>
                loadLiveExplanation(
                  customConcept.trim() ||
                    session.topicPrompt?.split(/[,\n.]/)[0]?.trim() ||
                    session.subject ||
                    'Core concept'
                )
              }
              className="min-h-[36px] rounded-xl bg-surface px-3 py-1 text-xs font-medium text-text border border-border cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            {concept.subject} / {concept.unit}
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            {concept.title}
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {mode === 'live' && (
            <span
              className={`inline-flex min-h-[28px] items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                concept.sourceMode === 'ai_guide'
                  ? 'bg-neutral-tint text-neutral-text'
                  : concept.ai_generated
                    ? 'bg-accent-tint text-accent-deep'
                    : 'bg-neutral-tint text-neutral-text'
              }`}
            >
              {concept.sourceMode === 'ai_guide'
                ? 'AI study guide · not from your files'
                : concept.ai_generated
                  ? 'AI-synthesized'
                  : 'Source-excerpt fallback'}
            </span>
          )}
          <CitationChip
            label={`Exam link: ${concept.examLink}`}
            claimId={`learn-${concept.id}`}
            claimTitle={`${concept.title} (${concept.examLink})`}
            sourceIds={
              concept.citations?.map((c) => c.chunk_id).filter(Boolean) || [
                'src-p2022',
                'src-syl',
              ]
            }
          />
          <button
            type="button"
            aria-pressed={realWorldMode}
            onClick={() => setRealWorldMode((prev) => !prev)}
            className={`inline-flex min-h-[32px] items-center rounded-full px-3 py-1 text-xs font-medium transition cursor-pointer ${
              realWorldMode
                ? 'bg-success-tint text-success-text'
                : 'bg-neutral-tint text-neutral-text'
            }`}
          >
            Real-world mode {realWorldMode ? 'on' : 'off'}
          </button>
        </div>
      </header>

      {/* Mode tabs + concept search */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {LEARNING_TABS.filter(
            (tab) =>
              !tab.output ||
              mode !== 'live' ||
              !(session.selectedOutputs || []).length ||
              session.selectedOutputs.includes(tab.output)
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`min-h-[40px] rounded-full px-4 py-1.5 text-xs font-medium transition cursor-pointer ${
                activeTab === tab.id
                  ? 'bg-accent text-on-accent'
                  : 'bg-surface border border-border text-text hover:bg-surface-2'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {mode === 'live' ? (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (customConcept.trim()) loadLiveExplanation(customConcept.trim())
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={customConcept}
              onChange={(e) => setCustomConcept(e.target.value)}
              placeholder="Explain a topic..."
              aria-label="Explain a concept"
              className="min-h-[40px] rounded-xl border border-border-input bg-surface px-3 py-1.5 text-xs text-text"
            />
            <button
              type="submit"
              disabled={loadingExplain}
              aria-label="Search concept"
              className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl bg-accent px-3.5 py-1.5 text-xs font-medium text-on-accent hover:bg-accent-hover cursor-pointer"
            >
              <Search className="h-3.5 w-3.5" />
              {loadingExplain ? 'Loading...' : 'Explain'}
            </button>
          </form>
        ) : (
          learnConcepts.length > 1 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-text-muted">Concept:</span>
              {learnConcepts.map((c, idx) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => switchConcept(idx)}
                  className={`min-h-[36px] rounded-full px-3.5 py-1 text-xs font-medium transition cursor-pointer ${
                    idx === conceptIndex
                      ? 'bg-accent text-on-accent'
                      : 'bg-surface border border-border text-text hover:bg-surface-2'
                  }`}
                >
                  {c.title}
                </button>
              ))}
            </div>
          )
        )}
      </div>

      {learnError && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger-tint px-4 py-3 text-xs font-medium text-danger"
        >
          {learnError}
        </p>
      )}

      {/* TAB 1: CONCEPT TUTOR */}
      {activeTab === 'concept' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left column */}
          <div className="lg:col-span-7 min-w-0 space-y-5">
            {/* Explanation mode & level controls */}
            {mode === 'live' && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface px-4 py-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  {EXPLAIN_MODES.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => {
                        setExplainMode(m.id)
                        loadLiveExplanation(concept.title, m.id, explainLevel)
                      }}
                      className={`min-h-[32px] rounded-full px-3 py-1 text-xs font-medium transition cursor-pointer ${
                        explainMode === m.id
                          ? 'bg-accent-tint text-accent-deep'
                          : 'text-text-muted hover:bg-surface-2'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                <select
                  aria-label="Explanation level"
                  value={explainLevel}
                  onChange={(e) => {
                    setExplainLevel(e.target.value)
                    loadLiveExplanation(concept.title, explainMode, e.target.value)
                  }}
                  className="min-h-[34px] rounded-xl border border-border-input bg-surface-2 px-2.5 py-1 text-xs text-text"
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </div>
            )}

            {/* In one line */}
            <section className="rounded-2xl border border-border bg-surface p-6 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-lg font-semibold text-text">
                  In one line
                </h2>
                {liveConcept && (
                  <span className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-[11px] font-medium text-neutral-text">
                    {liveConcept.sourceMode === 'ai_guide' ? 'AI study guide' : liveConcept.ai_generated ? 'AI synthesis + sources' : 'Source excerpt'}
                  </span>
                )}
              </div>
              <p className="text-sm sm:text-[15px] text-text leading-relaxed">
                {loadingExplain ? 'Loading explanation...' : concept.oneLine}
              </p>
              {concept.detailedExplanation && explainMode !== 'simple' && (
                <p className="pt-2 text-sm text-text-muted leading-relaxed whitespace-pre-line">
                  {concept.detailedExplanation}
                </p>
              )}
            </section>

            {/* Real-world example */}
            {realWorldMode && concept.realWorldExample && (
              <section className="rounded-2xl border border-accent bg-surface p-6 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-display text-lg font-semibold text-text">
                    Real-world example
                  </h2>
                  {concept.realWorldExample.isIllustrative && (
                    <span className="inline-flex items-center rounded-full bg-neutral-tint px-3 py-1 text-xs font-medium text-neutral-text">
                      Illustrative, not from your files
                    </span>
                  )}
                </div>
                <p className="text-sm text-text leading-relaxed">
                  {concept.realWorldExample.text}
                </p>
              </section>
            )}

            {/* Where this idea is used */}
            <section className="rounded-2xl border border-border bg-surface p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-lg font-semibold text-text">
                  Where this idea is used
                </h2>
                <span className="text-xs text-text-muted">
                  Tap a source chip to see the page
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {(concept.applications || []).map((app) => (
                  <div
                    key={app.id}
                    className="min-w-0 flex flex-col justify-between rounded-xl bg-surface-2 p-4 border border-border/60 space-y-3"
                  >
                    <div className="min-w-0">
                      <h3 className="text-sm font-semibold text-text break-words">
                        {app.title}
                      </h3>
                      <p className="mt-1 text-xs text-text-muted leading-relaxed break-words">
                        {app.description}
                      </p>
                    </div>
                    <div className="min-w-0">
                      {app.sourceIds?.length > 0 ? (
                        <CitationChip
                          label={app.sourceLabel}
                          claimId={app.id}
                          claimTitle={`${app.title}: ${app.description}`}
                          sourceIds={app.sourceIds}
                          tone="success"
                        />
                      ) : (
                        <span className="inline-flex max-w-full items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs font-medium text-neutral-text">
                          <span className="truncate">{app.sourceLabel}</span>
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Check yourself */}
            {concept.checkYourself && (
              <section className="rounded-2xl border border-border bg-surface p-6 space-y-4">
                <h2 className="font-display text-lg font-semibold text-text">
                  Check yourself
                </h2>
                <p className="text-sm text-text">{concept.checkYourself.question}</p>
                <div className="flex flex-wrap gap-2.5">
                  {concept.checkYourself.options.map((opt, idx) => {
                    const isSelected = selectedOption === idx
                    const isCorrect = idx === concept.checkYourself.correctIndex
                    let style =
                      'bg-neutral-tint text-text hover:bg-border border border-transparent'
                    if (selectedOption !== null) {
                      if (isCorrect) {
                        style = 'bg-success-tint text-success-text border border-success'
                      } else if (isSelected) {
                        style = 'bg-accent-tint text-accent-deep border border-accent'
                      }
                    }
                    return (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => handleSelectOption(idx)}
                        className={`min-h-[44px] rounded-xl px-4 py-2 text-sm font-medium text-left transition cursor-pointer ${style}`}
                      >
                        {opt}
                      </button>
                    )
                  })}
                </div>
              </section>
            )}
          </div>

          {/* Right column */}
          <div className="lg:col-span-5 space-y-5">
            {/* Cognitive error check */}
            <section className="rounded-2xl border border-accent bg-surface p-6 space-y-3">
              <h2 className="font-display text-lg font-semibold text-text">
                Cognitive error check
              </h2>
              <div className="space-y-1">
                <p className="text-xs text-text-muted">Your answer</p>
                <p className="text-sm font-medium text-text">
                  {errorCheck.studentAnswer}
                </p>
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="text-sm font-semibold text-text">
                  {errorCheck.errorType ? 'Detected' : 'Result'}
                </span>
                {errorCheck.errorType ? (
                  <ErrorTypePill type={errorCheck.errorType} />
                ) : (
                  <span className="inline-flex items-center rounded-full bg-success-tint px-2.5 py-0.5 text-xs font-medium text-success-text">
                    Correct
                  </span>
                )}
              </div>

              <div className="space-y-1.5 text-sm text-text leading-relaxed">
                <p>
                  <span className="font-semibold">Why:</span> {errorCheck.why}
                </p>
                <p>
                  <span className="font-semibold">Fix:</span> {errorCheck.fix}
                </p>
                <p>
                  <span className="font-semibold">Pattern:</span>{' '}
                  {errorCheck.pattern}
                </p>
              </div>
            </section>

            {/* Error types we track */}
            <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
              <h2 className="font-display text-base font-semibold text-text">
                Error types we track
              </h2>
              <div className="flex flex-wrap gap-2">
                {TRACKED_ERROR_TYPES.map((type) => (
                  <ErrorTypePill key={type} type={type} />
                ))}
              </div>
            </section>

            {/* Confidence check */}
            <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-base font-semibold text-text">
                  Confidence check
                </h2>
                <span className="text-xs font-semibold text-accent-deep">
                  {confidence}% sure
                </span>
              </div>
              <div>
                <label htmlFor="learn-confidence" className="sr-only">
                  Rate how sure you are before answering
                </label>
                <input
                  id="learn-confidence"
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={confidence}
                  onChange={(e) => setConfidence(Number(e.target.value))}
                  className="ace-slider w-full"
                />
              </div>
              <p className="text-sm text-text-muted leading-relaxed">
                {confidenceNote}
              </p>
            </section>

            {/* Action buttons */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() =>
                  mode === 'live'
                    ? loadLiveExplanation(concept.title, explainMode, explainLevel)
                    : switchConcept((conceptIndex + 1) % learnConcepts.length)
                }
                className="min-h-[44px] rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
              >
                Try a similar question
              </button>
              <button
                type="button"
                onClick={() => addToReviewQueue(concept.title)}
                className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl border border-border-input bg-surface px-4 py-2.5 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
              >
                {isInReview && <Check className="h-4 w-4 text-success" />}
                {isInReview ? 'In review queue' : 'Add to review'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: FLASHCARDS */}
      {activeTab === 'flashcards' && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-text-muted">
              Flip cards grounded in your uploaded materials and track retention.
            </p>
            <button
              type="button"
              disabled={mode !== 'live' || toolLoading}
              onClick={handleGenerateFlashcards}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 cursor-pointer"
            >
              <Layers className="h-4 w-4" />
              {toolLoading ? 'Generating...' : 'Generate flashcards'}
            </button>
          </div>

          {mode !== 'live' ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              Start a live session or click "Run live on sample data" to generate and persist flashcards from your documents.
            </div>
          ) : flashcards.length === 0 ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              No flashcards yet. Click "Generate flashcards" to build cards from your sources.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {flashcards.map((card) => {
                const flipped = !!flippedCardIds[card.id]
                return (
                  <div
                    key={card.id}
                    className="rounded-2xl border border-border bg-surface p-5 flex flex-col justify-between space-y-4"
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold uppercase tracking-wider text-accent-deep">
                          {card.topic}
                        </span>
                        <span
                          className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            card.status === 'known'
                              ? 'bg-success-tint text-success-text'
                              : card.status === 'needs_revision'
                                ? 'bg-warning-tint text-warning-text'
                                : 'bg-neutral-tint text-neutral-text'
                          }`}
                        >
                          {card.status === 'needs_revision' ? 'Needs revision' : card.status}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          setFlippedCardIds((p) => ({ ...p, [card.id]: !p[card.id] }))
                        }
                        className="w-full text-left rounded-xl bg-surface-2 p-4 border border-border/60 cursor-pointer"
                      >
                        <p className="text-[11px] font-medium text-text-muted mb-1">
                          {flipped ? 'Answer (click to flip)' : 'Question (click to reveal)'}
                        </p>
                        <p className="text-sm text-text leading-relaxed">
                          {flipped ? card.back_answer : card.front_question}
                        </p>
                      </button>
                      {card.source_title && (
                        <p className="text-xs text-text-muted">
                          Source: {card.source_title}
                        </p>
                      )}
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <button
                        type="button"
                        onClick={() => handleCardStatus(card.id, 'known')}
                        className="min-h-[40px] rounded-xl bg-success-tint px-3 py-1.5 text-xs font-medium text-success-text cursor-pointer"
                      >
                        Mark known
                      </button>
                      <button
                        type="button"
                        onClick={() => handleCardStatus(card.id, 'needs_revision')}
                        className="min-h-[40px] rounded-xl bg-warning-tint px-3 py-1.5 text-xs font-medium text-warning-text cursor-pointer"
                      >
                        Needs revision
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      {/* TAB 3: QUIZ */}
      {activeTab === 'quiz' && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-text-muted">
              Topic-specific MCQ, true/false, and short-answer practice saved to your progress analytics.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              {mode === 'live' && (
                <select
                  aria-label="Quiz difficulty"
                  value={quizDifficulty}
                  onChange={(e) => setQuizDifficulty(e.target.value)}
                  className="min-h-[44px] rounded-xl border border-border-input bg-surface px-3 py-2 text-xs text-text"
                >
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              )}
              <button
                type="button"
                disabled={mode !== 'live' || toolLoading}
                onClick={handleGenerateQuiz}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 cursor-pointer"
              >
                <RotateCw className="h-4 w-4" />
                {toolLoading ? 'Generating...' : 'Generate quiz'}
              </button>
            </div>
          </div>

          {mode !== 'live' ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              Start a live session to generate and grade quizzes against your uploaded files.
            </div>
          ) : quizItems.length === 0 ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              Click "Generate quiz" to practice questions on {concept.title}.
            </div>
          ) : (
            <div className="space-y-4">
              {quizItems.map((item, idx) => {
                const res = quizResults[item.id]
                return (
                  <div
                    key={item.id}
                    className="rounded-2xl border border-border bg-surface p-5 space-y-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold uppercase tracking-wider text-accent-deep">
                        Q{idx + 1} · {item.topic}
                      </span>
                      {item.source_title && (
                        <span className="text-xs text-text-muted">
                          {item.source_title}
                        </span>
                      )}
                    </div>
                    <p className="text-sm font-medium text-text">{item.question}</p>

                    {(item.format === 'mcq' || item.format === 'true_false') && item.options?.length > 0 ? (
                      <div className="flex flex-wrap gap-2">
                        {item.options.map((opt) => (
                          <button
                            key={opt}
                            type="button"
                            onClick={() =>
                              setQuizAnswers((p) => ({ ...p, [item.id]: opt }))
                            }
                            className={`min-h-[40px] rounded-xl px-3.5 py-2 text-xs font-medium text-left transition cursor-pointer ${
                              quizAnswers[item.id] === opt
                                ? 'bg-accent-tint border border-accent text-accent-deep'
                                : 'bg-surface-2 border border-border text-text'
                            }`}
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                    ) : (
                      <input
                        type="text"
                        value={quizAnswers[item.id] || ''}
                        onChange={(e) =>
                          setQuizAnswers((p) => ({ ...p, [item.id]: e.target.value }))
                        }
                        placeholder="Write your short answer..."
                        className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3.5 py-2 text-sm text-text"
                      />
                    )}

                    <div className="flex items-center gap-3">
                      <button
                        type="button"
                        onClick={() => handleSubmitQuizItem(item)}
                        className="min-h-[40px] rounded-xl bg-accent px-4 py-1.5 text-xs font-medium text-on-accent hover:bg-accent-hover cursor-pointer"
                      >
                        Check answer
                      </button>
                      {res && (
                        <span
                          className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            res.is_correct
                              ? 'bg-success-tint text-success-text'
                              : 'bg-warning-tint text-warning-text'
                          }`}
                        >
                          {res.is_correct ? 'Correct' : res.errorType}
                        </span>
                      )}
                    </div>

                    {res && (
                      <p className="text-xs text-text-muted leading-relaxed">
                        {res.why} {res.fix}
                      </p>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      {/* TAB 4: SHORT NOTES */}
      {activeTab === 'notes' && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-text-muted">
              Concise revision notes with formulas, examples, and source citations.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              {mode === 'live' && (
                <button
                  type="button"
                  disabled={toolLoading}
                  onClick={() => setCreatingNote((prev) => !prev)}
                  className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 disabled:opacity-50 cursor-pointer"
                >
                  {creatingNote ? 'Cancel' : 'New note'}
                </button>
              )}
              <button
                type="button"
                disabled={mode !== 'live' || toolLoading}
                onClick={handleGenerateNotes}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 cursor-pointer"
              >
                {toolLoading ? 'Generating...' : 'Generate short notes'}
              </button>
            </div>
          </div>

          {mode === 'live' && creatingNote && (
            <form
              onSubmit={handleSaveCustomNote}
              className="rounded-2xl border border-accent bg-surface p-5 space-y-3"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <input
                  type="text"
                  value={newNoteForm.topic}
                  onChange={(e) => setNewNoteForm((p) => ({ ...p, topic: e.target.value }))}
                  placeholder="Topic (e.g. AVL Trees)"
                  aria-label="Note topic"
                  className="min-h-[40px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
                />
                <input
                  type="text"
                  value={newNoteForm.title}
                  onChange={(e) => setNewNoteForm((p) => ({ ...p, title: e.target.value }))}
                  placeholder="Note title"
                  aria-label="Note title"
                  className="min-h-[40px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
                />
              </div>
              <textarea
                rows={3}
                value={newNoteForm.summary}
                onChange={(e) => setNewNoteForm((p) => ({ ...p, summary: e.target.value }))}
                placeholder="Write concise key points, formulas, or reminders..."
                aria-label="Note summary"
                className="w-full rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
              />
              <button
                type="submit"
                disabled={toolLoading || !newNoteForm.title.trim() || !newNoteForm.summary.trim()}
                className="min-h-[40px] rounded-xl bg-accent px-4 py-2 text-xs font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 cursor-pointer"
              >
                Save note
              </button>
            </form>
          )}

          {mode !== 'live' ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              Start a live session to generate and save short revision notes from your documents.
            </div>
          ) : notes.length === 0 ? (
            <div className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
              No short notes generated yet. Click "Generate short notes" or "New note" above.
            </div>
          ) : (
            <div className="space-y-4">
              {notes.map((n) => {
                const isEditing = editingNoteId === n.id
                return (
                  <article
                    key={n.id}
                    className="rounded-2xl border border-border bg-surface p-5 space-y-3"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wider text-accent-deep">
                          {n.topic} {n.subtopic ? `· ${n.subtopic}` : ''}
                        </p>
                        {!isEditing && (
                          <h3 className="font-display text-lg font-semibold text-text mt-0.5">
                            {n.title}
                          </h3>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          type="button"
                          disabled={toolLoading}
                          onClick={() => {
                            if (isEditing) {
                              setEditingNoteId(null)
                            } else {
                              setEditingNoteId(n.id)
                              setEditNoteForm({ title: n.title, summary: n.summary })
                            }
                          }}
                          className="min-h-[32px] rounded-lg border border-border px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-2 cursor-pointer"
                        >
                          {isEditing ? 'Cancel' : 'Edit'}
                        </button>
                        <button
                          type="button"
                          disabled={toolLoading}
                          onClick={() => handleDeleteNote(n.id)}
                          className="min-h-[32px] rounded-lg border border-border px-2.5 py-1 text-xs font-medium text-danger hover:bg-surface-2 cursor-pointer"
                        >
                          Delete
                        </button>
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="space-y-2.5">
                        <input
                          type="text"
                          value={editNoteForm.title}
                          onChange={(e) => setEditNoteForm((p) => ({ ...p, title: e.target.value }))}
                          aria-label="Edit note title"
                          className="w-full min-h-[40px] rounded-xl border border-border-input bg-surface-2 px-3 py-1.5 text-sm text-text"
                        />
                        <textarea
                          rows={3}
                          value={editNoteForm.summary}
                          onChange={(e) =>
                            setEditNoteForm((p) => ({ ...p, summary: e.target.value }))
                          }
                          aria-label="Edit note summary"
                          className="w-full rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
                        />
                        <button
                          type="button"
                          disabled={toolLoading}
                          onClick={() => handleUpdateNote(n.id)}
                          className="min-h-[36px] rounded-xl bg-accent px-4 py-1.5 text-xs font-medium text-on-accent hover:bg-accent-hover cursor-pointer"
                        >
                          Save changes
                        </button>
                      </div>
                    ) : (
                      <p className="text-sm text-text leading-relaxed">{n.summary}</p>
                    )}

                    {n.formulas?.length > 0 && (
                      <div className="rounded-xl bg-surface-2 p-3 text-xs font-mono text-text space-y-1">
                        {n.formulas.map((f, i) => (
                          <div key={i}>{f}</div>
                        ))}
                      </div>
                    )}
                    {n.citations?.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {n.citations.map((cit, i) => (
                          <span
                            key={i}
                            className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs text-neutral-text"
                          >
                            {cit.source_title} (p.{cit.page_number || 1})
                          </span>
                        ))}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
