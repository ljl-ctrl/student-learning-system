import type {
  InternalEvidence,
  Task,
  TimelineEvent,
} from '@/types/api'

export type DueGroup = 'overdue' | 'today' | 'upcoming'

export function classifyDueGroup(dueOn: string, today: string): DueGroup {
  if (!today) return 'today'
  if (dueOn < today) return 'overdue'
  if (dueOn === today) return 'today'
  return 'upcoming'
}

export function groupTasksByDue(tasks: Task[], today: string) {
  const overdue: Task[] = []
  const dueToday: Task[] = []
  const upcoming: Task[] = []
  const papers: Task[] = []
  for (const task of tasks) {
    if (task.kind === 'collect_paper') {
      papers.push(task)
      continue
    }
    const group = classifyDueGroup(task.due_on, today)
    if (group === 'overdue') overdue.push(task)
    else if (group === 'today') dueToday.push(task)
    else upcoming.push(task)
  }
  return { overdue, today: dueToday, upcoming, papers }
}

export function formatShortDate(isoDateOrDateTime: string): string {
  if (!isoDateOrDateTime) return '—'
  const match = isoDateOrDateTime.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (!match) return isoDateOrDateTime
  return `${match[1]}-${match[2]}-${match[3]}`
}

export function formatDateTime(isoDateTime: string): string {
  if (!isoDateTime) return '—'
  const datePart = isoDateTime.slice(0, 10)
  const timeMatch = isoDateTime.match(/T(\d{2}:\d{2})/)
  return timeMatch ? `${datePart} ${timeMatch[1]}` : datePart
}

export function generateIdempotencyKey(lessonId: string, studentId: string): string {
  const clean = (s: string) => s.replace(/[^a-zA-Z0-9._-]/g, '')
  const random =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID().replace(/-/g, '').slice(0, 16)
      : `${Date.now()}${Math.random().toString(36).slice(2, 10)}`
  return `fb-${clean(lessonId)}-${clean(studentId)}-${random}`
}

export function createEmptyEvidence(): InternalEvidence {
  return {
    classroom_performance: '',
    homework_assigned: '',
    next_lesson_todo: '',
    risk_flags: [],
  }
}

export function hasEventWeaknessOrRisk(event: TimelineEvent): boolean {
  if (event.internal_evidence?.risk_flags.length) return true
  if (event.kind === 'assessment' && /提示|薄弱|待补|风险|未通过/.test(event.text)) {
    return true
  }
  return false
}

export function validateDualFeedback(
  rawNote: string,
  parentWechatFinal: string,
): string | null {
  if (!rawNote.trim()) {
    return '请先输入老师本节课的原始课堂总结'
  }
  if (!parentWechatFinal.trim()) {
    return '请确认并填写发给家长的微信版文案'
  }
  return null
}

export async function copyTextSafely(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // Fallback below
    }
  }
  try {
    const area = document.createElement('textarea')
    area.value = text
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.top = '-9999px'
    area.style.left = '-9999px'
    document.body.appendChild(area)
    area.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(area)
    return ok
  } catch {
    return false
  }
}
