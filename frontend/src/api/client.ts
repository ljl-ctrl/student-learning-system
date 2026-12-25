import type {
  AdviceResult,
  AISummaryView,
  ApiErrorBody,
  ArchiveAssessmentInput,
  ArchiveAssessmentResult,
  AssessmentData,
  AssessmentRecord,
  AssessmentsResponse,
  BaselineSnapshot,
  BriefingResult,
  ConsultationInput,
  ConsultationView,
  DemoRole,
  DiagnosticInput,
  DiagnosticReportView,
  DimensionMap,
  DuplicateCheck,
  EnrollmentInput,
  ExamCell,
  ExamAlignmentGenerateInput,
  ExamAlignmentReportView,
  ExamInput,
  ExamItem,
  ExamOverview,
  ExtractedPlan,
  ExamReviewResponse,
  ExamSubmission,
  FeedbackSubmitInput,
  FollowupInput,
  FreeFeedbackInput,
  GeneratedPlanResponse,
  HabitsUpdateResponse,
  IntegrationStatus,
  LearningPlan,
  LegacyAssessmentCatalog,
  Lesson,
  LessonSummaryConfirmInput,
  LessonSummaryDraftInput,
  LessonSummaryDraftResponse,
  ManagementOverview,
  Me,
  MeetingListResponse,
  MeetingRecord,
  MeetingNotesResult,
  MonthlyReportResponse,
  ParentMeetingGenerateInput,
  ParentMeetingOptions,
  ParentMeetingRecord,
  PackageCreateInput,
  PackageInfo,
  PackagePatchInput,
  PaperAnalyses,
  PaperAnalysis,
  PaperAnalysisInput,
  ParentAnalysisReport,
  ParseInput,
  ParseResponse,
  PastedSummaryInput,
  PlanContent,
  PlanView,
  PromiseItem,
  PromiseStatus,
  QuestionInput,
  Receipt,
  RemediationItem,
  RemediationStatus,
  ReminderRuleUpdate,
  RenewalListResponse,
  RenewalMaterialsResponse,
  RenewalRecordInput,
  RenewalRecordView,
  RenewalReportView,
  ReportDraftResponse,
  ScoreOverview,
  StudentDetail,
  StudentExamMatrix,
  StudentExamRemindersResponse,
  StudentList,
  StudentQuickFilter,
  StudentTodo,
  StageChange,
  StudentPatchInput,
  SubjectRecordInput,
  SubmissionStatus,
  TaskList,
  TimelineEvent,
  TimelineResponse,
} from '@/types/api'

export class ApiError extends Error {
  status: number
  code: string
  requestId: string

