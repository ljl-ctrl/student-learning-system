import { ApiError, getApiDemoRole, isDemoRoleHeaderEnabled } from './client'
import type {
  CoachCaseData,
  CoachChatAction,
  CoachKbDoc,
  CoachKbRef,
  CoachLearnItem,
  CoachLearnLesson,
  CoachLearnTrack,
  CoachMeta,
  CoachMode,
  CoachRecordKind,
  CoachSavedCase,
  CoachSaveTargetType,
  CoachSession,
  CoachStreamDonePayload,
  CoachStreamMetaPayload,
  CoachStyle,
  CoachStudentContext,
  CoachTargetMode,
  CoachViewState,
} from '@/types/coach'

const BASE = '/api/v1/coach'

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) }
  if (isDemoRoleHeaderEnabled()) {
    headers['X-Demo-Role'] = getApiDemoRole()
  }
  return headers
}

async function jsonRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: authHeaders({
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers as Record<string, string> | undefined),
    }),
  })
  if (!res.ok) {
    let message = `请求失败（${res.status}）`
    let code = 'HTTP_ERROR'
    try {
      const body = await res.json()
      message = body?.error?.message || body?.detail || message
      code = body?.error?.code || code
    } catch {
      // ignore non-JSON error
    }
    throw new ApiError(res.status, code, message)
  }
  return (await res.json()) as T
}

export interface CoachStreamHandlers {
  signal?: AbortSignal
  onMeta?: (payload: CoachStreamMetaPayload) => void
  onDelta?: (payload: { text?: string; reasoning?: string }) => void
}

async function streamPost(
  path: string,
  body: unknown,
  handlers: CoachStreamHandlers = {},
): Promise<CoachStreamDonePayload> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json', Accept: 'text/event-stream' }),
    body: JSON.stringify(body),
    signal: handlers.signal,
  })
  if (!res.ok) {
    let message = `请求失败（${res.status}）`
    try {
      const err = await res.json()
      message = err?.error?.message || err?.detail || message
    } catch {
      // ignore
    }
    throw new ApiError(res.status, 'STREAM_ERROR', message)
  }
  const reader = res.body?.getReader()
  if (!reader) throw new Error('未收到流式响应，请重试')
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error('输出流提前结束，请重试')
      buffer += decoder.decode(value, { stream: true })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        const trimmed = frame.trim()
        if (!trimmed || trimmed.startsWith(':')) continue
        const kind = /^event:\s*(\w+)/m.exec(trimmed)?.[1]
        if (!kind) continue
        const raw = trimmed
          .split(/\r?\n/)
          .filter((line) => line.startsWith('data:'))
          .map((line) => line.slice(5).trimStart())
          .join('\n')
        const data = JSON.parse(raw)
        if (kind === 'error') throw new Error(typeof data === 'string' ? data : data?.message || '生成失败')
        if (kind === 'meta') handlers.onMeta?.(data as CoachStreamMetaPayload)
        if (kind === 'delta') handlers.onDelta?.(data as { text?: string; reasoning?: string })
        if (kind === 'done') return data as CoachStreamDonePayload
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}

export const coachApi = {
  getMeta() {
    return jsonRequest<CoachMeta>('/meta')
  },
  searchKb(q: string, topK = 6) {
    const params = new URLSearchParams({ q, top_k: String(topK) })
    return jsonRequest<CoachKbRef[]>(`/kb/search?${params}`)
  },
  getKbDoc(docId: string) {
    return jsonRequest<CoachKbDoc>(`/kb/docs/${encodeURIComponent(docId)}`)
  },
  getLearnIndex(track: CoachLearnTrack) {
    return jsonRequest<CoachLearnItem[]>(`/learn?track=${encodeURIComponent(track)}`)
  },
  getLearnLesson(track: CoachLearnTrack, filename: string) {
    return jsonRequest<CoachLearnLesson>(`/learn/${encodeURIComponent(track)}/${encodeURIComponent(filename)}`)
  },
  listCases() {
    return jsonRequest<CoachSavedCase[]>('/cases')
  },
  createCase(name: string, caseData: CoachCaseData) {
    return jsonRequest<CoachSavedCase>('/cases', {
      method: 'POST',
      body: JSON.stringify({ name, case: caseData }),
    })
  },
  deleteCase(caseId: string) {
    return jsonRequest<{ ok: boolean; id: string }>(`/cases/${encodeURIComponent(caseId)}`, {
      method: 'DELETE',
    })
  },
  getStudentContext(studentId: string) {
    return jsonRequest<CoachStudentContext>(`/students/${encodeURIComponent(studentId)}/context`)
  },
  listSessions() {
    return jsonRequest<CoachSession[]>('/sessions')
  },
  createSession(payload: {
    title?: string
    mode: CoachMode
    style?: CoachStyle
    target_mode: CoachTargetMode
    student_id?: string | null
    case?: Partial<CoachCaseData>
    use_kb?: boolean
  }) {
    return jsonRequest<CoachSession>('/sessions', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  getSession(sessionId: string) {
    return jsonRequest<CoachSession>(`/sessions/${encodeURIComponent(sessionId)}`)
  },
  patchSession(
    sessionId: string,
    payload: Partial<{
      title: string
      mode: CoachMode
      style: CoachStyle
      target_mode: CoachTargetMode
      student_id: string | null
      case: Partial<CoachCaseData>
      view_state: CoachViewState
      pinned: boolean
      use_kb: boolean
    }>,
  ) {
    return jsonRequest<CoachSession>(`/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },
  deleteSession(sessionId: string) {
    return jsonRequest<{ ok: boolean; id: string }>(`/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    })
  },
  chatStream(
    sessionId: string,
    payload: { content: string; action?: CoachChatAction; use_kb?: boolean },
    handlers: CoachStreamHandlers,
  ) {
    return streamPost(`/sessions/${encodeURIComponent(sessionId)}/chat/stream`, payload, handlers)
  },
  recordStream(
    sessionId: string,
    payload: { transcript: string; kind: CoachRecordKind; use_kb?: boolean },
    handlers: CoachStreamHandlers,
  ) {
    return streamPost(`/sessions/${encodeURIComponent(sessionId)}/record/stream`, payload, handlers)
  },
  reviewStream(
    sessionId: string,
    payload: { use_kb?: boolean },
    handlers: CoachStreamHandlers,
  ) {
    return streamPost(`/sessions/${encodeURIComponent(sessionId)}/review/stream`, payload, handlers)
  },
  saveFollowup(
    sessionId: string,
    payload: {
      target_type: CoachSaveTargetType
      content: string
      record_date?: string
      channel?: string
      stage?: string
      outcome?: string
      next_followup_date?: string
    },
  ) {
    return jsonRequest<{ ok: boolean; target_type: CoachSaveTargetType; student_id: string; record: unknown }>(
      `/sessions/${encodeURIComponent(sessionId)}/save-followup`,
      { method: 'POST', body: JSON.stringify(payload) },
    )
  },
}
