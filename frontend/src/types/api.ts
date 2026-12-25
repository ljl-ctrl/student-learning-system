export type DemoRole =
  | 'owner'
  | 'campus_manager'
  | 'academic_lead'
  | 'homeroom'
  | 'consultant'

export interface ApiErrorBody {
  code: string
  message: string
  request_id: string
}

export interface Me {
  id: string
  role: DemoRole
  name: string
  campus: string
  today: string
  demo: boolean
  actions: string[]
}

export type TaskKind = 'feedback' | 'collect_paper' | 'renewal' | 'remediation'

export interface Task {
  id: string
  kind: TaskKind
  student_id: string
  name: string
  subject: string
  reason: string
  due_on: string
  object_id: string
  action: string
}

export interface TaskList {
  items: Task[]
}

// `planned` is retained for historical records returned by the API. It is not
// offered as a new stage in the UI.
export type StudentStatus =
  | 'consulting'
  | 'assessed'
  | 'planned'
  | 'trial'
  | 'enrolled'
  | 'studying'
  | 'completed'
  | 'lost'
export type StudentQuickFilter = 'all' | StudentStatus
export type StudentTodo = 'renewal' | 'missing' | 'paper' | 'feedback'
export interface StageChange {
  expected_stage: StudentStatus | null
  target: StudentStatus
  transfer_to?: string
  confirm_baseline: boolean
}
export type JsonValue = string | number | boolean | null | { [key: string]: JsonValue } | JsonValue[]
export type DimensionMap = Record<string, JsonValue>

export interface StudentSummary {
  id: string
  name: string
  grade: string
  school: string
  owner: string
  task_count: number
  status?: StudentStatus | null
  stage?: StudentStatus | null
  stage_at?: string | null
  stage_days?: number | null
  stage_review?: string | null
  overdue_days?: number
  has_baseline?: boolean | null
  campus?: string | null
  guardian_name?: string | null
  guardian_phone?: string | null
  gender?: string | null
  consultant?: string | null
  subjects?: string[] | null
  source?: string | null
  textbook?: string | null
  next_followup_date?: string | null
  core_needs?: string | null
  notes?: string | null
  created_at?: string | null
}

export interface StudentListItem extends StudentSummary {
  recent_record?: string | null
  lesson_balances: { subjects: string[]; balance: number; unit: string }[]
  recent_exam: { title: string; exam_date: string; paper_statuses: Record<string, ExamCellStatus> } | null
  missing_paper: boolean
  missing_feedback: boolean
}

export interface StudentList {
  stage_counts: Record<StudentQuickFilter, number>
  items: StudentListItem[]
  total: number
  page: number
  page_size: number
  grade_options: string[]
  owner_options: string[]
  subject_options: string[]
}

export interface PackageInfo {
  id: string
  subjects: string[]
  balance: number
  unit: string
  as_of: string
  source: string
  total_lessons?: number | null
  used_lessons?: number | null
  weekly_rate?: number | null
  expires_on?: string | null
  goal_reached?: boolean | null
  external_system?: string | null
  external_id?: string | null
  last_synced_at?: string | null
}

export interface StudentPatchInput {
  habits_personality?: DimensionMap
  name?: string
  gender?: string | null
  grade?: string
  school?: string
  campus?: string
  subjects?: string[]
  guardian_name?: string | null
  guardian_phone?: string | null
  owner?: string
  consultant?: string | null
  source?: string | null
  textbook?: string | null
  next_followup_date?: string | null
  core_needs?: string | null
  notes?: string | null
}

export interface FollowupInput {
  subject?: string | null
  parent_card?: ParentCard | null
  structured_tags?: StructuredTags | null
  kind: 'followup' | 'trial'
  occurred_on: string
  channel?: string | null
  contact_or_teacher?: string | null
  content: string
  parent_feedback?: string | null
  next_followup_date?: string | null
}

export interface FreeFeedbackInput {
  parent_card?: ParentCard | null
  structured_tags?: StructuredTags | null
  lesson_type?: LessonType
  subject: string
  occurred_on: string
  topic?: string | null
  raw_note: string
  classroom_performance?: string
  homework_assigned?: string
  next_lesson_todo?: string
  risk_flags?: string[]
  parent_wechat_final?: string | null
  attendance?: 'present' | 'absent'
}

export interface PackageCreateInput {
  subjects: string[]
  total_lessons?: number | null
  used_lessons?: number | null
  remaining_lessons?: number | null
  weekly_rate?: number
  unit?: string
  expires_on?: string | null
  as_of?: string | null
  source?: string
  goal_reached?: boolean
  external_system?: string | null
  external_id?: string | null
  last_synced_at?: string | null
}

export interface PackagePatchInput {
  subjects?: string[]
  total_lessons?: number | null
  used_lessons?: number | null
  remaining_lessons?: number | null
  weekly_rate?: number
  unit?: string
  expires_on?: string | null
  as_of?: string | null
  source?: string
  goal_reached?: boolean
  external_system?: string | null
  external_id?: string | null
  last_synced_at?: string | null
}

export interface StudentDetail extends StudentSummary {
  can_manage_stage?: boolean
  transfer_targets?: Record<string, string>
  campus: string
  tasks: Task[]
  packages: PackageInfo[] | null
  initial_summary: string
  habit_changes: string
  habits_updated_at?: string | null
  current_habits_personality?: DimensionMap
  assessment_status?: 'not_started' | 'draft' | 'completed'
  exams: {
    exam_id: string
    title: string
    exam_date: string
    subject: string
    score: number | null
    full_score: number | null
    has_paper: boolean
  }[]
}

export interface InternalEvidence {
  classroom_performance: string
  homework_assigned: string
  next_lesson_todo: string
  risk_flags: string[]
}

export interface ParseInput {
  lesson_id: string
  student_id: string
  subject: string
  raw_note: string
  public_content?: string | null
}

export interface ParseResponse {
  internal_evidence: InternalEvidence
  parent_wechat_draft: string
  parse_id: string
  mode: 'llm' | 'mock_fallback'
  needs_teacher_confirm: true
}

export interface FeedbackSubmitDualInput {
  lesson_version: number
  raw_note: string
  internal_evidence: InternalEvidence
  parent_wechat_final: string
}

export interface FeedbackSubmitLegacyInput {
  lesson_version: number
  raw: string
  next_action: string
}

export type FeedbackSubmitInput = FeedbackSubmitDualInput | FeedbackSubmitLegacyInput

export interface Receipt {
  lesson_version: number
  raw: string
  next_action?: string
  raw_note: string
  internal_evidence?: InternalEvidence | null
  parent_wechat_final?: string | null
  id: string
  lesson_id: string
  student_id: string
  created_at: string
  revision: number
}

export type AttendanceStatus = 'present' | 'absent'
export type FeedbackStatus = 'pending' | 'submitted' | 'not_required'

export interface RosterPerson {
  student_id: string
  name: string
  attendance: AttendanceStatus
  can_submit: boolean
  receipt: Receipt | null
  student_name: string
  attendance_status: AttendanceStatus
  feedback_status: FeedbackStatus
}

