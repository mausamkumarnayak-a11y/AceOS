// API client for AceOS backend with automatic device UUID, SSE streaming, and clean error parsing.

const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
const DEFAULT_TIMEOUT_MS = 30000
const LONG_TIMEOUT_MS = 120000
const READ_CACHE_TTL_MS = 15000

const inflightGets = new Map()
const readCache = new Map()
const inflightExplains = new Map()
const explainCache = new Map()
const EXPLAIN_CACHE_TTL_MS = 3600000
let readCacheGeneration = 0

function getCachedRead(key) {
  const entry = readCache.get(key)
  if (!entry) return null
  if (Date.now() > entry.expiresAt) {
    readCache.delete(key)
    return null
  }
  return entry.data
}

function setCachedRead(key, data, ttlMs = READ_CACHE_TTL_MS) {
  readCache.set(key, { data, expiresAt: Date.now() + ttlMs })
}

export function invalidateApiCache(prefix = '') {
  if (!prefix) {
    readCache.clear()
    inflightGets.clear()
    readCacheGeneration += 1
    return
  }
  for (const key of readCache.keys()) {
    if (key.includes(prefix)) {
      readCache.delete(key)
    }
  }
  for (const key of inflightGets.keys()) {
    if (key.includes(prefix)) {
      inflightGets.delete(key)
    }
  }
  readCacheGeneration += 1
}

export function getDeviceId() {
  const KEY = 'aceos_device_uuid'
  let id = localStorage.getItem(KEY)
  if (!id) {
    id =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `dev-${Date.now()}-${Math.random().toString(16).slice(2)}`
    localStorage.setItem(KEY, id)
  }
  return id
}

async function request(path, options = {}) {
  const {
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: externalSignal,
    cacheTtlMs = 0,
    invalidatePrefixes = [],
    ...fetchOptions
  } = options
  const method = (fetchOptions.method || 'GET').toUpperCase()
  const cacheKey = `${method}:${path}`
  const requestCacheGeneration = readCacheGeneration

  if (method === 'GET' && !externalSignal) {
    if (cacheTtlMs > 0) {
      const cached = getCachedRead(cacheKey)
      if (cached !== null) return cached
    }
    if (inflightGets.has(cacheKey)) {
      return inflightGets.get(cacheKey)
    }
  }

  const exec = (async () => {
    const headers = {
      'X-Device-Id': getDeviceId(),
      ...(fetchOptions.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(fetchOptions.headers || {}),
    }

    const controller = new AbortController()
    let timedOut = false
    const timer =
      timeoutMs > 0
        ? setTimeout(() => {
            timedOut = true
            controller.abort()
          }, timeoutMs)
        : null

    const onExternalAbort = () => controller.abort()
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort()
      else externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }

    let res
    try {
      res = await fetch(`${API_BASE}${path}`, {
        ...fetchOptions,
        headers,
        signal: controller.signal,
      })
    } catch (err) {
      if (timer) clearTimeout(timer)
      if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort)
      if (timedOut) {
        const timeoutErr = new Error('Request timed out. Please try again.')
        timeoutErr.status = 408
        throw timeoutErr
      }
      throw err
    }

    if (timer) clearTimeout(timer)
    if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort)

    if (!res.ok) {
      let message = `Request failed (${res.status})`
      try {
        const text = await res.text()
        if (text) {
          try {
            const parsed = JSON.parse(text)
            message = parsed.detail || parsed.message || message
          } catch {
            message = text
          }
        }
      } catch {
        // ignore read errors
      }
      const err = new Error(message)
      err.status = res.status
      throw err
    }

    const data = res.status === 204 ? null : await res.json()
    if (method === 'GET' && cacheTtlMs > 0 && requestCacheGeneration === readCacheGeneration) {
      setCachedRead(cacheKey, data, cacheTtlMs)
    } else if (method !== 'GET') {
      if (invalidatePrefixes.length) {
        invalidatePrefixes.forEach((prefix) => invalidateApiCache(prefix))
      } else {
        invalidateApiCache()
      }
    }
    return data
  })()

  if (method === 'GET' && !externalSignal) {
    inflightGets.set(cacheKey, exec)
    try {
      return await exec
    } finally {
      inflightGets.delete(cacheKey)
    }
  }
  return exec
}

