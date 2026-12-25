export interface ResolvedSourceLink {
  to: string
  label: string
}

/**
 * 将后端 source_kind / source_id / route_hint 映射为前端可跳转路由。
 * 保持后端 /api/v1/students/... route_hint 契约兼容，同时打通界面证据穿透。
 */
export function resolveSourceLink(params: {
  studentId: string
  sourceKind?: string | null
  sourceId?: string | null
  routeHint?: string | null
  subject?: string | null
}): ResolvedSourceLink | null {
  const { studentId, sourceKind, sourceId, routeHint, subject } = params
  const sid = encodeURIComponent(studentId)
  const kind = (sourceKind ?? '').toLowerCase()
  const id = sourceId ?? ''
  const hint = routeHint ?? ''

  // 1. 优先按 source_kind / source_id 精确跳转
  if (kind === 'feedback' || kind === 'attendance' || id.startsWith('L')) {
    const lessonId = /^L[0-9A-Za-z_-]+$/.test(id) ? id : ''
    if (lessonId) {
      return {
        to: `/lessons/${encodeURIComponent(lessonId)}/feedback/${sid}`,
        label: `查看课堂反馈 (${lessonId})`,
      }
    }
    return { to: `/students/${sid}#timeline`, label: '查看时间轴' }
  }

  if (kind === 'teaching_plan' || kind === 'plan' || id.startsWith('PLAN-')) {
    return { to: `/students/${sid}/plan`, label: '查看教学计划' }
  }

  if (
    kind === 'exam' ||
    kind === 'exam_paper' ||
    kind === 'exam_review' ||
    kind === 'exam_observation' ||
    kind === 'remediation' ||
    id.startsWith('EX-')
  ) {
    const examMatch = (id || hint).match(/(EX-[A-Za-z0-9_-]+)/)
    if (examMatch?.[1]) {
      const qs = subject ? `?subject=${encodeURIComponent(subject)}` : ''
      return {
        to: `/students/${sid}/exams/${encodeURIComponent(examMatch[1])}${qs}`,
        label: `查看试卷复盘 (${examMatch[1]})`,
      }
    }
    return { to: `/students/${sid}#exams`, label: '查看考试与试卷' }
  }

  if (id.startsWith('MTG-')) {
    return { to: `/students/${sid}/meetings?report=${encodeURIComponent(id)}`, label: '查看家长会记录' }
  }
  if (kind === 'meeting' || kind === 'promise' || id.startsWith('PRM-')) {
    return { to: `/students/${sid}/meetings`, label: '查看家长会记录' }
  }

  if (kind === 'assessment' || kind === 'baseline' || id.startsWith('BL-') || id === 'A1') {
    return { to: `/students/${sid}/assessments`, label: '查看测评与基线' }
  }

  if (kind === 'consultation') {
    return { to: `/students/${sid}/consultation`, label: '查看顾问谈单' }
  }

  if (kind === 'profile') {
    return { to: `/students/${sid}`, label: '查看学生档案' }
  }

  if (kind === 'renewal') {
    return { to: `/students/${sid}#renewal`, label: '查看续课管理' }
  }

  // 2. 回退解析后端 /api/v1/students/{id}/... route_hint
  if (hint) {
    const stripped = hint.replace(/^\/api\/v1/, '')
    if (stripped.startsWith(`/students/${studentId}/exams/`)) {
      const examPart = stripped.split('/')[4]?.split('?')[0]
      if (examPart) {
        const qs = subject ? `?subject=${encodeURIComponent(subject)}` : ''
        return { to: `/students/${sid}/exams/${encodeURIComponent(examPart)}${qs}`, label: '查看试卷复盘' }
      }
    }
    if (stripped.includes('/meetings')) {
      return { to: `/students/${sid}/meetings`, label: '查看家长会记录' }
    }
    if (stripped.includes('/plan')) {
      return { to: `/students/${sid}/plan`, label: '查看教学计划' }
    }
    if (stripped.includes('/assessments') || stripped.includes('/baseline')) {
      return { to: `/students/${sid}/assessments`, label: '查看测评与基线' }
    }
    if (stripped.includes('/consultation')) {
      return { to: `/students/${sid}/consultation`, label: '查看顾问谈单' }
    }
    if (stripped.includes('/timeline')) {
      return { to: `/students/${sid}#timeline`, label: '查看时间轴' }
    }
    if (stripped.startsWith('/students/')) {
      return { to: `/students/${sid}`, label: '查看学生档案' }
    }
  }

  return null
}

/** 构造可复用的幂等键（用于表单防重复提交与安全重试） */
export function makeIdempotencyKey(prefix: string): string {
  const safePrefix = prefix.replace(/[^a-zA-Z0-9._-]/g, '-').slice(0, 24)
  const rand =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID().replace(/-/g, '')
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
  return `${safePrefix}-${rand}`.slice(0, 120)
}