export interface Lesson {
  id: string
  subject: string
  teacher: string
  version: number
  occurred_at: string
  topic: string
  roster: RosterPerson[]
}

export type TimelineEventKind =
  | 'feedback'
  | 'followup'
  | 'trial'
  | 'assessment'
  | 'closure'
  | 'reopen'
  | 'plan'
  | 'teaching_plan'
  | 'exam'
  | 'remediation'
  | 'renewal_record'
  | 'paper_analysis'

export interface TimelineEvent {
  plan_suggestion?: import('./teachingPlan').PlanSuggestion | null
  parent_card?: ParentCard | null
  structured_tags?: StructuredTags | null
  lesson_extract?: StructuredLessonSummary | LessonSummaryExtractOutput | null
  needs_review?: boolean
  lesson_type?: LessonType | null
  status?: ReviewStatus | null
  lesson_id?: string | null
  kind: TimelineEventKind
  occurred_at: string
  source_id: string
  revision: number
  text: string
  next_action: string
  summary?: string | null
  raw_note?: string | null
  ai_analysis?: ClassroomAnalysis | null
  subject?: string | null
  topic?: string | null
  attendance?: string | null
  channel?: string | null
  contact_or_teacher?: string | null
  content?: string | null
  parent_feedback?: string | null
  next_followup_date?: string | null
  internal_evidence?: InternalEvidence | null
  parent_wechat_final?: string | null
}

export interface TimelineResponse {
  items: TimelineEvent[]
  total: number
  page: number
  page_size: number
}

/* === F2-A 入学建档、查重与四维测评基线 === */

export interface StudentProfile {
  id: string
  name: string
  school: string
  grade: string
  campus: string
  owner: string
  guardian_name?: string | null
  guardian_phone?: string | null
  consultant?: string | null
  gender?: string | null
  subjects: string[]
  status: StudentStatus
  created_at: string
}

export interface EnrollmentInput {
  name: string
  school: string
  grade: string
  campus: string
  guardian_name: string
  guardian_phone: string
  owner: string
  consultant?: string | null
  gender?: string | null
  subjects: string[]
  next_followup_date?: string | null
  allow_duplicate?: boolean
}

export interface DuplicateMatch {
  id: string
  name: string
  grade: string
  school: string
  guardian_phone: string | null
  status: StudentStatus
  match_type: 'exact' | 'possible'
}

export interface DuplicateCheck {
  matches: DuplicateMatch[]
  has_exact_match: boolean
  has_possible_match: boolean
}

export interface AssessmentData {
  questionnaire: DimensionMap
  subject_ability: DimensionMap
  habits_personality: DimensionMap
  parent_goals: DimensionMap
}

export interface AssessmentRecord extends AssessmentData {
  id: string
  student_id: string
  status: 'draft' | 'archived'
  updated_at: string
}

export interface DiagnosticReport {
  title: string
  summary: string
  key_points: string[]
  disclaimer?: string | null
}

export interface DiagnosticReports {
  comprehensive_diagnosis: DiagnosticReport
  weakness_analysis: DiagnosticReport
  teaching_suggestion: DiagnosticReport
  parent_goals_record: DiagnosticReport
}

export interface ReportDraftResponse {
  reports: DiagnosticReports
  mode: 'llm' | 'mock_fallback'
  needs_human_confirm: true
  generated_at: string
}

export interface BaselineSnapshot {
  student: StudentProfile
  assessment: AssessmentData
  reports: DiagnosticReports
  frozen_at: string
  frozen_by: string
  snapshot_hash: string
}

export interface AssessmentsResponse {
  student_id: string
  status: StudentStatus
  current_habits_personality: DimensionMap
  draft: AssessmentRecord | null
  archived: AssessmentRecord[]
  baseline_snapshot: BaselineSnapshot | null
}

export interface ArchiveAssessmentInput extends AssessmentData {
  reports?: DiagnosticReports | null
}

export interface ArchiveAssessmentResult {
  assessment: AssessmentRecord
  baseline_snapshot: BaselineSnapshot
  mode: 'llm' | 'mock_fallback' | 'provided'
}

export interface HabitsUpdateResponse {
  student_id: string
  habits_personality: DimensionMap
  updated_at: string
  baseline_unchanged: true
}

/* === F2-B 顾问谈单视图与个性化教学计划 === */

export interface ConsultationStudent {
  id: string
  name: string
  grade: string
  school: string
  campus: string
  subjects: string[]
}

export interface DiagnosticSummaryItem {
  title: string
  summary: string
}

export type EnrollmentStatus = StudentStatus

export interface ConsultationInput {
  course_recommendations: string[]
  open_questions: string[]
  notes: string
  enrollment_status?: EnrollmentStatus
}

export interface ConsultationView extends ConsultationInput {
  student: ConsultationStudent
  parent_goals: DimensionMap
  assessment_source: 'baseline' | 'draft' | 'none'
  diagnostic_summaries: Record<string, DiagnosticSummaryItem>
  updated_at: string | null
  isolation_notice: string
  advice_text?: string | null
  advice_scenario?: string | null
  advice_mode?: string | null
  advice_generated_at?: string | null
  enrollment_status: EnrollmentStatus
}

export type PlanStatus = 'draft' | 'confirmed' | 'superseded'
export type StageProgressStatus = 'passed' | 'consolidating' | 'behind' | 'not_started'

export interface PlanStage {
  id: string
  name: string
  goal: string
  planned_lessons: number
  acceptance_method: string
  note?: string
}

export interface PlanContent {
  subject?: string
  title: string
  stages: PlanStage[]
  adjustment_reason?: string
}

export interface ExtractedPlan {
  title: string
  adjustment_reason: string
  stages: (Omit<PlanStage, 'id' | 'planned_lessons'> & { planned_lessons: number | null })[]
}

export interface LearningPlan extends PlanContent {
  id: string
  student_id: string
  version: number
  status: PlanStatus
  created_from: 'manual' | 'assessment' | 'ai_draft'
  created_by: string
  created_at: string
  confirmed_at: string | null
  confirmed_by: string | null
}

export interface StageProgress {
  stage_id: string
  planned_lessons: number
  actual_lessons: number
  deviation_lessons: number
  status: StageProgressStatus
  evidence_summary: string
}

export interface PlanProgress {
  stages: StageProgress[]
  total_planned: number
  total_actual: number
  overall_deviation: number
}

export interface PlanView {
  student_id: string
  draft: LearningPlan | null
  current: LearningPlan | null
  versions: LearningPlan[]
  progress: PlanProgress | null
}

export interface GeneratedPlanResponse {
  plan: LearningPlan
  mode: 'llm' | 'mock_fallback'
  needs_human_confirm: true
}

export type MatrixSelfReport = 'understood' | 'not_understood' | 'unexpressed' | 'no_record'
export type MatrixTeacherJudgment = 'mastered' | 'partial' | 'weak' | 'unrated' | 'no_record'

