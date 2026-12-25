export const statuses = {
  pending: '待授课',
  completed: '已完成',
  skipped: '已跳过',
}
export const planStatuses = {
  active: '进行中',
  completed: '已结课',
  terminated: '已中止',
}
export type PlanLifecycle = keyof typeof planStatuses
export const relations = {
  new_lesson: '新课',
  review_consolidate: '巩固',
  drill_practice: '刷题',
  manual_link: '手动',
}
export const blocks = {
  baseline_assessment: '基础诊断',
  stage_goals: '阶段目标与达标线',
  home_school_advice: '家校配合建议',
}
type Status = keyof typeof statuses
export interface PlanStatusChange {
  plan_item_id: string
  status: Status
}
export type LegacyStatus = Status | 'in_progress' | 'adjusted'
type Relation = keyof typeof relations
export interface PlanWarning {
  code: 'GRADE_MISMATCH' | 'COMPLETED_INFERRED' | 'TOTAL_MISMATCH' | 'STAGE_AUTO_SPLIT' | 'OTHER'
  level: 'error' | 'warning' | 'info'
  title: string
  message: string
  meta?: Record<string, any>
}
export interface PlanItem {
  seq: number
  phase_name: string
  topic: string
  key_points: string[]
  normalized_chapters: string[]
  planned_hours: number | null
  planned_sessions: number
  status: Status | LegacyStatus
  remark: string | null
}
export interface PlanStage {
  stage_id: string
  stage_order: number
  name: string
  items: PlanItem[]
}
export interface TeachingPlan {
  title: string
  subject: string
  grade: string | null
  teacher_name: string | null
  term?: string | null
  unit_label: '课时' | '节'
  declared_total_sessions: number | null
  declared_total_hours: number | null
  summary_blocks: Record<keyof typeof blocks, string | null> | null
  items: PlanItem[]
  stages?: PlanStage[] | null
  extraction_warnings: string[]
  actionable_warnings?: PlanWarning[]
  parse_audit_logs?: string[]
}
export interface PublishedPlanVersion {
  id: string
  plan_id: string
  version: number
  change_token: string
}
export interface PlanVersion extends PublishedPlanVersion {
  is_active: boolean
  plan_status: PlanLifecycle
  terminated_reason: string | null
  terminated_at: string | null
  created_at: string
  filename: string | null
  item_ids: string[]
  plan: TeachingPlan
}
export interface PlanHistory {
  versions: PlanVersion[]
  adjustments: {
    id: string
    plan_id: string
    plan_group_id: string
    from_version: number
    to_version: number
    adjusted_at: string
    operator: string
    reason: string
    diff_summary: string
  }[]
  links: {
    id: string
    plan_id: string
    plan_item_id: string
    lesson_summary_id: string
    lesson_date: string
    relation_type: Relation
    actual_hours: number | null
  }[]
}
export interface Candidate {
  plan_id: string
  plan_title: string
  plan_item_id: string
  seq: number
  topic: string
  current_status: LegacyStatus
  suggested_status?: LegacyStatus | null
  relation_type?: Relation
  planned_hours: number
  actual_total: number
}
export interface PlanDeletionImpact {
  completed_items: number
  lesson_summaries: number
  exam_alignments: number
  revisions: number
  change_token: string
}
export interface ExamPlanMaterial {
  id: string
  revision_id?: string
  title: string
  subject: string
  teacher_name: string | null
  term: string | null
  plan_status: PlanLifecycle
  completed_sessions: number
  total_sessions: number
  items: PlanItem[]
  item_ids: string[]
}
export interface PlanSuggestion {
  lesson_summary_id: string
  subject: string
  base_version: number
  plan_id?: string | null
  change_token?: string | null
  candidates: Candidate[]
  manual: Candidate[]
  message: string
  raw_note?: string
}
