import { useEffect, useRef, useState } from 'react'
import { Mic, MicOff, RotateCcw, Volume2 } from 'lucide-react'
import { useAce } from '../context/AceContext'
import { ErrorTypePill } from '../components/ErrorTypePill'
import { api } from '../lib/api'

const WAVE_HEIGHTS = [16, 28, 22, 36, 18, 32, 24, 38, 20, 30, 16]

function scoreVivaAnswerSample(text, question, confidence) {
  const lower = text.toLowerCase()
  const keywords = question.expectedKeywords || []
  const hits = keywords.filter((kw) => lower.includes(kw.toLowerCase()))
  const ratio = keywords.length > 0 ? hits.length / keywords.length : 0.6
  const score = Math.min(10, Math.max(3, Math.round(4 + ratio * 6)))

  let errorType = null
  if (score < 7 && confidence >= 75) {
    errorType = 'Overconfidence'
  } else if (score < 9) {
    errorType = 'Incomplete reasoning'
  }

  return {
    score,
    confidence,
    good:
      hits.length > 0
        ? `You covered ${hits.join(', ')}.`
        : 'You attempted the core concept clearly.',
    missing:
      hits.length === keywords.length
        ? 'Nothing major missing.'
        : `Add detail on: ${keywords
            .filter((k) => !hits.includes(k))
            .slice(0, 2)
            .join(', ')}.`,
    modelAnswer: question.modelAnswer,
    errorType: errorType || 'Incomplete reasoning',
  }
}