export type ExamType =
  | 'midterm_1'
  | 'final_1'
  | 'midterm_2'
  | 'final_2'
  | 'monthly'
  | 'mock'
  | 'zhongkao'
  | 'gaokao'

export type ExamStatus = 'upcoming' | 'ongoing' | 'completed'
export type SubmissionStatus = 'missing' | 'uploaded' | 'analyzed' | 'communicated'

export interface ExamItem {
  id: string
  title: string
  exam_type: ExamType
  exam_date: string
  academic_year: string
  region?: string
  school?: string
  grade: string
  subjects: string[]
  status: ExamStatus
}

export interface ExamInput {
  id?: string | null
  title: string
  exam_type: ExamType
  exam_date: string
  academic_year: string
  region?: string
  school?: string
  grade: string
  subjects: string[]
  status?: ExamStatus
}

export interface ReminderRule {
  id: string
  code: string
  label: string
  offset_days: number
  enabled: boolean
}

export interface ReminderRuleUpdate {
  code: string
  offset_days: number
  enabled: boolean
}

export interface MissingStudentRef {
  student_id: string
  subjects: string[]
}

export interface ExamReminder {
  exam_id: string
  exam_title: string
  exam_date: string
  rule_code: string
  label: string
  offset_days: number
  due_on: string
  missing_students: MissingStudentRef[]
}

export interface ExamSubmission {
  exam_id: string
  student_id: string
  subject: string
  status: SubmissionStatus
  score?: number | null
  full_score?: number | null
  note?: string
  updated_at?: string | null
}

export interface ExamOverview {
  today: string
  exams: ExamItem[]
  reminder_rules: ReminderRule[]
  active_reminders: ExamReminder[]
  matrix: ExamSubmission[]
}

export interface StudentExamReminder extends ExamReminder {
  missing_subjects: string[]
  submissions: ExamSubmission[]
}

export interface StudentExamRemindersResponse {
  student_id: string
  today: string
  items: StudentExamReminder[]
}

/* === F3-B 试卷导入、8类失分证据链与错题复测闭环 === */

export type ErrorReason =
  | '尚未纳入教学范围'
  | '已计划但尚未讲授'
  | '学生缺勤导致遗漏'
  | '已讲但掌握不足'
  | '当时掌握但后续遗忘'
  | '基础掌握但综合应用不足'
  | '审题或计算过程错误'
  | '证据不足暂无法判断'

export type RemediationStatus =
  | 'pending'
  | 're_taught'
  | 'retesting_d3'
  | 'retesting_d7'
  | 'retesting_d14'
  | 'mastered'

export interface EvidenceRecord {
  occurred_at: string
  source_kind:
    | 'feedback'
    | 'assessment'
    | 'exam'
    | 'practice'
    | 'teaching_plan'
    | 'attendance'
    | 'exam_observation'
  source_id: string
  taught?: boolean | null
  attendance?: 'present' | 'absent' | 'no_record'
  self_report?: MatrixSelfReport
  teacher_judgment?: MatrixTeacherJudgment
  check_correct?: number | null
  check_total?: number | null
  quote?: string
  note?: string
}

export interface QuestionInput {
  q_no: string
  stem?: string
  score?: number | null
  full_score?: number | null
  item_type?: 'basic' | 'application' | 'unspecified'
  observed_error?: 'reading' | 'calculation' | null
  outside_teaching_scope?: boolean
  observation_note?: string
  error_reason?: ErrorReason | null
  approved_for_parent?: boolean
}

export interface ReviewedQuestion extends QuestionInput {
  error_reason: ErrorReason | null
  scoring_status?: 'scored' | 'pending_score' | string
  evidence_chain: EvidenceRecord[]
  self_report_only_warning: '本人表示听懂，尚无独立检测' | null
}

export interface RetestTodo {
  day_offset: number
  due_on: string
  label: string
  done: boolean
}

export interface RemediationItem {
  id: string
  student_id: string
  exam_id: string
  subject: string
  q_no: string
  error_reason: ErrorReason
  assigned_teacher: string
  status: RemediationStatus
  schedule_days: number[]
  retest_todos: RetestTodo[]
  variation_note: string
  created_at: string
  updated_at: string
}

export interface QualityFinding {
  q_no: string
  reason: ErrorReason
  evidence_chain: EvidenceRecord[]
  warning: string | null
}

export interface QualityReviewReport {
  title: string
  reason_counts: Partial<Record<ErrorReason, number>>
  evidence_gap_count: number
  coverage_summary: {
    total_lost_items: number
    taught_items: number
    planned_items: number
    absence_items: number
    independently_checked_items: number
  }
  findings: QualityFinding[]
}

export interface ParentApprovedItem {
  q_no: string
  score: number | null
  full_score: number | null
  next_practice: string
  self_report_only_warning: '本人表示听懂，尚无独立检测' | null
}

export interface ParentAnalysisReport {
  title: string
  approved_items: ParentApprovedItem[]
  encouragement: string
  next_home_steps: string[]
  approved: boolean
}

export interface TeacherAdjustmentItem {
  q_no: string
  action: string
  variation_prompt: string
  self_report_only_warning: string | null
}

export interface TeacherAdjustmentReport {
  title: string
  adjustment_items: TeacherAdjustmentItem[]
  retest_suggestions: RetestTodo[]
}

export interface ExamReviewResponse {
  exam: ExamItem
  student: { id: string; name: string; grade: string; school: string; campus: string }
  subject: string
  score: number | null
  full_score: number
  ocr_mode: 'mock_fallback' | 'llm' | 'manual'
  source_name: string
  questions: ReviewedQuestion[]
  reports: {
    quality_review: QualityReviewReport
    parent_analysis: ParentAnalysisReport
    teacher_adjustment: TeacherAdjustmentReport
  }
  parent_report_approved: boolean
  remediations: RemediationItem[]
  available_reasons: ErrorReason[]
}

/* === F4 家长会报告、阶段成长月报与智能续课/拓科 === */

export type PromiseStatus = 'open' | 'in_progress' | 'done'

export interface PromiseItem {
  id: string
  student_id: string
  meeting_id: string | null
  content: string
  owner: string
  due_on: string
  status: PromiseStatus
  overdue: boolean
  created_at: string
  updated_at: string
}

export interface BriefingEvidence {
  source: string
  source_id: string
  occurred_on: string
  excerpt: string
}

export interface ParentQuestionItem {
  question: string
  reference_answer: string
  evidence_chain: BriefingEvidence[]
}

export interface MeetingBriefing {
  student: { id: string; name: string; grade: string; school: string; campus: string }
  baseline_comparison: string
  recent_performance: {
    lesson_id: string
    subject: string
    occurred_on: string
    topic: string
    attendance: 'absent' | 'present'
    performance: string | null
    homework_assigned: string | null
  }[]
  plan_progress: PlanProgress | null
  exam_changes: {
    scores: { exam_id: string; title: string; exam_date: string; subject: string; score: number; full_score: number | null }[]
    comparability_note: string
    conclusion: string
  }
  habit_changes: string
  communication_history: string[]
  suggestions: string[]
  historical_promises: PromiseItem[]
  predicted_questions: ParentQuestionItem[]
  verification_notes: string[]
}