  constructor(status: number, code: string, message: string, requestId = '') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

import { readGeneration, type GenerationStream } from './generationStream'
import { makeIdempotencyKey } from '@/utils/sourceLinks'

const API_BASE = '/api/v1'
let activeRole: DemoRole = 'homeroom'

export function setApiDemoRole(role: DemoRole) {
  activeRole = role
}

export function getApiDemoRole(): DemoRole {
  return activeRole
}

export function isDemoRoleHeaderEnabled(): boolean {
  return import.meta.env.DEV || import.meta.env.MODE === 'demo' || import.meta.env.VITE_DEMO === 'true'
}

import type {
  ExamPlanMaterial, PlanDeletionImpact, PlanHistory, PlanLifecycle, PlanStatusChange,
  PlanSuggestion, PublishedPlanVersion, TeachingPlan,
} from '@/types/teachingPlan'

interface RequestOptions {
  blob?: boolean
  stream?: GenerationStream
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  query?: Record<string, string | number | undefined>
}

function buildUrl(path: string, query?: Record<string, string | number | undefined>): string {
  const url = new URL(`${API_BASE}${path}`, window.location.origin)
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== '') {
        url.searchParams.set(key, String(value))
      }
    })
  }
  return `${url.pathname}${url.search}`
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: options.stream ? 'text/event-stream' : 'application/json',
    ...options.headers,
  }

  if (isDemoRoleHeaderEnabled()) {
    headers['X-Demo-Role'] = activeRole
  }

  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json'
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      signal: options.stream?.signal,
      headers,
      body: options.body instanceof FormData ? options.body : options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '网络连接失败，请检查连接后重试。')
  }

  if (!response.ok) {
    let payload: Partial<ApiErrorBody> | null = null
    try {
      payload = (await response.json()) as Partial<ApiErrorBody>
    } catch {
      payload = null
    }
    const unavailable = [502, 503, 504].includes(response.status)
    const fallback = unavailable
      ? '服务暂时不可用，请稍后重试。'
      : response.status === 500
        ? '服务器处理请求时出错，请稍后重试。'
        : `请求失败（HTTP ${response.status}）`
    throw new ApiError(
      response.status,
      payload?.code || (unavailable ? 'BACKEND_UNAVAILABLE' : `HTTP_${response.status}`),
      payload?.message || fallback,
      payload?.request_id || '',
    )
  }

  if (options.stream && response.headers.get('content-type')?.includes('text/event-stream')) {
    return readGeneration<T>(response, options.stream)
  }
  if (response.status === 204) {
    return undefined as T
  }
  if (options.method === 'DELETE') {
    // A proxy can return the app shell, and 202 only means the request was queued.
    const body = await response.text()
    if (response.status !== 200 || (body && !response.headers.get('content-type')?.includes('application/json'))) {
      throw new ApiError(response.status, 'DELETE_UNCONFIRMED', '未能确认删除结果，请刷新后核对。')
    }
    let result: Record<string, unknown> | boolean | null = null
    if (body) {
      try {
        result = JSON.parse(body) as Record<string, unknown> | boolean
      } catch {
        throw new ApiError(response.status, 'DELETE_UNCONFIRMED', '未能确认删除结果，请刷新后核对。')
      }
    }
    const detail = result && typeof result === 'object' ? result : null
    if (result === false || detail?.deleted === false || detail?.success === false || detail?.ok === false) {
      throw new ApiError(200, 'DELETE_FAILED', typeof detail?.message === 'string' ? detail.message : '记录未删除，请刷新后重试。')
    }
    return undefined as T
  }
  if (options.blob) return (await response.blob()) as T
  return (await response.json()) as T
}

