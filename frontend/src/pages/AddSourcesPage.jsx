import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText, Link2, Plus, Upload, X } from 'lucide-react'
import { useAce } from '../context/AceContext'
import { api } from '../lib/api'

const MAX_SOURCES = 10

export function AddSourcesPage() {
  const navigate = useNavigate()
  const {
    mode,
    isDemoSession,
    activeSessionId,
    ensureLiveSession,
    startFreshSession,
    session,
    setSession,
  } = useAce()
  const fileInputRef = useRef(null)

  const [linkInput, setLinkInput] = useState('')
  const [linkError, setLinkError] = useState('')
  const [uploadError, setUploadError] = useState('')
  const [uploadSuccess, setUploadSuccess] = useState('')
  const [validationError, setValidationError] = useState('')
  const [isDragging, setIsDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [addingLink, setAddingLink] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [savingNext, setSavingNext] = useState(false)
  const [pasteTitle, setPasteTitle] = useState('')
  const [pasteText, setPasteText] = useState('')
  const [pasteError, setPasteError] = useState('')
  const [pasteSuccess, setPasteSuccess] = useState('')

  const sources = session.sources || []

  // Returns true when at least the upload request succeeded.
  // opts.onError lets a caller show errors somewhere other than the drop zone.
  const addFiles = async (fileList, opts = {}) => {
    const onError = opts.onError || setUploadError
    setValidationError('')
    setUploadError('')
    setUploadSuccess('')
    const incoming = Array.from(fileList || [])
    if (incoming.length === 0) return false

    const currentCount = mode === 'sample' ? 0 : sources.length
    const remaining = MAX_SOURCES - currentCount
    if (remaining <= 0) {
      setValidationError(`Maximum of ${MAX_SOURCES} sources reached.`)
      return false
    }

    setUploading(true)
    try {
      const sid = await ensureLiveSession({ keepSources: false })
      const formData = new FormData()
      incoming.slice(0, remaining).forEach((file) => {
        formData.append('files', file)
      })
      const res = await api.uploadFiles(sid, formData)
      const added = (res.uploaded || []).map((d) => ({
        id: d.id,
        kind: d.kind,
        name: d.title,
        meta: `${d.meta_label || d.kind}${d.chunk_count ? ` · ${d.chunk_count} chunks` : ''}`,
        url: d.url,
        accessedAt: d.accessed_at,
        extractionNote: d.extraction_note,
      }))
      setSession((prev) => ({
        ...prev,
        id: sid,
        sources: [...(mode === 'sample' ? [] : prev.sources || []), ...added],
      }))
      if (added.length > 0 && !opts.silentSuccess) {
        setUploadSuccess(
          `Uploaded and extracted ${added.length} file${added.length === 1 ? '' : 's'}.`
        )
      }
      return true
    } catch (err) {
      onError(err?.message || 'Could not upload and extract file.')
      return false
    } finally {
      setUploading(false)
    }
  }

  // A pasted transcript is sent through the normal upload path as a .txt file.
  const handleAddTranscript = async () => {
    setPasteError('')
    setPasteSuccess('')
    const text = pasteText.trim()
    if (text.length < 30) {
      setPasteError('Paste the transcript text first (at least a few sentences).')
      return
    }
    const safeTitle =
      pasteTitle
        .replace(/[^A-Za-z0-9 _-]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, 80) || 'Pasted transcript'
    const file = new File([text], `${safeTitle}.txt`, { type: 'text/plain' })
    const ok = await addFiles([file], { onError: setPasteError, silentSuccess: true })
    if (ok) {
      setPasteText('')
      setPasteTitle('')
      setPasteSuccess('Transcript added as a source.')
    }
  }

  const handleAddLink = async (e) => {
    e.preventDefault()
    setLinkError('')
    setValidationError('')
    const raw = linkInput.trim()
    if (!raw) {
      setLinkError('Paste a URL before clicking Add.')
      return
    }

    const currentCount = mode === 'sample' ? 0 : sources.length
    if (currentCount >= MAX_SOURCES) {
      setLinkError(`Maximum of ${MAX_SOURCES} sources reached.`)
      return
    }

    const normalizedUrl =
      raw.startsWith('http://') || raw.startsWith('https://')
        ? raw
        : `https://${raw}`

    setAddingLink(true)
    try {
      const sid = await ensureLiveSession({ keepSources: false })
      const doc = await api.addUrl(sid, { url: normalizedUrl })
      setSession((prev) => ({
        ...prev,
        id: sid,
        sources: [
          ...(mode === 'sample' ? [] : prev.sources || []),
          {
            id: doc.id,
            kind: 'web',
            name: doc.title || normalizedUrl.replace(/^https?:\/\//, ''),
            meta: `${doc.meta_label || 'Website link'}${doc.chunk_count ? ` · ${doc.chunk_count} chunks` : ''}`,
            url: doc.url || normalizedUrl,
            accessedAt: doc.accessed_at,
          },
        ],
      }))
      setLinkInput('')
    } catch (err) {
      setLinkError(err?.message || 'Could not fetch this website URL.')
    } finally {
      setAddingLink(false)
    }
  }

  const removeSource = async (id) => {
    setUploadError('')
    setUploadSuccess('')
    if (mode === 'live' && activeSessionId) {
      setDeletingId(id)
      try {
        await api.deleteSource(activeSessionId, id)
      } catch (err) {
        if (err?.status !== 404) {
          setUploadError(err?.message || 'Could not remove source.')
          setDeletingId(null)
          return
        }
      } finally {
        setDeletingId(null)
      }
    }
    setSession((prev) => ({
      ...prev,
      sources: (prev.sources || []).filter((s) => s.id !== id),
    }))
  }

  const handleExamDateChange = (val) => {
    const today = new Date()
    const target = new Date(val)
    const diffDays = Number.isNaN(target.getTime())
      ? 12
      : Math.max(1, Math.ceil((target - today) / (1000 * 60 * 60 * 24)))
    setSession((prev) => ({
      ...prev,
      examDate: val,
      daysToExam: diffDays,
    }))
  }

  const handleNext = async () => {
    const hasText = (session.topicPrompt || '').trim().length > 0
    const hasSources = sources.length > 0
    if (!hasText && !hasSources) {
      setValidationError(
        'Add at least one study topic, uploaded file, or link before continuing.'
      )
      return
    }
    setValidationError('')

    if (mode === 'sample') {
      navigate('/outputs')
      return
    }

    setSavingNext(true)
    try {
      const sid = await ensureLiveSession({ keepSources: true })
      await api.updateSession(sid, {
        subject: session.subject || 'Untitled Subject',
        examDate: session.examDate,
        daysToExam: session.daysToExam,
        studyHoursPerDay: session.studyHoursPerDay,
        topicPrompt: session.topicPrompt,
      })
      navigate('/outputs')
    } catch (err) {
      setValidationError(err?.message || 'Failed to save session details.')
    } finally {
      setSavingNext(false)
    }
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold uppercase tracking-widest text-accent-deep">
              STEP 1 OF 2
            </p>
            {mode === 'sample' && (
              <span className="inline-flex items-center rounded-full bg-neutral-tint px-2.5 py-0.5 text-xs font-medium text-neutral-text">
                Sample preview
              </span>
            )}
          </div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-text">
            Add your material
          </h1>
          <p className="text-sm sm:text-base text-text-muted">
            Type a topic, upload files, or paste links. AceOS reads everything before it plans.
          </p>
        </div>

        <button
          type="button"
          onClick={startFreshSession}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-border-input bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-surface-2 transition cursor-pointer shrink-0"
        >
          <Plus className="h-4 w-4" />
          New session
        </button>
      </header>

      {isDemoSession && (
        <div
          role="status"
          className="flex flex-col gap-3 rounded-2xl border border-border bg-neutral-tint p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-sm text-text">
            <span className="font-semibold">You are viewing the demo (Data Structures sample files).</span>{' '}
            Your own subject and files are not part of it. Start your own session to study something else.
          </p>
          <button
            type="button"
            onClick={startFreshSession}
            className="inline-flex min-h-[44px] shrink-0 items-center justify-center rounded-xl bg-accent px-4 py-2 text-sm font-semibold text-white hover:opacity-90 transition cursor-pointer"
          >
            Start my own session
          </button>
        </div>
      )}

      {/* Compact session metadata fields */}
      <section
        aria-label="Exam details"
        className="grid grid-cols-1 sm:grid-cols-3 gap-4 rounded-2xl border border-border bg-surface p-4"
      >
        <div>
          <label htmlFor="subject-name" className="block text-xs font-medium text-text-muted mb-1">
            Subject name
          </label>
          <input
            id="subject-name"
            type="text"
            value={session.subject}
            onChange={(e) =>
              setSession((prev) => ({ ...prev, subject: e.target.value }))
            }
            placeholder="e.g. Data Structures"
            className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text placeholder:text-text-muted"
          />
        </div>
        <div>
          <label htmlFor="exam-date" className="block text-xs font-medium text-text-muted mb-1">
            Exam date
          </label>
          <input
            id="exam-date"
            type="date"
            value={session.examDate}
            onChange={(e) => handleExamDateChange(e.target.value)}
            className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
          />
        </div>
        <div>
          <label htmlFor="study-hours" className="block text-xs font-medium text-text-muted mb-1">
            Study hours per day
          </label>
          <input
            id="study-hours"
            type="number"
            min={1}
            max={16}
            value={session.studyHoursPerDay}
            onChange={(e) =>
              setSession((prev) => ({
                ...prev,
                studyHoursPerDay: Number(e.target.value) || 1,
              }))
            }
            className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3 py-2 text-sm text-text"
          />
        </div>
      </section>

      {/* Two-column material intake */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left column: topic textarea + drop zone */}
        <div className="space-y-5">
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <label
              htmlFor="topic-prompt"
              className="block text-sm font-semibold text-text"
            >
              Or type what you want to study
            </label>
            <textarea
              id="topic-prompt"
              rows={3}
              value={session.topicPrompt}
              onChange={(e) => {
                setValidationError('')
                setSession((prev) => ({ ...prev, topicPrompt: e.target.value }))
              }}
              placeholder="e.g. Explain AVL trees, or research how hash tables are used in real systems"
              className="w-full rounded-xl border border-border-input bg-surface-2 px-3.5 py-3 text-sm text-text placeholder:text-text-muted resize-y"
            />
          </section>

          <section
            onDragOver={(e) => {
              e.preventDefault()
              setIsDragging(true)
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault()
              setIsDragging(false)
              addFiles(e.dataTransfer.files)
            }}
            className={`rounded-2xl border-2 border-dashed p-8 text-center transition ${
              isDragging
                ? 'border-accent bg-accent-tint/30'
                : 'border-border-input bg-surface'
            }`}
          >
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-accent-tint/60 text-accent">
              <Upload className="h-6 w-6" />
            </div>
            <h2 className="mt-4 font-display text-lg font-semibold text-text">
              {uploading ? 'Extracting text from files...' : 'Drop files here or browse'}
            </h2>
            <p className="mt-1.5 text-sm text-text-muted">
              PDF, Word, PowerPoint, TXT, captions (.srt, .vtt), images, audio, video. Up to{' '}
              {MAX_SOURCES} files.
            </p>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              onChange={(e) => {
                addFiles(e.target.files)
                e.target.value = ''
              }}
              className="sr-only"
              aria-label="Upload study files"
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="mt-5 inline-flex min-h-[44px] items-center justify-center rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-60 transition cursor-pointer"
            >
              {uploading ? 'Uploading...' : 'Choose files'}
            </button>

            {uploadError && (
              <p role="alert" className="mt-3 text-xs font-medium text-danger">
                {uploadError}
              </p>
            )}
            {uploadSuccess && !uploadError && (
              <p className="mt-3 text-xs font-medium text-success-text">
                {uploadSuccess}
              </p>
            )}
          </section>
        </div>

        {/* Right column: Paste a link + Added sources */}
        <div className="space-y-5">
          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <label
              htmlFor="paste-link"
              className="block text-sm font-semibold text-text"
            >
              Paste a link
            </label>
            <form onSubmit={handleAddLink} className="flex flex-col sm:flex-row gap-2.5">
              <input
                id="paste-link"
                type="text"
                value={linkInput}
                onChange={(e) => {
                  setLinkInput(e.target.value)
                  setLinkError('')
                }}
                placeholder="Doc, website, article or video URL"
                className="flex-1 min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3.5 py-2 text-sm text-text placeholder:text-text-muted"
              />
              <button
                type="submit"
                disabled={addingLink}
                className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-60 transition cursor-pointer shrink-0"
              >
                {addingLink ? 'Fetching...' : 'Add'}
              </button>
            </form>
            {linkError && (
              <p role="alert" className="text-xs font-medium text-danger">
                {linkError}
              </p>
            )}
            <p className="text-xs text-text-muted">
              Google Docs, news articles, Wikipedia, YouTube
            </p>
          </section>

          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <label
              htmlFor="paste-transcript"
              className="block text-sm font-semibold text-text"
            >
              Paste a transcript
            </label>
            <p className="text-xs text-text-muted">
              Video link not working? On YouTube, open the description, choose
              &ldquo;Show transcript&rdquo;, copy the text, and paste it here. You can also
              upload a .srt or .vtt caption file above.
            </p>
            <input
              id="transcript-title"
              type="text"
              value={pasteTitle}
              maxLength={80}
              onChange={(e) => setPasteTitle(e.target.value)}
              placeholder="Title (optional), e.g. Lecture 3 Hashing"
              aria-label="Transcript title"
              className="w-full min-h-[44px] rounded-xl border border-border-input bg-surface-2 px-3.5 py-2 text-sm text-text placeholder:text-text-muted"
            />
            <textarea
              id="paste-transcript"
              rows={5}
              value={pasteText}
              onChange={(e) => {
                setPasteText(e.target.value)
                setPasteError('')
                setPasteSuccess('')
              }}
              placeholder="Paste the video transcript or any lecture text here"
              className="w-full rounded-xl border border-border-input bg-surface-2 px-3.5 py-3 text-sm text-text placeholder:text-text-muted resize-y"
            />
            <button
              type="button"
              disabled={uploading}
              onClick={handleAddTranscript}
              className="min-h-[44px] rounded-xl bg-accent px-5 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-60 transition cursor-pointer"
            >
              {uploading ? 'Adding...' : 'Add transcript'}
            </button>
            {pasteError && (
              <p role="alert" className="text-xs font-medium text-danger">
                {pasteError}
              </p>
            )}
            {pasteSuccess && !pasteError && (
              <p className="text-xs font-medium text-success-text">{pasteSuccess}</p>
            )}
          </section>

          <section className="rounded-2xl border border-border bg-surface p-5 space-y-3">
            <h2 className="text-sm font-semibold text-text">Added sources</h2>
            {sources.length === 0 ? (
              <p className="rounded-xl bg-surface-2 p-4 text-sm text-text-muted">
                No files or links added yet.
              </p>
            ) : (
              <ul className="space-y-2.5">
                {sources.map((src) => (
                  <li
                    key={src.id}
                    className="flex items-center justify-between gap-3 rounded-xl bg-surface-2 px-3.5 py-3 border border-border/60"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="text-accent shrink-0" aria-hidden="true">
                        {src.kind === 'web' ? (
                          <Link2 className="h-4 w-4" />
                        ) : (
                          <FileText className="h-4 w-4" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-text truncate">
                          {src.name}
                        </p>
                        <p className="text-xs text-text-muted">{src.meta}</p>
                        {src.extractionNote && (
                          <p className="text-[11px] text-warning-text mt-0.5">
                            {src.extractionNote}
                          </p>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={deletingId === src.id}
                      onClick={() => removeSource(src.id)}
                      aria-label={`Remove ${src.name}`}
                      className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-text-muted hover:bg-surface hover:text-danger disabled:opacity-50 transition cursor-pointer"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      {/* Validation error */}
      {validationError && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger-tint px-4 py-3 text-sm font-medium text-danger"
        >
          {validationError}
        </p>
      )}

      {/* Footer */}
      <footer className="flex flex-wrap items-center justify-between gap-4 pt-2">
        <p className="text-sm text-text-muted">
          {sources.length} of {MAX_SOURCES} sources added
        </p>
        <button
          type="button"
          disabled={savingNext || uploading || addingLink}
          onClick={handleNext}
          className="min-h-[44px] rounded-xl bg-accent px-6 py-2.5 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-60 transition cursor-pointer"
        >
          {savingNext ? 'Saving...' : 'Next'}
        </button>
      </footer>
    </div>
  )
}