export interface MeetingExtraction {
  new_parent_needs: string[]
  commitments: { content: string; owner: string; due_on: string }[]
  teaching_adjustments: string[]
  next_followup_date: string | null
}

export interface MeetingRecord {
  id: string
  student_id: string
  meeting_date: string
  date_from: string | null
  date_to: string | null
  briefing: MeetingBriefing | null
  transcript: string | null
  extracted: MeetingExtraction | null
  mode: 'llm' | 'mock_fallback'
  created_by: string
  created_at: string
}

export interface MeetingListResponse {
  student_id: string
  meetings: MeetingRecord[]
  promises: PromiseItem[]
}

export type ParentMeetingGoal = 'routine_care' | 'post_exam_recovery' | 'renewal_prep'
export type ParentSentiment = 'positive' | 'neutral' | 'anxious' | 'risk'

export interface ParentMeetingOptions {
  subjects: string[]
  plans: { id: string; subject: string; title: string; version: number }[]
  today: string
  assessments: {
    id: string; date: string; summary: string; subject: string | null
    selected_by_default: boolean; added_since_last_meeting: boolean
  }[]
  selectable_plans: {
    id: string; title: string; subject: string; status: 'active' | 'completed' | 'terminated' | string
    completed_sessions: number; total_sessions: number; updated_at: string
    adjustment_summary: string
    selected_by_default: boolean; added_since_last_meeting: boolean
  }[]
  summaries: {
    id: string; date: string; topic: string; summary: string; subject: string
    selected_by_default: boolean; added_since_last_meeting: boolean
  }[]
  exams: {
    id: string; date: string; title: string; subject: string; score: number | null; full_score: number | null
    selected_by_default: boolean; added_since_last_meeting: boolean
  }[]
  last_meeting_at: string | null
}

export interface ParentMeetingRecord {
  id: string
  student_id: string
  meeting_date: string
  subject: string
  plan_id: string | null
  meeting_goal: ParentMeetingGoal
  wechat_sync_draft: string
  request: {
    subject: string
    plan_id: string | null
    date_range: 'last_30_days' | 'since_last_meeting' | 'all' | 'custom'
    date_from: string | null
    date_to: string | null
    meeting_goal: ParentMeetingGoal
    internal_note: string
    meeting_date: string
    student_name: string
    student_grade?: string
    selected_assessment_ids?: string[]
    selected_plan_ids?: string[]
    selected_summary_ids?: string[]
    selected_exam_ids?: string[]
  }
  source_summary: {
    exams: { count: number; available: boolean }
    lessons: { count: number; available: boolean }
    plans: { count: number; available: boolean }
    previous_meetings: { count: number; available: boolean }
    consultation: { count: number; available: boolean }
    renewal: { count: number; available: boolean }
    packages: { count: number; available: boolean }
    missing_sources: string[]
    period_start: string
    period_end: string
    subject: string
    plan_title: string | null
    selected_materials?: {
      assessment_count: number
      plan_count: number
      summary_count: number
      exam_count: number
      includes_assessment: boolean
    }
  }
  parent_report: {
    stage_summary: string | null
    progress: string | null
    exam_summary: string | null
    exam_score: number | null
    full_score: number | null
    latest_exam_date: string | null
    lesson_count: number | null
    focus_topics: string[]
    classroom_moments: string[]
    habit_focus: string | null
    completed_sessions: number | null
    planned_sessions: number | null
    total_class_hours: number | null
    attendance_summary?: string | null
    highlights: string[]
    progress_evidence: { date: string | null; title: string; evidence: string; learning_value: string }[]
    topic_mastery: {
      topic: string
      role: '基础必拿分' | '中档核心提分点' | '高分拉分项'
      status: '已稳固' | '下阶段重点突破' | '后续进阶冲刺'
      level: number
      parent_explanation: string
    }[]
    score_interpretation: string | null
    latest_progress: string | null
    baseline_comparison: string | null
    challenge: string | null
    family_actions: string[]
    roadmap: { title: string; detail: string; focus_items: string[]; training_action: string | null; stage_goal: string | null }[]
    prior_review: string | null
    parent_message: string | null
  }
  teacher_brief: {
    strategy_title: string
    strategy: string
    taboo_phrases: string[]
    check_items: string[]
    warning_radar: string[]
    initial_parent_concerns: string[]
    package_overview: string
    renewal_followups: string[]
    translations: { learning_issue: string; parent_facing_phrase: string }[]
    conversation_script: { title: string; dialogue: string; duration_minutes: number | string }[]
    objections: { question: string; response: string }[]
  }
  parent_sentiment: ParentSentiment | null
  parent_feedback: string
  agreed_actions: string
  next_follow_up_date: string | null
  wechat_sync_text: string
  minutes_updated_at: string
  created_by: string
  created_at: string
}

export interface ParentMeetingGenerateInput {
  subject: string
  plan_id: string | null
  date_range: 'last_30_days' | 'since_last_meeting' | 'all' | 'custom'
  date_from?: string | null
  date_to?: string | null
  meeting_goal: ParentMeetingGoal
  internal_note?: string
  meeting_date?: string | null
  selected_assessment_ids: string[]
  selected_plan_ids: string[]
  selected_summary_ids: string[]
  selected_exam_ids: string[]
}

export interface BriefingResult {
  meeting: MeetingRecord
  mode: 'llm' | 'mock_fallback'
  needs_human_confirm: true
}

export interface MeetingNotesResult {
  meeting: MeetingRecord
  mode: 'llm' | 'mock_fallback'
  needs_human_confirm: true
  created_promises: PromiseItem[]
}

export interface MonthlyReportResponse {
  student_id: string
  month: string
  mode: 'llm' | 'mock_fallback'
  created_at: string
  report: {
    title: string
    student: { id: string; name: string; grade: string; school: string; campus: string }
    date_from: string
    date_to: string
    classroom_records: Record<string, unknown>[]
    history_records: EvidenceRecord[]
    completed_content: EvidenceRecord[]
    homework: Record<string, unknown>
    attendance: Record<string, unknown>
    next_month_plan: string[]
    verification_notes: string[]
  }
}

export type RenewalStage =
  | 'normal'
  | 'prepare_results'
  | 'prepare_plan'
  | 'communicate'
  | 'urgent_followup'
  | 'closure_review'

export interface RenewalItem {
  id: string
  student_id: string
  student_name: string
  subjects: string[]
  remaining_lessons: number
  weekly_rate: number
  remaining_weeks: number
  unit: string
  as_of: string
  source: string
  goal_reached: boolean
  stage: RenewalStage
  stage_label: string
  total_lessons?: number | null
  used_lessons?: number | null
  expires_on?: string | null
  external_system?: string | null
  external_id?: string | null
  last_synced_at?: string | null
}