export const api = {
  deleteStudent(studentId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}`, { method: 'DELETE' })
  },
  deleteStudentRecord(studentId: string, resource: 'plan/versions' | 'exam-alignments' | 'assessments', recordId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/${resource}/${encodeURIComponent(recordId)}`, { method: 'DELETE' })
  },
  deleteStudentSummary(studentId: string, resource: 'ai-summary' | 'consultation/advice') {
    return request<void>(`/students/${encodeURIComponent(studentId)}/${resource}`, { method: 'DELETE' })
  },
  deleteExamSubjectRecord(studentId: string, examId: string, subject: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/subject-record`, {
      method: 'DELETE', query: { subject },
    })
  },
  getMe() {
    return request<Me>('/me')
  },
  getTasks() {
    return request<TaskList>('/tasks')
  },
  getStudents(params: {
    q?: string
    grade?: string
    page?: number
    page_size?: number
    quick_filter?: StudentQuickFilter
    todo?: StudentTodo
    subject?: string
    owner?: string
  } = {}) {
    return request<StudentList>('/students', {
      query: {
        q: params.q,
        grade: params.grade,
        page: params.page ?? 1,
        page_size: params.page_size ?? 20,
        quick_filter: params.quick_filter,
        todo: params.todo,
        subject: params.subject,
        owner: params.owner,
      },
    })
  },
  getStudentDetail(studentId: string) {
    return request<StudentDetail>(`/students/${encodeURIComponent(studentId)}`)
  },
  changeStudentStage(studentId: string, payload: StageChange) {
    return request<StudentDetail>(`/students/${encodeURIComponent(studentId)}/stage`, {
      method: 'POST',
      body: payload,
    })
  },
  updateStudentProfile(studentId: string, payload: StudentPatchInput) {
    return request<StudentDetail>(`/students/${encodeURIComponent(studentId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  addStudentFollowup(studentId: string, payload: FollowupInput, idempotencyKey?: string) {
    return request<TimelineEvent>(`/students/${encodeURIComponent(studentId)}/followups`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('followup') },
      body: payload,
    })
  },
  addStudentFeedback(studentId: string, payload: FreeFeedbackInput, idempotencyKey?: string) {
    return request<TimelineEvent>(`/students/${encodeURIComponent(studentId)}/feedback`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('free-fb') },
      body: payload,
    })
  },
  createStudentPackage(studentId: string, payload: PackageCreateInput, idempotencyKey?: string) {
    return request<PackageInfo>(`/students/${encodeURIComponent(studentId)}/packages`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('pkg') },
      body: payload,
    })
  },
  updatePackage(packageId: string, payload: PackagePatchInput) {
    return request<PackageInfo>(`/packages/${encodeURIComponent(packageId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  deletePackage(packageId: string) {
    return request<void>(`/packages/${encodeURIComponent(packageId)}`, { method: 'DELETE' })
  },
  getStudentRemediations(studentId: string) {
    return request<{ items: RemediationItem[] }>(
      `/students/${encodeURIComponent(studentId)}/remediations`,
    )
  },
  getStudentTimeline(studentId: string, page = 1, pageSize = 50) {
    return request<TimelineResponse>(`/students/${encodeURIComponent(studentId)}/timeline`, {
      query: { page, page_size: pageSize },
    })
  },
  getLesson(lessonId: string) {
    return request<Lesson>(`/lessons/${encodeURIComponent(lessonId)}`)
  },
  parseFeedback(payload: ParseInput) {
    return request<ParseResponse>('/ai/feedback/parse', {
      method: 'POST',
      body: payload,
    })
  },
  submitFeedback(
    lessonId: string,
    studentId: string,
    idempotencyKey: string,
    payload: FeedbackSubmitInput,
  ) {
    return request<Receipt>(
      `/lessons/${encodeURIComponent(lessonId)}/students/${encodeURIComponent(studentId)}/feedback`,
      {
        method: 'POST',
        headers: {
          'Idempotency-Key': idempotencyKey,
        },
        body: payload,
      },
    )
  },
  // F2-A 入学建档、查重与四维测评基线
  checkDuplicate(name = '', phone = '') {
    return request<DuplicateCheck>('/students/check-duplicate', {
      query: { name, phone },
    })
  },
  createStudent(idempotencyKey: string, payload: EnrollmentInput) {
    return request<StudentDetail>('/students', {
      method: 'POST',
      headers: {
        'Idempotency-Key': idempotencyKey,
      },
      body: payload,
    })
  },
  getStudentAssessments(studentId: string) {
    return request<AssessmentsResponse>(`/students/${encodeURIComponent(studentId)}/assessments`)
  },
  saveAssessmentDraft(studentId: string, payload: AssessmentData, supplemental = false) {
    return request<AssessmentRecord>(`/students/${encodeURIComponent(studentId)}/assessments/draft${supplemental ? "?supplemental=true" : ""}`, {
      method: 'PUT',
      body: payload,
    })
  },
  deleteAssessmentDraft(studentId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/assessments/draft`, { method: 'DELETE' })
  },
  generateAssessmentReports(studentId: string, payload?: AssessmentData) {
    return request<ReportDraftResponse>(
      `/students/${encodeURIComponent(studentId)}/assessments/generate-reports`,
      {
        method: 'POST',
        body: payload,
      },
    )
  },
  archiveAssessment(studentId: string, idempotencyKey: string, payload: ArchiveAssessmentInput) {
    return request<ArchiveAssessmentResult>(
      `/students/${encodeURIComponent(studentId)}/assessments/archive`,
      {
        method: 'POST',
        headers: {
          'Idempotency-Key': idempotencyKey,
        },
        body: payload,
      },
    )
  },
  getStudentBaseline(studentId: string) {
    return request<BaselineSnapshot>(`/students/${encodeURIComponent(studentId)}/baseline`)
  },
  updateStudentHabits(studentId: string, habits_personality: DimensionMap) {
    return request<HabitsUpdateResponse>(`/students/${encodeURIComponent(studentId)}/habits`, {
      method: 'PATCH',
      body: { habits_personality },
    })
  },
  // F2-B 顾问谈单视图与个性化教学计划
  getConsultation(studentId: string) {
    return request<ConsultationView>(`/students/${encodeURIComponent(studentId)}/consultation`)
  },
  saveConsultation(studentId: string, payload: ConsultationInput) {
    return request<ConsultationView>(`/students/${encodeURIComponent(studentId)}/consultation`, {
      method: 'PUT',
      body: payload,
    })
  },
  teachingPlans(id: string) {
    return request<PlanHistory>(`/students/${encodeURIComponent(id)}/teaching-plans`)
  },
  extractTeachingPlan(id: string, body: FormData) {
    return request<{plan: TeachingPlan; source_digest: string | null}>(`/students/${encodeURIComponent(id)}/teaching-plans/extract`, { method: 'POST', body })
  },
  confirmTeachingPlan(id: string, body: FormData) {
    return request<PublishedPlanVersion>(`/students/${encodeURIComponent(id)}/teaching-plans/confirm`, { method: 'POST', body })
  },
  updateTeachingPlanStatuses(id: string, planId: string, changes: PlanStatusChange[], changeToken: string) {
    return request<PublishedPlanVersion>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/statuses`, {
      method: 'PATCH', body: { changes, change_token: changeToken },
    })
  },
  updateTeachingPlanLifecycle(id: string, planId: string, status: Exclude<PlanLifecycle, 'terminated'>, changeToken: string) {
    return request<PublishedPlanVersion>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/lifecycle`, {
      method: 'PATCH', body: { plan_status: status, change_token: changeToken },
    })
  },
  terminateTeachingPlan(id: string, planId: string, body: { change_token: string; remove_skipped: boolean; reason: string }) {
    return request<PublishedPlanVersion>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/terminate`, { method: 'POST', body })
  },
  teachingPlanDeletionImpact(id: string, planId: string) {
    return request<PlanDeletionImpact>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/deletion-impact`)
  },
  deleteTeachingPlan(id: string, planId: string, changeToken: string, acknowledged: boolean) {
    return request<void>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}`, {
      method: 'DELETE', query: { change_token: changeToken, acknowledged: String(acknowledged) },
    })
  },
  deleteTeachingPlanRevision(id: string, planId: string, revisionId: string) {
    return request<void>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/revisions/${encodeURIComponent(revisionId)}`, {
      method: 'DELETE',
    })
  },
  teachingSource(id: string, planId: string) {
    return request<Blob>(`/students/${encodeURIComponent(id)}/teaching-plans/${encodeURIComponent(planId)}/source`, { blob: true })
  },
  planCandidates(id: string, summaryId: string) {
    return request<PlanSuggestion>(`/students/${encodeURIComponent(id)}/lesson-summaries/${encodeURIComponent(summaryId)}/plan/suggestions`)
  },
  syncTeachingPlan(id: string, summaryId: string, body: unknown) {
    return request<{version: number; warnings: string[]}>(`/students/${encodeURIComponent(id)}/lesson-summaries/${encodeURIComponent(summaryId)}/plan/sync`, { method: 'POST', body })
  },
  getStudentPlan(studentId: string) {
    return request<PlanView>(`/students/${encodeURIComponent(studentId)}/plan`)
  },
  extractPlan(studentId: string, subject: string, text: string) {
    return request<ExtractedPlan>(`/students/${encodeURIComponent(studentId)}/plan/extract`, {
      method: 'POST', body: { subject, text },
    })
  },
  generatePlanDraft(studentId: string, subject = '数学') {
    return request<GeneratedPlanResponse>(
      `/students/${encodeURIComponent(studentId)}/plan/generate-draft`,
      { method: 'POST', body: { subject } },
    )
  },
  savePlanDraft(studentId: string, payload: PlanContent) {
    return request<LearningPlan>(`/students/${encodeURIComponent(studentId)}/plan/draft`, {
      method: 'PUT',
      body: payload,
    })
  },
  confirmPlan(studentId: string, idempotencyKey: string, adjustment_reason?: string | null) {
    return request<LearningPlan>(`/students/${encodeURIComponent(studentId)}/plan/confirm`, {
      method: 'POST',
      headers: {
        'Idempotency-Key': idempotencyKey,
      },
      body: { adjustment_reason: adjustment_reason ?? null },
    })
  },
  getExamsOverview() {
    return request<ExamOverview>('/exams')
  },
  createExam(payload: ExamInput, idempotencyKey?: string) {
    return request<ExamItem>('/exams', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('exam') },
      body: payload,
    })
  },
  updateExam(examId: string, payload: Partial<ExamInput>) {
    return request<ExamItem>(`/exams/${encodeURIComponent(examId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  updateReminderRules(rules: ReminderRuleUpdate[]) {
    return request<{ items: ReminderRuleUpdate[] }>('/exams/reminder-rules', {
      method: 'PUT',
      body: { rules },
    })
  },
  updateExamSubmission(
    examId: string,
    studentId: string,
    subject: string,
    payload: { status: SubmissionStatus; score?: number | null; full_score?: number | null; note?: string },
  ) {
    return request<ExamSubmission>(
      `/exams/${encodeURIComponent(examId)}/submissions/${encodeURIComponent(studentId)}/${encodeURIComponent(subject)}`,
      {
        method: 'PUT',
        body: payload,
      },
    )
  },
  getStudentExamReminders(studentId: string) {
    return request<StudentExamRemindersResponse>(
      `/students/${encodeURIComponent(studentId)}/exam-reminders`,
    )
  },
  // F3-B 试卷导入、历史教学对比与错题复测闭环
  getExamReview(studentId: string, examId: string, subject = '数学') {
    return request<ExamReviewResponse>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}`,
      { query: { subject } },
    )
  },
  importExamPaper(
    studentId: string,
    examId: string,
    payload: { subject?: string; source_name: string; score?: number | null; full_score?: number },
    idempotencyKey?: string,
  ) {
    return request<{ source_name: string; questions: QuestionInput[] }>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/import`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('ocr') },
        body: payload,
      },
    )
  },
  updateExamQuestions(
    studentId: string,
    examId: string,
    payload: { subject?: string; score?: number | null; full_score?: number | null; questions: QuestionInput[] },
  ) {
    return request<ExamReviewResponse>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/questions`,
      { method: 'PUT', body: payload },
    )
  },
  approveParentExamReport(studentId: string, examId: string, subject = '数学', idempotencyKey?: string) {
    return request<ParentAnalysisReport>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/approve-parent-report`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('approve') },
        body: { subject },
      },
    )
  },
  assignRemediation(
    studentId: string,
    examId: string,
    payload: { subject?: string; q_no: string; assigned_teacher: string; schedule_days?: number[] },
    idempotencyKey?: string,
  ) {
    return request<RemediationItem>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/remediations`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('rem') },
        body: payload,
      },
    )
  },
  updateRemediation(
    remediationId: string,
    payload: { status?: RemediationStatus | null; variation_note?: string | null },
  ) {
    return request<RemediationItem>(`/remediations/${encodeURIComponent(remediationId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  // F4 家长会报告、阶段成长月报与智能续课/拓科
  getStudentMeetings(studentId: string) {
    return request<MeetingListResponse>(`/students/${encodeURIComponent(studentId)}/meetings`)
  },
  getParentMeetingOptions(studentId: string, subject?: string) {
    const params = subject ? `?subject=${encodeURIComponent(subject)}` : ''
    return request<ParentMeetingOptions>(`/students/${encodeURIComponent(studentId)}/parent-meetings/options${params}`)
  },
  getParentMeetingReports(studentId: string) {
    return request<ParentMeetingRecord[]>(`/students/${encodeURIComponent(studentId)}/parent-meetings`)
  },
  generateParentMeetingReport(studentId: string, body: ParentMeetingGenerateInput, idempotencyKey?: string) {
    return request<{ report: ParentMeetingRecord; mode: 'llm' | 'mock_fallback' }>(
      `/students/${encodeURIComponent(studentId)}/parent-meetings`,
      { method: 'POST', headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('parent-meeting') }, body },
    )
  },
  saveParentMeetingMinutes(
    studentId: string,
    reportId: string,
    body: Partial<Pick<ParentMeetingRecord, 'parent_sentiment' | 'parent_feedback' | 'agreed_actions' | 'next_follow_up_date' | 'wechat_sync_text'>> & { expected_updated_at: string },
  ) {
    return request<ParentMeetingRecord>(
      `/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}/minutes`,
      { method: 'PUT', body },
    )
  },
  getParentMeetingHtml(studentId: string, reportId: string, variant: 'parent' | 'teacher' = 'parent') {
    const headers: Record<string, string> = {}
    if (isDemoRoleHeaderEnabled()) headers['X-Demo-Role'] = activeRole
    return fetch(
      `${API_BASE}/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}/html?variant=${variant}`,
      { headers },
    ).then(async (res) => {
      if (!res.ok) throw new ApiError(res.status, 'HTML_LOAD_FAILED', '读取报告 HTML 失败')
      return res.text()
    })
  },
  getParentMeetingHtmlUrl(studentId: string, reportId: string, variant: 'parent' | 'teacher' = 'parent') {
    return `${API_BASE}/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}/html?variant=${variant}`
  },
  getParentMeetingPdfUrl(studentId: string, reportId: string, variant: 'parent' | 'teacher' = 'parent') {
    return `${API_BASE}/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}/pdf?variant=${variant}`
  },
  deleteParentMeetingReport(studentId: string, reportId: string) {
    return request<void>(
      `/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}`,
      { method: 'DELETE' },
    )
  },
  generateParentMeetingWechatDraft(studentId: string, reportId: string, agreedActions = '', parentFeedback = '') {
    return request<{ text: string }>(
      `/students/${encodeURIComponent(studentId)}/parent-meetings/${encodeURIComponent(reportId)}/wechat-draft`,
      { method: 'POST', body: { parent_feedback: parentFeedback, agreed_actions: agreedActions } },
    )
  },
  deleteMeeting(studentId: string, meetingId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/meetings/${encodeURIComponent(meetingId)}`, { method: 'DELETE' })
  },
  saveMeetingMemory(studentId: string, meeting: MeetingRecord, transcript: string) {
    return request<MeetingRecord>(
      `/students/${encodeURIComponent(studentId)}/meetings/${encodeURIComponent(meeting.id)}/memory`,
      { method: 'PUT', body: { transcript, previous_transcript: meeting.transcript } },
    )
  },
  generateMeetingBriefing(
    studentId: string,
    payload: { meeting_date?: string | null; date_from?: string | null; date_to?: string | null } = {},
    idempotencyKey?: string,
  ) {
    return request<BriefingResult>(`/students/${encodeURIComponent(studentId)}/meetings/briefing`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('briefing') },
      body: payload,
    })
  },
  submitMeetingNotes(
    studentId: string,
    payload: { transcript: string; meeting_date?: string | null; meeting_id?: string | null },
    idempotencyKey?: string,
  ) {
    return request<MeetingNotesResult>(`/students/${encodeURIComponent(studentId)}/meetings/notes`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('mtg-notes') },
      body: payload,
    })
  },
  updatePromiseStatus(promiseId: string, status: PromiseStatus) {
    return request<PromiseItem>(`/promises/${encodeURIComponent(promiseId)}`, {
      method: 'PATCH',
      body: { status },
    })
  },
  updatePromise(
    promiseId: string,
    payload: { status?: PromiseStatus; owner?: string | null; due_on?: string | null },
  ) {
    return request<PromiseItem>(`/promises/${encodeURIComponent(promiseId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  getMonthlyReport(studentId: string, month: string) {
    return request<MonthlyReportResponse>(
      `/students/${encodeURIComponent(studentId)}/monthly-report`,
      { query: { month } },
    )
  },
  getRenewals() {
    return request<RenewalListResponse>('/renewals')
  },
  getRenewalMaterials(studentId: string) {
    return request<RenewalMaterialsResponse>(`/renewals/${encodeURIComponent(studentId)}/materials`)
  },
  getManagementOverview() {
    return request<ManagementOverview>('/management/overview')
  },
  getIntegrationsStatus() {
    return request<IntegrationStatus>('/integrations/status')
  },
  // === 学生档案 4-Tab 重构新增接口（Phase A / B / C） ===
  getLegacyAssessmentCatalog(subjectId?: string) {
    return request<LegacyAssessmentCatalog>('/catalog/legacy-assessment', {
      query: subjectId ? { subject_id: subjectId } : undefined,
    })
  },
  generateDiagnosticReport(
    studentId: string,
    payload?: DiagnosticInput,
    idempotencyKey?: string,
  ) {
    return request<DiagnosticReportView>(
      `/students/${encodeURIComponent(studentId)}/assessments/diagnostic-report`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('diag') },
        body: payload ?? {},
      },
    )
  },
  getDiagnosticReports(studentId: string) {
    return request<DiagnosticReportView[]>(
      `/students/${encodeURIComponent(studentId)}/assessments/diagnostic-reports`,
    )
  },
  getDiagnosticReport(studentId: string, reportId: string) {
    return request<DiagnosticReportView>(
      `/students/${encodeURIComponent(studentId)}/assessments/diagnostic-reports/${encodeURIComponent(reportId)}`,
    )
  },

  deleteDiagnosticReport(studentId: string, reportId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/assessments/diagnostic-reports/${encodeURIComponent(reportId)}`, { method: 'DELETE' })
  },
  extractBaselinePaper(studentId: string, payload: PaperAnalysisInput, stream?: GenerationStream) {
    return request<PaperAnalysis>(`/students/${encodeURIComponent(studentId)}/assessments/paper-analysis`, { method: 'POST', stream, body: { ...payload, stage: 'baseline' } })
  },
  getBaselinePaperAnalyses(studentId: string) {
    return request<PaperAnalyses>(`/students/${encodeURIComponent(studentId)}/assessments/paper-analyses`)
  },
  deleteBaselinePaperAnalysis(studentId: string, analysisId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/assessments/paper-analyses/${encodeURIComponent(analysisId)}`, { method: 'DELETE' })
  },
  confirmPaperAnalysis(studentId: string, examId: string, analysisId: string) {
    return request<PaperAnalysis>(`/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/paper-analyses/${encodeURIComponent(analysisId)}/confirm`, { method: 'POST' })
  },
  generateLessonSummaryDraft(studentId: string, payload: LessonSummaryDraftInput) {
    return request<LessonSummaryDraftResponse>(`/students/${encodeURIComponent(studentId)}/lesson-summaries/draft`, { method: 'POST', body: payload })
  },
  confirmLessonSummary(studentId: string, payload: LessonSummaryConfirmInput, idempotencyKey: string) {
    return request<TimelineEvent & { completed_plan_items: number }>(`/students/${encodeURIComponent(studentId)}/lesson-summaries/confirm`, {
      method: 'POST', body: payload, headers: { 'Idempotency-Key': idempotencyKey },
    })
  },
  reviseLessonSummary(studentId: string, event: TimelineEvent, correctMetadata: boolean) {
    return request<TimelineEvent>(`/students/${encodeURIComponent(studentId)}/lesson-summaries/${encodeURIComponent(event.source_id)}`, {
      method: 'PATCH', body: { expected_revision: event.revision, correct_metadata: correctMetadata },
    })
  },
  deleteLessonSummary(studentId: string, eventId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/lesson-summaries/${encodeURIComponent(eventId)}`, { method: 'DELETE' })
  },
  generateExamAlignment(studentId: string, payload: ExamAlignmentGenerateInput) {
    return request<ExamAlignmentReportView>(`/students/${encodeURIComponent(studentId)}/exam-alignments/generate`, { method: 'POST', body: payload })
  },
  getExamAlignmentMaterials(studentId: string, examId: string, subject: string) {
    return request<{placement_tests: Record<string, any>[]; history_exams: Record<string, any>[]; lesson_summaries: Record<string, any>[]; teaching_plans: ExamPlanMaterial[]; exam_date: string}>(`/students/${encodeURIComponent(studentId)}/exam-alignments/materials`, { query: { exam_id: examId, subject } })
  },
  uploadExamAlignmentPaper(studentId: string, file: File) {
    const body = new FormData()
    body.append('file', file)
    return request<{id: string; filename: string; size: number}>(`/students/${encodeURIComponent(studentId)}/exam-alignments/uploads`, { method: 'POST', body })
  },
  saveExamAlignmentParentText(studentId: string, alignmentId: string, text: string) {
    return request<ExamAlignmentReportView>(`/students/${encodeURIComponent(studentId)}/exam-alignments/${encodeURIComponent(alignmentId)}/parent-text`, { method: 'PUT', body: { text } })
  },
  getExamAlignments(studentId: string, subject?: string) {
    return request<ExamAlignmentReportView[]>(`/students/${encodeURIComponent(studentId)}/exam-alignments`, { query: { subject } })
  },
  getExamAlignment(studentId: string, alignmentId: string) {
    return request<ExamAlignmentReportView>(`/students/${encodeURIComponent(studentId)}/exam-alignments/${encodeURIComponent(alignmentId)}`)
  },
  generateConsultationAdvice(studentId: string, followupNote = '') {
    return request<AdviceResult>(
      `/students/${encodeURIComponent(studentId)}/consultation/advice`,
      {
        method: 'POST',
        body: { followup_note: followupNote },
      },
    )
  },
  getStudentExamMatrix(studentId: string) {
    return request<StudentExamMatrix>(
      `/students/${encodeURIComponent(studentId)}/exam-matrix`,
    )
  },
  updateExamSubjectRecord(studentId: string, examId: string, payload: SubjectRecordInput) {
    return request<ExamCell>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/subject-record`,
      { method: 'PUT', body: payload },
    )
  },
  createPaperAnalysis(
    studentId: string,
    examId: string,
    payload: PaperAnalysisInput,
    idempotencyKey?: string,
    stream?: GenerationStream,
  ) {
    return request<PaperAnalysis>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/paper-analysis`,
      {
        method: 'POST',
        stream,
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('paper-ai') },
        body: payload,
      },
    )
  },
  getPaperAnalyses(studentId: string, examId: string, subject?: string) {
    return request<PaperAnalyses>(
      `/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/paper-analyses`,
      { query: subject ? { subject } : undefined },
    )
  },
  deletePaperAnalysis(studentId: string, examId: string, analysisId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}/paper-analyses/${encodeURIComponent(analysisId)}`, { method: 'DELETE' })
  },
  deleteTimelineEvent(studentId: string, eventId: string) {
    return request<void>(`/students/${encodeURIComponent(studentId)}/timeline/${encodeURIComponent(eventId)}`, { method: 'DELETE' })
  },
  pasteClassroomSummary(studentId: string, payload: PastedSummaryInput, idempotencyKey?: string) {
    return request<TimelineEvent>(
      `/students/${encodeURIComponent(studentId)}/feedback`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('summary') },
        body: payload,
      },
    )
  },
  getAiSummary(studentId: string) {
    return request<AISummaryView>(`/students/${encodeURIComponent(studentId)}/ai-summary`)
  },
  generateAiSummary(studentId: string) {
    return request<AISummaryView>(`/students/${encodeURIComponent(studentId)}/ai-summary`, {
      method: 'POST',
    })
  },
  getScoreOverview(studentId: string) {
    return request<ScoreOverview>(`/students/${encodeURIComponent(studentId)}/score-overview`)
  },
  generateRenewalReport(studentId: string, idempotencyKey?: string) {
    return request<RenewalReportView>(
      `/renewals/${encodeURIComponent(studentId)}/report`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('renewal-rep') },
      },
    )
  },
  getRenewalReports(studentId: string) {
    return request<RenewalReportView[]>(`/renewals/${encodeURIComponent(studentId)}/reports`)
  },
  deleteRenewalReport(studentId: string, reportId: string) {
    return request<void>(`/renewals/${encodeURIComponent(studentId)}/reports/${encodeURIComponent(reportId)}`, { method: 'DELETE' })
  },
  getRenewalRecords(studentId: string) {
    return request<RenewalRecordView[]>(`/renewals/${encodeURIComponent(studentId)}/records`)
  },
  deleteRenewalRecord(studentId: string, recordId: string) {
    return request<void>(`/renewals/${encodeURIComponent(studentId)}/records/${encodeURIComponent(recordId)}`, { method: 'DELETE' })
  },
  createRenewalRecord(
    studentId: string,
    payload: RenewalRecordInput,
    idempotencyKey?: string,
  ) {
    return request<RenewalRecordView>(
      `/renewals/${encodeURIComponent(studentId)}/records`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey ?? makeIdempotencyKey('renewal-rec') },
        body: payload,
      },
    )
  },
}
