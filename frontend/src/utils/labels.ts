import type {
  AttendanceStatus,
  DemoRole,
  FeedbackStatus,
  StudentStatus,
  TaskKind,
  TimelineEventKind,
} from '@/types/api'

export const STUDENT_STATUS_LABEL: Record<StudentStatus, string> = {
  consulting: '咨询中',
  assessed: '已测评',
  trial: '体验课中',
  enrolled: '已成交',
  studying: '在读中',
  completed: '已结课',
  lost: '已流失',
  // Historical data may still contain this value. Present it as the nearest
  // current business state without exposing a dead stage option.
  planned: '在读中',
}

export const ROLE_LABEL: Record<DemoRole, string> = {
  owner: '大老板',
  campus_manager: '校区老板',
  academic_lead: '教务负责人',
  homeroom: '班主任',
  consultant: '课程顾问',
}

export const ALL_DEMO_ROLES: DemoRole[] = [
  'consultant',
  'homeroom',
  'academic_lead',
  'campus_manager',
  'owner',
]

export const STAGE_PROGRESS_LABEL: Record<string, string> = {
  passed: '已通过',
  consolidating: '仍需巩固',
  behind: '进度落后',
  not_started: '尚未开始',
}

export const PLAN_STATUS_LABEL: Record<string, string> = {
  draft: '草稿中',
  confirmed: '当前生效',
  superseded: '历史版本',
}

export const EXAM_TYPE_LABEL: Record<string, string> = {
  midterm_1: '上学期期中',
  final_1: '上学期期末',
  midterm_2: '下学期期中',
  final_2: '下学期期末',
  monthly: '月考',
  mock: '模拟考',
  zhongkao: '中考',
  gaokao: '高考',
}

export const SUBMISSION_STATUS_LABEL: Record<string, string> = {
  missing: '未交卷',
  uploaded: '已上传待分析',
  analyzed: '已分析待沟通',
  communicated: '已沟通',
}

export const REMEDIATION_STATUS_LABEL: Record<string, string> = {
  pending: '待重讲',
  re_taught: '已重讲待复测',
  retesting_d3: '3天复测中',
  retesting_d7: '7天复测中',
  retesting_d14: '14天复测中',
  mastered: '复测通过',
}

export const EVIDENCE_SOURCE_LABEL: Record<string, string> = {
  feedback: '课堂反馈',
  assessment: '入学测评',
  baseline: '入学基线',
  exam: '考试记录',
  exam_paper: '考试试卷',
  exam_review: '试卷复盘',
  practice: '练习检测',
  teaching_plan: '教学计划',
  plan: '教学计划',
  paper_analysis: '试卷分析',
  attendance: '考勤请假',
  exam_observation: '试卷观察',
  meeting: '家长会纪要',
  promise: '机构承诺',
  remediation: '错题复测',
  profile: '学生档案',
}

export const AI_MODE_LABEL: Record<string, string> = {
  llm: 'AI 智能生成',
  mock_fallback: '本地规则生成',
  manual: '人工维护',
  configured: '已接入',
  not_integrated: '暂未接入',
  fallback: '离线降级',
}

export function formatAiMode(mode?: string | null): string {
  if (!mode) return '本地规则生成'
  return AI_MODE_LABEL[mode] ?? mode
}

export const PACKAGE_SOURCE_LABEL: Record<string, string> = {
  seed: '演示预置',
  demo_seed: '演示预置',
  manual: '手动录入',
  enrolled: '报名录入',
  renewal: '续课新增',
  adjustment: '教务调整',
}

export function formatPackageSource(source?: string | null): string {
  if (!source) return '系统记录'
  return PACKAGE_SOURCE_LABEL[source] ?? source
}

export const PROMISE_STATUS_LABEL: Record<string, string> = {
  open: '待跟进',
  in_progress: '跟进中',
  done: '已完成',
}

export const RENEWAL_STAGE_LABEL: Record<string, string> = {
  normal: '正常教学',
  prepare_results: '成果整理',
  prepare_plan: '方案准备',
  communicate: '续课沟通',
  urgent_followup: '重点跟进',
  closure_review: '课时已用完',
}

export const ADVICE_SCENARIO_LABEL: Record<string, string> = {
  new_consultation: '首次面咨',
  post_trial: '体验课后',
  ongoing_service: '在读维护',
  retention: '续费挽留',
}

export function formatAdviceScenario(scenario?: string | null): string {
  if (!scenario) return ''
  return ADVICE_SCENARIO_LABEL[scenario] ?? scenario
}

export const AGENT_NAME_LABEL: Record<string, string> = {
  diagnosis: '入学诊断报告',
  class_feedback: '课后微信反馈',
  lesson_summary: '课堂总结解析',
  teaching_plan: '教学计划提取',
  paper_analysis: '试卷智能分析',
  exam_alignment: '考情解读（考教对照）',
  parent_meeting_public_report: '家长会家长版报告',
  parent_meeting_teacher_brief: '家长会控场内参',
  parent_meeting_parent_message: '家长会寄语',
  parent_meeting_wechat_draft: '家长会微信文案',
  coach_consult: 'AI 谈单教练',
  MeetingAnalysis: '家长会纪要分析',
  Reports: '阶段报告生成',
  legacy_text: '通用文本/摘要',
}

export function formatAgentName(agent: string): string {
  return AGENT_NAME_LABEL[agent] ?? agent
}

export const TASK_KIND_LABEL: Record<TaskKind, string> = {
  feedback: '课堂反馈',
  collect_paper: '待收试卷',
  renewal: '续课准备',
  remediation: '错题复测',
}

export const ATTENDANCE_LABEL: Record<AttendanceStatus, string> = {
  present: '已到课',
  absent: '缺勤 / 请假',
}

export const FEEDBACK_STATUS_LABEL: Record<FeedbackStatus, string> = {
  pending: '待提交',
  submitted: '已提交',
  not_required: '缺勤免填',
}

export const EXAM_CELL_STATUS_LABEL: Record<string, string> = {
  not_started: '未开始',
  missing_paper: '待上传',
  uploaded: '已上传',
  analyzed: '已分析',
  not_taken: '未考/无卷',
}

export const TIMELINE_KIND_LABEL: Record<TimelineEventKind, string> = {
  feedback: '课堂总结',
  followup: '日常沟通',
  trial: '体验课',
  assessment: '入学测评',
  closure: '历史状态变更',
  reopen: '复学恢复',
  plan: '教学计划',
  teaching_plan: '教学计划',
  exam: '考试记录',
  remediation: '错题复测',
  renewal_record: '续课跟进',
  paper_analysis: '试卷分析',
}

export const DEFAULT_SUBJECTS = ['数学', '物理', '英语']

export const RENEWAL_RECORD_STAGE_OPTIONS = [
  '成果整理',
  '方案准备',
  '续课沟通',
  '重点跟进',
  '已续费',
] as const

export const RENEWAL_OUTCOME_OPTIONS = [
  '跟进中',
  '意向明确',
  '考虑中',
  '已成交',
  '暂不续课',
] as const

export const RENEWAL_OUTCOME_DONE = '已成交'