export interface RenewalListResponse {
  today: string
  items: RenewalItem[]
}

export interface RenewalMaterialsResponse {
  student_id: string
  today: string
  packages: RenewalItem[]
  goal_reached: boolean
  outcome_comparison: {
    title: string
    baseline_comparison: string
    exam_comparison: {
      comparability_note: string
      conclusion: string
      scores: { exam_id?: string; title?: string; exam_date?: string; subject?: string; score?: number; full_score?: number }[]
    }
  }
  current_weaknesses: {
    title: string
    note: string
  }
  next_stage_plan: {
    title: string
    plan_reference: string | null
    recommended_lessons: number | null
    recommendations: string[]
    expansion_note: string
  }
  homeroom_reference: {
    title: string
    talking_points: string[]
    options: string[]
  }
  needs_human_confirm: true
}


export interface RateStat {
  completed: number
  total: number
  rate: number | null
}

export interface OpsKPI {
  stage_counts: Record<StudentStatus, number>
  active_count: number
  pending_assessment_count: number
  archived_count: number
  teaching_execution: RateStat
  comparable_assessment_summary: string
  service_completion: RateStat
  attendance_rate?: number | null
  homework_completion_rate?: number | null
  promise_completion: RateStat
  remaining_cycle_distribution: Record<string, number>
  renewal_rate?: number | null
  non_renewal_reasons?: string[]
  renewal_note?: string
}

export interface CampusBreakdown {
  campus: string
  kpis: OpsKPI
}

export interface RiskItem {
  student_id: string
  campus: string
  reason: string
  source_ids: string[]
  taught_count?: number
  failed_check_count?: number
  severity?: string
  rule_reason?: string
}

export interface CampusPromiseItem {
  id: string
  student_id: string
  meeting_id: string
  campus: string
  content: string
  owner: string | null
  due_on: string | null
  status: PromiseStatus
  overdue: boolean
  created_at: string
  updated_at: string
}

export interface ManagementOverview {
  today: string
  campus_scope: string | null
  kpis: OpsKPI
  campus_comparison: CampusBreakdown[]
  churn_risks: RiskItem[]
  churn_review_notice?: string
  service_gaps: RiskItem[]
  cross_subject_hints: RiskItem[]
  global_promises: CampusPromiseItem[]
  teacher_evaluation_notice?: string
}

export interface IntegrationStatus {
  tiers: TierStatus[]
  usage_summary: UsageSummary
  llm_status: {
    configured: boolean
    mode: 'llm' | 'mock_fallback'
    model: string
    base_url_host: string
  }
  export: 'not_integrated'
  reconciliation: 'not_integrated'
  ocr: 'mock_fallback'
  voice: 'not_integrated'
}

/* === 学生档案 4-Tab 重构新增类型（Phase A / B / C） === */

export interface LegacyHabit {
  key: string
  label: string
  options: string[]
}

export interface LegacyPersonalityChoice {
  label: string
  text: string
  type: string
}

export interface LegacyPersonalityQuestion {
  id: number
  title: string
  choices: LegacyPersonalityChoice[]
}

export interface LegacySubjectMeta {
  subjectId: string
  subjectName: string
}

export interface LegacyPoint {
  id: string
  name: string
  keyPoints?: string
  questionType?: string
  difficulty?: string
}

export interface LegacyGradeGroup {
  grade: string
  points: LegacyPoint[]
}

export interface LegacySubjectDetails {
  subjectId: string
  subjectName: string
  gradeGroups: LegacyGradeGroup[]
}

export interface LegacyAssessmentCatalog {
  habits: LegacyHabit[]
  personality: LegacyPersonalityQuestion[]
  mastery: Record<string, JsonValue>[]
  subjects: LegacySubjectMeta[]
  subject?: LegacySubjectDetails | null
}

export interface DiagnosticInput {
  questionnaire?: DimensionMap
  subject_ability?: DimensionMap
  habits_personality?: DimensionMap
  parent_goals?: DimensionMap
}

export interface ReportPreviewImage {
  page: number
  url: string
  width?: number | null
  height?: number | null
}

export interface DiagnosticReportView {
  report_details?: {
    profile: { name?: string; grade?: string; school?: string; core_needs?: string }
    subjects: Array<{ label: string; recent_score?: number | string; usual_score?: number | string; target_score?: number | string; max_score?: number | string; rank?: number | string; trend?: string; knowledge_self_assessment?: Record<string, string> }>
    habits: Record<string, string | null>
    baseline_papers: Array<{ subject?: string; source_name?: string; archived_data?: ArchiveData; analysis_json?: Partial<PaperAnalysisAgentOutput> }>
    score_rates: Array<{ subject: string; recent: number | null; usual: number | null; target: number | null }>
  }
  status?: ReviewStatus | null
  report_json?: DiagnosisAgentOutput | null
  confirmed_at?: string | null
  confirmed_by?: string | null
  pdf_available?: boolean
  pdf_url?: string | null
  pdf_download_url?: string | null
  preview_images?: ReportPreviewImage[]
  template_version?: string | null
  id: string
  student_id: string
  created_at: string
  created_by: string
  mode: string
  subject_labels: string[]
  summary_excerpt: string
  personality_color: string | null
  personality_counts: Record<string, number>
  personality_hint: string
  radar_scores: Record<string, number>
  report_html: string
  html_content?: string
  is_baseline: boolean
  needs_human_confirm?: boolean
}

export interface AdviceResult {
  advice_text: string
  scenario: string
  mode: string
  generated_at: string
}

export type ExamCellStatus = 'not_started' | 'missing_paper' | 'uploaded' | 'analyzed' | 'not_taken'

export interface ExamCell {
  weak_points?: string[]
  difficulty?: number | null
  subject: string
  status: ExamCellStatus
  score: number | null
  full_score: number | null
  has_paper: boolean
  analysis_count: number
  latest_analysis_id: string | null
  latest_report_at: string | null
  note: string
}

export interface ExamMatrixRow {
  exam_id: string
  title: string
  exam_type: string
  exam_date: string
  trigger_month: number | null
  is_core: boolean
  cells: Record<string, ExamCell>
}

export interface ExamTodo {
  exam_id: string
  title: string
  trigger_month: number
  missing_subjects: string[]
  reason: string
}

export interface StudentExamMatrix {
  student_id: string
  today: string
  rows: ExamMatrixRow[]
  pending_todos: ExamTodo[]
}

export interface SubjectRecordInput {
  subject: string
  status: 'missing_paper' | 'uploaded' | 'not_taken'
  score?: number | null
  full_score?: number | null
  note?: string
}

export interface EvidenceRef {
  source_kind: string
  source_id: string
  occurred_on: string
  subject: string
  quote: string
}

export interface PaperAnalysisInput {
  stage?: 'baseline' | 'ongoing'
  images?: string[]
  pdf_base64?: string
  subject: string
  source_name?: string
  paper_text?: string
  wrong_notes?: string
  score?: number | null
  full_score?: number | null
}