export async function streamRunEvents(
  runId,
  { afterSeq = 0, onEvent, onError, onClose, signal } = {}
) {
  try {
    const res = await fetch(
      `${API_BASE}/api/runs/${runId}/events?after_seq=${encodeURIComponent(afterSeq)}`,
      {
        method: 'GET',
        headers: {
          'X-Device-Id': getDeviceId(),
          Accept: 'text/event-stream',
        },
        signal,
      }
    )

    if (!res.ok || !res.body) {
      let message = `SSE stream failed (${res.status})`
      try {
        const text = await res.text()
        if (text) {
          const parsed = JSON.parse(text)
          message = parsed.detail || parsed.message || message
        }
      } catch {
        // ignore parse errors
      }
      const err = new Error(message)
      err.status = res.status
      throw err
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() || ''

      for (const block of blocks) {
        const lines = block.split(/\r?\n/)
        let dataLine = ''
        for (const line of lines) {
          if (line.startsWith(':')) continue
          if (line.startsWith('data:')) {
            dataLine += line.slice(5).trim()
          }
        }
        if (dataLine) {
          try {
            const parsed = JSON.parse(dataLine)
            onEvent?.(parsed)
          } catch {
            // ignore malformed keepalive
          }
        }
      }
    }
    onClose?.()
  } catch (err) {
    if (err?.name === 'AbortError') return
    onError?.(err)
  }
}