export function VoiceVivaPage() {
  const { mode, activeSessionId, vivaData } = useAce()

  const [vivaSessionId, setVivaSessionId] = useState(null)
  const [questions, setQuestions] = useState(() =>
    mode === 'live' ? [] : (vivaData.questions || [])
  )
  const [currentIdx, setCurrentIdx] = useState(
    mode === 'live' ? 0 : (vivaData.initialIndex ?? 2)
  )
  const [attempts, setAttempts] = useState(
    mode === 'live' ? [] : (vivaData.initialAttempts ?? [])
  )
  const [summary, setSummary] = useState(null)
  const [difficulty, setDifficulty] = useState('medium')
  const [confidence, setConfidence] = useState(80)
  const [isListening, setIsListening] = useState(false)
  const [transcript, setTranscript] = useState(
    mode === 'live' ? '' : (vivaData.initialDraftTranscript || '')
  )
  const [typedAnswer, setTypedAnswer] = useState('')
  const [sessionEnded, setSessionEnded] = useState(false)
  const [speechWarning, setSpeechWarning] = useState('')
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const recognitionRef = useRef(null)
  const currentQ = questions[currentIdx] || questions[0]
  const totalQ = questions.length
  const progressPct = Math.round(((currentIdx + 1) / Math.max(1, totalQ)) * 100)

  const lastAttempt = attempts[attempts.length - 1]

  const startLiveViva = async (reset = false, nextDiff = difficulty) => {
    if (mode !== 'live' || !activeSessionId) return
    setLoading(true)
    setErrorMsg('')
    try {
      const res = await api.getVivaQuestion({
        session_id: activeSessionId,
        difficulty: nextDiff,
        count: 5,
        reset,
      })
      setVivaSessionId(res.viva_session_id)
      setQuestions(res.questions || [])
      setAttempts(res.attempts || [])
      setCurrentIdx(res.current_index || 0)
      setSummary(res.summary || null)
      setSessionEnded(res.status === 'completed')
      setTranscript('')
      setTypedAnswer('')
    } catch (err) {
      setErrorMsg(err?.message || 'Could not load voice viva session.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (mode === 'live' && activeSessionId) {
      startLiveViva(false, difficulty)
    }
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop()
        } catch {
          // ignore
        }
      }
      if (typeof window !== 'undefined' && window.speechSynthesis) {
        window.speechSynthesis.cancel()
      }
    }
  }, [mode, activeSessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  const speakQuestion = () => {
    if (typeof window === 'undefined' || !window.speechSynthesis) {
      setSpeechWarning('Speech synthesis is unavailable in this browser.')
      return
    }
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(currentQ.question)
    utter.lang = 'en-IN'
    utter.rate = 0.98
    window.speechSynthesis.speak(utter)
  }

  const toggleMic = () => {
    setSpeechWarning('')
    if (isListening) {
      setIsListening(false)
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop()
        } catch {
          // ignore
        }
      }
      return
    }

    const SpeechRec =
      typeof window !== 'undefined' &&
      (window.SpeechRecognition || window.webkitSpeechRecognition)

    if (!SpeechRec) {
      setSpeechWarning(
        'Web Speech recognition is not supported in this browser. Use the typing box below.'
      )
      return
    }

    try {
      const rec = new SpeechRec()
      rec.lang = 'en-IN'
      rec.interimResults = true
      rec.continuous = true

      rec.onresult = (event) => {
        let full = ''
        for (let i = 0; i < event.results.length; i++) {
          full += event.results[i][0].transcript + ' '
        }
        setTranscript(full.trim())
      }

      rec.onerror = () => {
        setIsListening(false)
        setSpeechWarning(
          'Microphone unavailable or permission denied. Type your answer below instead.'
        )
      }

      rec.onend = () => {
        setIsListening(false)
      }

      recognitionRef.current = rec
      rec.start()
      setIsListening(true)
    } catch {
      setIsListening(false)
      setSpeechWarning('Could not start voice capture. Use the typing box below.')
    }
  }

  const submitAnswer = async (e) => {
    e?.preventDefault()
    const rawText = typedAnswer.trim() || transcript.replace(/^"|"$/g, '').trim()
    if (!rawText) return

    if (isListening && recognitionRef.current) {
      try {
        recognitionRef.current.stop()
      } catch {
        // ignore
      }
      setIsListening(false)
    }

    if (mode === 'live' && vivaSessionId) {
      setLoading(true)
      setErrorMsg('')
      try {
        const res = await api.evaluateViva({
          viva_session_id: vivaSessionId,
          question_index: currentIdx,
          answer_text: rawText,
          confidence_pct: confidence,
        })
        setAttempts(res.attempts || [])
        setSummary(res.summary || null)
        setTypedAnswer('')
        setTranscript(`"${rawText}"`)
        if (res.status === 'completed') {
          setSessionEnded(true)
        }
      } catch (err) {
        setErrorMsg(err?.message || 'Could not evaluate answer.')
      } finally {
        setLoading(false)
      }
      return
    }

    const evaluated = scoreVivaAnswerSample(rawText, currentQ, confidence)
    setAttempts((prev) => {
      const filtered = prev.filter((a) => a.questionIndex !== currentIdx)
      return [...filtered, { questionIndex: currentIdx, ...evaluated }]
    })
    setTypedAnswer('')
    setTranscript(`"${rawText}"`)
  }

  const handleEndSession = async () => {
    if (mode === 'live' && vivaSessionId) {
      try {
        const res = await api.endVivaSession(vivaSessionId)
        setSummary(res.summary || null)
      } catch {
        // fall back to local summary view
      }
    }
    setSessionEnded(true)
  }

  const handleNextQuestion = () => {
    if (currentIdx + 1 >= totalQ) {
      handleEndSession()
      return
    }
    setCurrentIdx((prev) => prev + 1)
    setTranscript('')
    setTypedAnswer('')
    setConfidence(75)
  }

  const handleRestart = () => {
    if (mode === 'live' && activeSessionId) {
      startLiveViva(true, difficulty)
      return
    }
    setCurrentIdx(0)
    setAttempts([])
    setTranscript('')
    setTypedAnswer('')
    setConfidence(75)
    setSessionEnded(false)
  }

  if (mode === 'live' && !activeSessionId) {
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            VOICE VIVA
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Start a study session first
          </h1>
        </header>
        <section className="rounded-2xl border border-border bg-surface p-6 text-sm text-text-muted">
          Add study materials in Add sources to generate grounded viva questions.
        </section>
      </div>
    )
  }

  if (mode === 'live' && (!currentQ || questions.length === 0)) {
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            VOICE VIVA
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            {loading ? 'Preparing viva questions...' : 'Voice viva'}
          </h1>
        </header>
        {errorMsg && (
          <div
            role="alert"
            className="rounded-2xl border border-danger/30 bg-danger-tint p-4 flex items-center justify-between gap-3 text-sm text-danger"
          >
            <span>{errorMsg}</span>
            <button
              type="button"
              onClick={() => startLiveViva(false, difficulty)}
              className="min-h-[36px] rounded-xl bg-surface px-3 py-1 text-xs font-medium text-text border border-border cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}
      </div>
    )
  }

  if (sessionEnded) {
    const avgScore =
      summary?.averageScore ??
      (attempts.length > 0
        ? (
            attempts.reduce((sum, a) => sum + a.score, 0) / attempts.length
          ).toFixed(1)
        : '0.0')
    return (
      <div className="space-y-6">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
            VOICE VIVA COMPLETE
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Session summary
          </h1>
        </header>

        <section className="rounded-2xl border border-border bg-surface p-6 space-y-5 max-w-2xl">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs text-text-muted">Average viva score</p>
              <p className="font-display text-4xl font-bold text-accent mt-1">
                {avgScore}/10
              </p>
            </div>
            <button
              type="button"
              onClick={handleRestart}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
            >
              <RotateCcw className="h-4 w-4" />
              Practice again
            </button>
          </div>

          {summary && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="rounded-xl bg-surface-2 p-3 border border-border/60">
                <p className="font-semibold text-text">Strong topics</p>
                <p className="text-text-muted mt-1">
                  {summary.strongTopics?.length ? summary.strongTopics.join(', ') : 'None above 8/10 yet'}
                </p>
              </div>
              <div className="rounded-xl bg-surface-2 p-3 border border-border/60">
                <p className="font-semibold text-text">Recommended revision</p>
                <p className="text-text-muted mt-1">
                  {summary.recommendedRevision?.length
                    ? summary.recommendedRevision.join(', ')
                    : 'Keep practicing'}
                </p>
              </div>
            </div>
          )}

          <ul className="space-y-2.5">
            {questions.map((q, idx) => {
              const att = attempts.find((a) => a.questionIndex === idx)
              return (
                <li
                  key={q.id}
                  className="flex items-center justify-between gap-3 rounded-xl bg-surface-2 px-4 py-3 border border-border/60"
                >
                  <span className="text-sm text-text">
                    Question {idx + 1}: {q.topic}
                  </span>
                  <div className="flex items-center gap-2">
                    {att ? (
                      <>
                        {att.errorType && <ErrorTypePill type={att.errorType} />}
                        <span className="inline-flex items-center rounded-full bg-success-tint px-2.5 py-0.5 text-xs font-semibold text-success-text">
                          {att.score}/10
                        </span>
                      </>
                    ) : (
                      <span className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs text-neutral-text">
                        Skipped
                      </span>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="space-y-3">
        <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
          VOICE VIVA
        </p>

        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Question {currentIdx + 1} of {totalQ}
          </h1>

          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex min-h-[36px] items-center rounded-full bg-neutral-tint px-3.5 py-1 text-xs font-medium text-neutral-text">
              Topic: {currentQ.topic}
            </span>
            {mode === 'live' && (
              <select
                aria-label="Viva difficulty"
                value={difficulty}
                onChange={(e) => {
                  setDifficulty(e.target.value)
                  startLiveViva(true, e.target.value)
                }}
                className="min-h-[36px] rounded-xl border border-border-input bg-surface px-3 py-1 text-xs text-text"
              >
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            )}
            <button
              type="button"
              onClick={handleEndSession}
              className="min-h-[44px] rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
            >
              End session
            </button>
          </div>
        </div>

        {errorMsg && (
          <p role="alert" className="text-xs font-medium text-danger">
            {errorMsg}
          </p>
        )}

        <div
          className="h-2 w-full rounded-full bg-neutral-tint overflow-hidden"
          role="progressbar"
          aria-valuenow={progressPct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Voice viva progress"
        >
          <div
            className="h-full rounded-full bg-accent transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </header>

      {/* Main grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left column: question + mic answer card */}
        <div className="lg:col-span-7 space-y-5">
          {/* Question card */}
          <section className="rounded-2xl border border-accent bg-surface p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="inline-flex items-center rounded-full bg-accent px-3 py-1 text-xs font-medium text-on-accent">
                {currentQ.citation}
              </span>
              <button
                type="button"
                onClick={speakQuestion}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer"
              >
                <Volume2 className="h-4 w-4" />
                Replay question
              </button>
            </div>
            <p className="font-display text-xl sm:text-[22px] font-medium text-text leading-snug">
              {currentQ.question}
            </p>
          </section>

          {/* Answer card */}
          <section className="rounded-2xl border border-border bg-surface p-6 space-y-5">
            {/* Confidence slider */}
            <div className="flex flex-col sm:flex-row sm:items-center gap-3">
              <label
                htmlFor="viva-confidence"
                className="text-sm font-medium text-text shrink-0"
              >
                How sure are you? {confidence}%
              </label>
              <input
                id="viva-confidence"
                type="range"
                min={0}
                max={100}
                step={5}
                value={confidence}
                onChange={(e) => setConfidence(Number(e.target.value))}
                className="ace-slider flex-1"
              />
            </div>

            {/* Waveform + Mic button */}
            <div className="flex flex-col items-center gap-3 py-3">
              <div className="flex items-center gap-6">
                <div
                  className="flex items-center gap-1.5 h-12"
                  aria-hidden="true"
                >
                  {WAVE_HEIGHTS.map((h, i) => (
                    <span
                      key={i}
                      className={`w-1.5 rounded-full bg-accent transition-all ${
                        isListening ? 'ace-wave-bar' : 'opacity-80'
                      }`}
                      style={{
                        height: `${h}px`,
                        animationDelay: `${i * 90}ms`,
                      }}
                    />
                  ))}
                </div>

                <button
                  type="button"
                  onClick={toggleMic}
                  aria-label={isListening ? 'Stop recording' : 'Start recording'}
                  aria-pressed={isListening}
                  className={`inline-flex h-16 w-16 items-center justify-center rounded-full text-on-accent transition cursor-pointer ${
                    isListening
                      ? 'bg-danger hover:bg-danger-hover ring-4 ring-accent-tint'
                      : 'bg-accent hover:bg-accent-hover'
                  }`}
                >
                  {isListening ? (
                    <MicOff className="h-6 w-6" />
                  ) : (
                    <Mic className="h-6 w-6" />
                  )}
                </button>
              </div>

              <p className="text-xs text-text-muted">
                {isListening
                  ? 'Listening. Tap the mic to stop.'
                  : 'Tap the mic to speak, or type below.'}
              </p>

              {speechWarning && (
                <p className="text-xs font-medium text-warning-text text-center">
                  {speechWarning}
                </p>
              )}
            </div>

            {/* Live transcript box */}
            {transcript && (
              <div className="rounded-xl bg-surface-2 px-4 py-3 text-sm text-text leading-relaxed border border-border/60">
                {transcript}
              </div>
            )}

            {/* Typing fallback */}
            <form onSubmit={submitAnswer} className="flex flex-col sm:flex-row gap-2.5">
              <input
                type="text"
                value={typedAnswer}
                onChange={(e) => setTypedAnswer(e.target.value)}
                placeholder="Or type your answer here"
                aria-label="Or type your answer here"
                className="flex-1 min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-4 py-2 text-sm text-text placeholder:text-text-muted"
              />
              <button
                type="submit"
                disabled={loading}
                className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50 transition cursor-pointer shrink-0"
              >
                {loading ? 'Grading...' : 'Submit'}
              </button>
            </form>
          </section>
        </div>

        {/* Right column: Last answer + Session so far + Next question */}
        <div className="lg:col-span-5 space-y-4">
          {lastAttempt && (
            <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-base font-semibold text-text">
                  Last answer: question {lastAttempt.questionIndex + 1}
                </h2>
                <span className="font-display text-2xl font-bold text-accent">
                  {lastAttempt.score}/10
                </span>
              </div>

              <div className="space-y-1.5 text-sm text-text leading-relaxed">
                <p>
                  <span className="font-semibold">Good:</span> {lastAttempt.good}
                </p>
                <p>
                  <span className="font-semibold">Missing:</span>{' '}
                  {lastAttempt.missing}
                </p>
                <p>
                  <span className="font-semibold">Model answer:</span>{' '}
                  {lastAttempt.modelAnswer}
                </p>
              </div>

              {lastAttempt.errorType && (
                <div className="flex items-center justify-between gap-2 pt-1">
                  <span className="text-xs text-text-muted">Error type</span>
                  <ErrorTypePill type={lastAttempt.errorType} />
                </div>
              )}
            </section>
          )}

          {/* Session so far */}
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="font-display text-base font-semibold text-text">
              Session so far
            </h2>
            <ul className="space-y-2">
              {questions.map((q, idx) => {
                const attempt = attempts.find((a) => a.questionIndex === idx)
                const isCurrent = idx === currentIdx
                let badgeText = 'Pending'
                let badgeStyle = 'bg-neutral-tint text-neutral-text'
                if (attempt && !isCurrent) {
                  badgeText = `${attempt.score}/10`
                  badgeStyle =
                    attempt.score >= 8
                      ? 'bg-success-tint text-success-text'
                      : 'bg-warning-tint text-warning-text'
                } else if (isCurrent) {
                  badgeText = attempt ? `${attempt.score}/10` : 'Answering'
                  badgeStyle = 'bg-accent text-on-accent'
                }

                return (
                  <li
                    key={q.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-surface-2 px-3.5 py-2.5 text-sm"
                  >
                    <span className="text-text">Question {idx + 1}</span>
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${badgeStyle}`}
                    >
                      {badgeText}
                    </span>
                  </li>
                )
              })}
            </ul>
          </section>

          <button
            type="button"
            onClick={handleNextQuestion}
            className="w-full min-h-[44px] rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover transition cursor-pointer"
          >
            {currentIdx + 1 >= totalQ ? 'Finish session' : 'Next question'}
          </button>
        </div>
      </div>
    </div>
  )
}