export interface PaperAnalysis extends Omit<PaperAnalysisInput, 'stage' | 'images' | 'pdf_base64'> {
  stage?: 'baseline' | 'ongoing' | null
  status?: ReviewStatus | null
  html_url?: string | null
  pdf_available?: boolean
  pdf_url?: string | null
  pdf_download_url?: string | null
  preview_images?: ReportPreviewImage[]
  got_score?: number | null
  total_score?: number | null
  lost_score?: number | null
  report_json?: PaperReport | null
  analysis_json?: PaperAnalysisAgentOutput | null
  confirmed_at?: string | null
  confirmed_by?: string | null
  id: string
  student_id: string
  exam_id: string | null
  created_at: string
  created_by: string
  mode: string
  report_markdown: string
  historical_comparison: {
    markdown: string
    evidence_refs: EvidenceRef[]
  }
  archived_data: {
    subject: string
    grade: string
    exam_type: string
    total_score: number | null
    got_score: number | null
    lost_score?: number | null
    difficulty: number | null
    weak_points: string[]
    summary: string
    advice: string
  }
  evidence_refs: EvidenceRef[]
}

export interface PaperAnalyses {
  items: PaperAnalysis[]
}

export interface PastedSummaryInput {
  subject: string
  lesson_date: string
  raw: string
}

export interface ClassroomAnalysis {
  covered_topics_summary: string
  student_performance: string
  homework_note: string
  risk_signals: string[]
  mode: string
}

export interface StructuredSummary {
  headline: string
  stage_tag: string
  strengths: string[]
  weak_points: string[]
  teaching_advice: string
  source_label: string
}

export interface AISummaryView {
  summary?: StructuredSummary | null
  student_id: string
  source_report_id?: string | null
  source_kind?: string | null
  exists: boolean
  summary_text: string | null
  mode: string | null
  generated_at: string | null
  generated_by: string | null
  source_record_count: number
  current_record_count: number
  new_records_since_generated: number
  is_stale: boolean
}

export interface ScoreOverviewItem {
  subject: string
  baseline_score: number | null
  baseline_full_score: number | null
  latest_score: number | null
  latest_full_score: number | null
  latest_exam_title: string | null
  latest_exam_date: string | null
  latest_score_source?: 'exam' | 'enrollment_paper' | null
  target_score: number | null
  target_full_score: number | null
}

export interface ScoreOverview {
  student_id: string
  comparability_note: string
  items: ScoreOverviewItem[]
}

export interface RenewalSection {
  key: string
  title: string
  content: string
}

export interface RenewalReportView {
  id: string
  student_id: string
  mode: string
  summary_excerpt: string
  sections: RenewalSection[]
  report_markdown: string
  needs_human_confirm: boolean
  created_at: string
  created_by: string
}

export interface RenewalRecordInput {
  record_date: string
  stage: string
  note: string
  outcome: string
}

export interface RenewalRecordView extends RenewalRecordInput {
  id: string
  student_id: string
  created_by: string
  created_at: string
}

export type ReviewStatus = 'draft' | 'confirmed'
export type LessonType = 'trial' | 'regular'

export interface TierStatus {
  configured: boolean
  mode: 'llm' | 'mock_fallback'
  model: string
  base_url_host: string
  tier: 'fast_text' | 'reasoning' | 'vision'
  using_default_fallback: boolean
}

export interface UsageSummary extends UsageMetrics {
  by_agent: Record<string, UsageMetrics>
}

export interface UsageMetrics {
  total_calls: number
  ok_count: number
  fallback_count: number
  unconfigured_count: number
  error_count: number
  avg_latency_ms: number
  total_prompt_tokens: number
  total_completion_tokens: number
}

export type DiagnosisPersonaTag = '基础扎实型' | '潜力待发型' | '波动型' | '待突破型' | '需夯实型'
export type DiagnosisTone = 'green' | 'amber' | 'red' | 'blue'

export interface CoverModule {
  persona_tag: DiagnosisPersonaTag
  report_title: string
  tag_interpretation: string
  data_scope_note: string
  display_subtitle?: string | null
}

export interface SubjectOverviewItem {
  subject: string
  headline: string
  detail: string
}

export interface OverviewModule {
  subject_diagnoses: SubjectOverviewItem[]
  core_problem_title: string
  core_problem_summary: string
}

export interface QuestionTypeRow {
  type_name: string
  count_and_score: string
  ratio_pct: number
  modules_and_features: string
}

export interface PaperSummaryModule {
  paper_title: string
  parsed_note: string
  total_score_label: string
  duration_label: string
  question_count_label: string
  question_breakdown: string
  difficulty_score: number | null
  difficulty_label: string
  ratio_note: string
  discrimination_label: string
  discrimination_note: string
  question_types: QuestionTypeRow[]
}

export interface HabitImpactRow {
  habit: string
  status: string
  tone: DiagnosisTone
  impact: string
}

export interface KnowledgePointsGroup {
  good: string[]
  mid: string[]
  bad: string[]
  not_learned: string[]
  good_note: string
  mid_note: string
  bad_note: string
}

export interface PersonalityCrossRow {
  trait: string
  evidence_items: string[]
  learning_behavior: string
  strength_or_issue: string
}

export interface SubjectDiagnosisItem {
  subject: string
  habits: HabitImpactRow[]
  knowledge_points: KnowledgePointsGroup
  highlight_finding: string
  personality_cross_analysis: PersonalityCrossRow[]
  overall_link: string
}

export interface SubjectDiagnosisModule {
  subjects: SubjectDiagnosisItem[]
}

export interface WeakPointCard {
  question_no?: string | null
  index_label: string
  title: string
  freq_tag: string
  freq_tone: DiagnosisTone
  bias_tag: string
  bias_tone: DiagnosisTone
  tested_content: string
  student_issue: string
  core_attribution: string
}

export interface DeepAnalysisModule {
  section_subtitle: string
  weak_cards: WeakPointCard[]
  bias_summary: string
}

export interface CrossCheckRow {
  dimension: '习惯 ⇄ 知识点' | '知识点 ⇄ 错题' | '习惯 ⇄ 错题'
  finding: string
  status_tag: string
  tone: DiagnosisTone
}

export interface CrossValidationModule {
  cross_checks: CrossCheckRow[]
  bias_note: string
  core_attribution_formula: string
  core_attribution_analysis: string
  correction_path: string
}

export interface StrategyRow {
  plan_type: string
  tone: DiagnosisTone
  timeline: string
  focus_area: string
  current_rate: string
  target_rate: string
  gap_and_difficulty: string
  strategy: string
}

export interface QuadrantItem {
  key: 'gap' | 'efficiency' | 'sprint' | 'management'
  title: string
  subtitle: string
  hit: boolean
  description: string
}

export interface BehaviorCorrectionRow {
  item: string
  action: string
  frequency: string
  expected_effect: string
  three_party_split: string
}