export const api = {
  health: () => request('/health'),
  getSample: () => request('/api/sample', { cacheTtlMs: 60000 }),

  // Sessions & Sources (Phase 2B)
  createSession: (payload) =>
    request('/api/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  getSession: (sessionId) => request(`/api/sessions/${sessionId}`),
  updateSession: (sessionId, payload) =>
    request(`/api/sessions/${sessionId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  uploadFiles: (sessionId, formData) =>
    request(`/api/sessions/${sessionId}/upload`, {
      method: 'POST',
      body: formData,
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  addUrl: (sessionId, payload) =>
    request(`/api/sessions/${sessionId}/urls`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  listSources: (sessionId) => request(`/api/sessions/${sessionId}/sources`),
  deleteSource: (sessionId, documentId) =>
    request(`/api/sessions/${sessionId}/sources/${documentId}`, { method: 'DELETE' }),
  getSource: (sourceId) => request(`/api/sources/${sourceId}`),
  getDocumentChunks: (documentId) => request(`/api/documents/${documentId}/chunks`),

  // Research Runs, HITL, Report & Follow-ups (Phase 3)
  startRun: (sessionId, payload = {}) =>
    request(`/api/sessions/${sessionId}/runs`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  getRun: (runId) => request(`/api/runs/${runId}`),
  updatePlan: (runId, plan) =>
    request(`/api/runs/${runId}/plan`, { method: 'PUT', body: JSON.stringify({ plan }) }),
  answerQuestion: (runId, answer) =>
    request(`/api/runs/${runId}/answer`, { method: 'POST', body: JSON.stringify(answer) }),
  approveAction: (runId, decision) =>
    request(`/api/runs/${runId}/approve`, { method: 'POST', body: JSON.stringify(decision) }),
  stopRun: (runId) => request(`/api/runs/${runId}/stop`, { method: 'POST' }),
  getReport: (runId) => request(`/api/runs/${runId}/report`, { cacheTtlMs: 300000 }),
  flagClaim: (runId, payload) =>
    request(`/api/runs/${runId}/citations/flag`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  askFollowup: (sessionId, question, runId = null) =>
    request(`/api/sessions/${sessionId}/followup`, {
      method: 'POST',
      body: JSON.stringify({ question, run_id: runId }),
      timeoutMs: LONG_TIMEOUT_MS,
    }),

  // Learn, Flashcards, Quizzes, Notes (Phase 4)
  explainConcept: (payload) => {
    const key = [
      payload?.session_id || '',
      (payload?.concept || '').trim().toLowerCase(),
      payload?.mode || 'simple',
      payload?.level || 'intermediate',
      payload?.source_revision || '',
    ].join('|')
    const cached = explainCache.get(key)
    if (cached && Date.now() < cached.expiresAt) {
      return Promise.resolve(cached.data)
    }
    if (inflightExplains.has(key)) {
      return inflightExplains.get(key)
    }
    const p = request('/api/learn/explain', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    })
      .then((data) => {
        explainCache.set(key, { data, expiresAt: Date.now() + EXPLAIN_CACHE_TTL_MS })
        return data
      })
      .finally(() => {
        inflightExplains.delete(key)
      })
    inflightExplains.set(key, p)
    return p
  },
  checkConcept: (payload) =>
    request('/api/learn/check', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  listFlashcards: (sessionId) =>
    request(`/api/sessions/${sessionId}/flashcards`, { cacheTtlMs: 300000 }),
  generateFlashcards: (sessionId, payload = {}) =>
    request(`/api/sessions/${sessionId}/flashcards/generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
      invalidatePrefixes: [`/api/sessions/${sessionId}/flashcards`],
    }),
  updateFlashcard: (cardId, status) =>
    request(`/api/flashcards/${cardId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
      invalidatePrefixes: ['/flashcards'],
    }),
  generateQuizzes: (sessionId, payload = {}) =>
    request(`/api/sessions/${sessionId}/quizzes/generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  listNotes: (sessionId) =>
    request(`/api/sessions/${sessionId}/notes`, { cacheTtlMs: 300000 }),
  generateNotes: (sessionId, payload = {}) =>
    request(`/api/sessions/${sessionId}/notes/generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
      invalidatePrefixes: [`/api/sessions/${sessionId}/notes`],
    }),
  createNote: (sessionId, payload) =>
    request(`/api/sessions/${sessionId}/notes`, {
      method: 'POST',
      body: JSON.stringify(payload),
      invalidatePrefixes: [`/api/sessions/${sessionId}/notes`],
    }),
  updateNote: (noteId, payload) =>
    request(`/api/notes/${noteId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
      invalidatePrefixes: ['/notes'],
    }),
  deleteNote: (noteId) =>
    request(`/api/notes/${noteId}`, {
      method: 'DELETE',
      invalidatePrefixes: ['/notes'],
    }),

  // Study Plan (Phase 4)
  getStudyPlan: (sessionId) =>
    request(`/api/sessions/${sessionId}/plan`, { cacheTtlMs: 60000 }),
  regeneratePlan: (sessionId, payload) =>
    request(`/api/sessions/${sessionId}/plan`, {
      method: 'POST',
      body: JSON.stringify(payload),
      invalidatePrefixes: [`/api/sessions/${sessionId}/plan`],
    }),
  togglePlanTask: (taskId, payload) =>
    request(`/api/plan/tasks/${taskId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
      invalidatePrefixes: ['/plan'],
    }),

  // Voice Viva (Phase 4)
  getVivaQuestion: (payload) =>
    request('/api/viva/question', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  evaluateViva: (payload) =>
    request('/api/viva/evaluate', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: LONG_TIMEOUT_MS,
    }),
  getVivaSession: (vivaSessionId) => request(`/api/viva/${vivaSessionId}`),
  endVivaSession: (vivaSessionId) =>
    request(`/api/viva/${vivaSessionId}/end`, { method: 'POST' }),

  // Progress Analytics (Phase 4)
  getProgress: (sessionId, period = '4w') =>
    request(`/api/progress/${sessionId}?period=${encodeURIComponent(period)}`, {
      cacheTtlMs: 60000,
    }),
}