export interface ExpectedOutcomeItem {
  subject: string
  score_shift: string
  path: string
}

export interface ImprovementPlanModule {
  route_subtitle: string
  strategies: StrategyRow[]
  quadrants: QuadrantItem[]
  course_combo_title: string
  course_combo_detail: string
  behavior_corrections: BehaviorCorrectionRow[]
  parent_actions: string[]
  student_actions: string[]
  org_actions: string[]
  expected_outcomes: ExpectedOutcomeItem[]
  confidence_note: string
}

export interface ProfileSnapshot {
  overview_summary: string
  habit_risk_tags: string[]
  baseline_weak_modules: string[]
  communication_style: string
}

export interface DiagnosisAgentOutput {
  module1_cover: CoverModule
  module2_overview: OverviewModule
  module3_paper_summary: PaperSummaryModule | null
  module4_subject_diagnosis: SubjectDiagnosisModule
  module5_deep_analysis: DeepAnalysisModule
  module6_cross_validation: CrossValidationModule
  module7_improvement_plan: ImprovementPlanModule
  profile_snapshot?: ProfileSnapshot | null
  overview_summary?: StructuredSummary | null
  generation_mode?: 'llm' | 'mock_fallback'
}

interface DifficultyRatio { basic: number; middle: number; hard: number }
interface PaperAction { title: string; method: string }
export interface PaperReport {
  paper_kpi: {
    title: string; subject: string; applicable_grade: string; actual_grade: string; exam_type: string
    total_score: number | null; got_score: number | null; lost_score: number | null; score_rate: number | null
    duration_minutes: number | null; question_structure: string; difficulty: number
    discrimination: string; calibration: string; difficulty_ratio: DifficultyRatio
  }
  knowledge_distribution: {
    module_breakdown: Array<{ module: string; score: number; ratio_pct: number }>
    question_types: Array<{ question_type: string; count: number; score: number }>
    difficulty_ratio: DifficultyRatio
    items: Array<{ q_no: string; question_type: string; difficulty: string; module: string; sub_topic: string; kp_name: string; score: number; ratio_pct: number; status: string | null }>
  }
  paper_evaluation: Array<{ dimension: string; content: string }>
  error_focus: Array<{ q_no: string; question_type: string; difficulty: string; kp_name: string; loss_reason: string; missing_prereq: string[] }>
  teaching_suggestions: { top5_points: PaperAction[]; next_3_lessons: PaperAction[]; practice_list: string[] }
  archive_meta: ArchiveData
}

export interface PaperAnalysisAgentOutput {
  uncertainty_notes: string[]
  paper_meta: PaperMeta
  knowledge_distribution: KnowledgeDistribution[]
  overall_review: OverallReview
  focus_items: FocusItem[]
  improvement_priorities: ImprovementPriority[]
  archived_data: ArchiveData
  question_type_rows?: Array<{ type_name: string; count: number; score: number; ratio_pct: number; modules_and_features: string }>
  questions?: Array<{ q_no: string; question_type: string; difficulty: string; module: string; sub_topic: string; kp_name: string; score: number }>
  difficulty_ratio?: Record<string, number>
}

export interface PaperMeta {
  subject: string
  grade: string
  exam_type: string
  total_score: number | null
  duration_minutes: number | null
  question_count: number | null
  question_types?: string[]
  difficulty: number | null
  discrimination: '高' | '中' | '低' | '待核验'
  discrimination_note: string
}

export interface KnowledgeDistribution {
  module: string
  sub_topic: string
  kp_name: string
  score: number | null
  ratio_pct: number | null
  estimated: boolean
}

export interface OverallReview {
  quality: string
  balance: string
  curriculum_fit: string
  grade_fit: string
}

export interface FocusItem {
  q_no: string
  kp_name: string
  loss_reason: string
  missing_prereq: string
  is_wrong_marked: boolean
  tested_content?: string
  core_attribution?: string
}

export interface ImprovementPriority {
  rank: number
  kp_name: string
  fix_method: string
  lesson_plan_slot: string
}

export interface ArchiveData {
  subject: string
  grade: string
  exam_type: string
  total_score: number | null
  got_score?: number | null
  lost_score?: number | null
  difficulty: number | null
  weak_points: string[]
  summary: string
  advice: string
}

export interface FeedbackDraftInput {
  subject: string
  teacher?: string
  topic?: string
  lesson_date?: string
  lesson_type?: 'regular'
  raw_note: string
}

export interface FeedbackDraftView {
  parent_card: ParentCard
  structured_tags: StructuredTags
  lesson_type: 'regular'
  lesson_date: string
  status?: 'draft'
  mode: 'llm' | 'mock_fallback'
}

export interface ParentCard {
  subject: string
  teacher: string
  topic: string
  sections: Section[]
  encourage: string
  plain_text?: string
}

export interface Section {
  h: '本节课内容' | '孩子表现' | '掌握情况' | '下节安排'
  t: string
}

export interface StructuredTags {
  covered_kps: string[]
  mastery_level: 'mastered' | 'partial' | 'weak' | 'unrated'
  highlights: string[]
  stuck_points: string[]
  homework_and_status: string
  next_lesson_focus: string
}

export type TeachingStage =
  | 'reviewed_consolidated'
  | 'first_taught'
  | 'drilled_practiced'
  | 'preview_mentioned'

export type HomeworkStatus =
  | 'reviewed_in_class'
  | 'assigned_pending_review'
  | 'both_reviewed_and_assigned'
  | 'not_mentioned'

export interface LessonParentCardSummary {
  headline: string
  covered_points: string[]
  student_highlights: string[]
  homework_note: string | null
}

export interface LessonTeachingEvent {
  chapter: string
  kp_names: string[]
  teaching_stage: TeachingStage
  evidence_quote: string
}

export interface LessonRiskSignal {
  signal_type: string
  related_chapter: string
  related_kps: string[]
  summary: string
  evidence_quote: string
}

export interface LessonSummaryExtractOutput {
  parent_card: LessonParentCardSummary
  internal_tags: string[]
  teaching_events: LessonTeachingEvent[]
  student_risk_signals: LessonRiskSignal[]
  homework_status: HomeworkStatus
  homework_related_chapters: string[]
  next_planned_chapters: string[]
}

export type StructuredLessonType = 'review_homework' | 'new_content' | 'exam_review' | 'practice'
export type PlanLinkageRelation = 'review_verify' | 'new_taught'
export type MasteryEvidence = { point: string; evidence: string }
export type WeakMastery = { point: string; gap: string; trigger?: string | null }
export type TaughtUnverified = { point: string; note?: string | null }

export interface StructuredLessonSummary {
  meta: {
    extracted_date: string | null
    time_range: string | null
    duration_hours: number | null
    extracted_subject: string | null
    topic_label: string
    lesson_type: StructuredLessonType[]
    meta_conflicts?: string[]
  }
  one_line_summary: string
  plan_linkage: {
    matched_plan_version?: string | null
    matched_items: Array<{
      plan_item_id?: string | null
      plan_id?: string | null
      plan_title?: string | null
      lesson_no?: number | null
      topic: string
      relation: PlanLinkageRelation
      note?: string | null
    }>
  }
  knowledge_mastery: {
    mastered_or_improved: MasteryEvidence[]
    understood_basic: MasteryEvidence[]
    weak_or_unstable: WeakMastery[]
    taught_unverified: TaughtUnverified[]
  }
  learning_signals: {
    focus: 'high' | 'medium' | 'low' | 'unknown'
    comprehension_pace: 'fast' | 'good' | 'slow' | 'unknown'
    homework_execution: 'high' | 'medium' | 'low' | 'unknown'
    habit_risks: string[]
    prerequisite_notes?: string[]
  }
  loop_tracking: {
    previous_homework_status: 'completed_well' | 'partial' | 'not_done' | 'not_mentioned'
    previous_homework_note: string
    assigned_homework: string[]
    next_lesson_checkpoints: string[]
  }
}

export interface LessonSummaryDraftInput {
  raw_text: string
  subject: string
  grade?: string
  lesson_date?: string
  chapter_catalog?: string[] | null
}

export interface LessonSummaryQuoteCheck {
  field_path: string
  quote: string
  matched: boolean
  reason: string
}

export interface LessonSummaryDraftResponse {
  extract: StructuredLessonSummary
  needs_review: boolean
  review_reasons: string[]
  quote_checks: LessonSummaryQuoteCheck[]
  mode: 'llm' | 'mock_fallback'
  subject: string
  grade: string
  lesson_date: string
  chapter_catalog_used: string[]
  input_conflicts?: string[]
  status: 'draft'
}

export interface LessonSummaryConfirmInput {
  raw_text: string
  subject: string
  grade?: string
  lesson_date?: string
  extract: StructuredLessonSummary
  needs_review_acknowledged?: boolean
  topic?: string | null
}

export type ExamAlignmentScoreMode = 'per_question_scores' | 'wrong_ids_only'
export type ExamAlignmentStage = 'reviewed_ok' | 'reviewed_lost' | 'just_taught' | 'not_taught'
type ExamAlignmentStageGroup = 'reviewed' | 'just_taught' | 'not_taught'

export interface ExamAlignmentScoreSummary {
  score_mode: ExamAlignmentScoreMode
  total_score: number
  got_score: number | null
  lost_score: number | null
  reviewed_total: number
  reviewed_got: number | null
  reviewed_lost: number | null
  reviewed_rate: number | null
  reviewed_count: number
  reviewed_wrong_count: number
  just_taught_total: number
  just_taught_got: number | null
  just_taught_lost: number | null
  just_taught_rate: number | null
  just_taught_count: number
  just_taught_wrong_count: number
  not_taught_total: number
  not_taught_got: number | null
  not_taught_lost: number | null
  not_taught_lost_share: number | null
  not_taught_count: number
  not_taught_wrong_count: number
  adjusted_score: number | null
  wrong_ids_summary: Record<string, JsonValue>[]
  difficulty_breakdown: Record<string, JsonValue>[]
  type_breakdown: Record<string, JsonValue>[]
  reconciled_ok: boolean
  audit_note: string
}

export interface ExamAlignmentOutput {
  report_title: string
  parent_lead: string
  takeaways: {
    stage_group: ExamAlignmentStageGroup
    title: string
    stat_label: string
    body: string
    quote_label: string
    quote_text: string
    lesson_id: string | null
  }[]
  alignment_cards: {
    stage_group: ExamAlignmentStageGroup
    date_label: string
    title: string
    score_label: string
    summary: string
    homework_note: string
    question_chips: Record<string, JsonValue>[]
    footnote: string
    lesson_id: string | null
    evidence_quote: string | null
  }[]
  highlighted_lesson_id: string | null
  highlighted_quotes: { lesson_id: string; quote: string; tag: 'ok' | 'jt' | 'nt' | 'hw' }[]
  other_factors: { title: string; description: string }[]
  roadmap: { step_label: string; title: string; gain_label: string; description: string }[]
  parent_closing: string
  staff_wechat_copy: string
  staff_verify_checklist: string[]
  student_name: string
  subject: string
  grade: string
  teacher_name: string
  exam_date: string
  exam_title: string
  lesson_date_range: string
  lesson_count: number
  profile_snapshot_used: ProfileSnapshot | null
  score_summary: ExamAlignmentScoreSummary
  questions: {
    q_no: string
    question_type: string
    difficulty: string
    chapter: string
    kp_name: string
    max_score: number
    got_score: number | null
    lost_score: number | null
    is_wrong: boolean
    stage: ExamAlignmentStage
    lesson_id: string | null
    lesson_date_label: string
    note: string
  }[]
  chapters: {
    chapter: string
    stage_group: ExamAlignmentStageGroup
    stage_label: string
    max_score: number
    got_score: number | null
    lost_score: number | null
    score_rate: number | null
    lesson_refs: string[]
    lesson_hint: string
    question_count: number
    wrong_question_count: number
  }[]
  highlighted_lesson: Record<string, JsonValue> | null
  verified_ok: boolean
  verification_issues: string[]
  generation_mode: 'llm' | 'mock_fallback'
}

export interface ExamAlignmentReportView {
  id: string
  student_id: string
  paper_analysis_id: string | null
  exam_id: string | null
  subject: string
  exam_date: string
  score_mode: ExamAlignmentScoreMode
  result_json: ExamAlignmentOutput
  materials_snapshot?: Record<string, JsonValue>
  advisor_note?: string
  parent_report_text?: string | null
  verified_ok: boolean
  mode: 'llm' | 'mock_fallback'
  created_by: string
  created_at: string
  html_url: string | null
  pdf_available: boolean
  pdf_url: string | null
  pdf_download_url: string | null
  preview_images: Record<string, JsonValue>[]
}

export interface ExamAlignmentGenerateInput {
  subject: string
  exam_date: string
  exam_title?: string
  paper_analysis_id?: string | null
  exam_id?: string | null
  score_mode?: ExamAlignmentScoreMode
  total_score?: number | null
  got_score?: number | null
  wrong_q_nos?: string[]
  questions?: {
    q_no: string
    question_type?: string
    difficulty?: '基础' | '中档' | '压轴'
    chapter: string
    kp_name: string
    max_score: number
    got_score?: number | null
    is_wrong?: boolean
    note?: string
  }[]
  teacher_name?: string
  paper_source?: 'current_exam' | 'custom_upload'
  custom_paper_file_id?: string
  custom_paper_file_ids?: string[]
  custom_paper_name?: string
  custom_score?: number | null
  custom_full_score?: number | null
  selected_materials?: { includePlacementTest: boolean; placementTestId?: string; historyExamIds: string[]; teachingPlanIds: string[]; teachingPlanNodeIds?: string[]; lessonSummaryIds: string[] }
  advisor_note?: string
  wrong_questions_note?: string
  wrongQuestionsNote?: string
}
