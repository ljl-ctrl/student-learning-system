<script setup lang="ts">
import AiErrorModal from '@/components/student/AiErrorModal.vue'
import LessonSummaryCard from '@/components/student/LessonSummaryCard.vue'
import TeachingPlanPanel from '@/components/student/TeachingPlanPanel.vue'
import type { PlanHistory } from '@/types/teachingPlan'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  CircleHelp,
  Download,
  CalendarDays,
  ChevronDown,
  ClipboardCheck,
  Edit3,
  Eye,
  FileText,
  Upload,
  MessageSquarePlus,
  MessageSquareText,
  Package,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
} from 'lucide-vue-next'
import StudentStageSelect from '@/components/student/StudentStageSelect.vue'
import ConsultationAdvicePanel from '@/components/student/ConsultationAdvicePanel.vue'
import AssessmentLegacyDrawer from '@/components/student/AssessmentLegacyDrawer.vue'
import ExamFormModal from '@/components/student/ExamFormModal.vue'
import PaperAnalysisDrawer from '@/components/student/PaperAnalysisDrawer.vue'
import FeedbackCard from '@/components/student/FeedbackCard.vue'
import DiagnosticResult from '@/components/student/DiagnosticResult.vue'
import DiagnosticPdfPreview from '@/components/student/DiagnosticPdfPreview.vue'
import AppModal from '@/components/ui/AppModal.vue'
import ReportPreviewModal from '@/components/student/ReportPreviewModal.vue'
import StudentEditProfileDrawer from '@/components/student/StudentEditProfileDrawer.vue'
import StudentRecordDrawer, { type RecordMode } from '@/components/student/StudentRecordDrawer.vue'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { useRecordDeletion } from '@/components/student/useRecordDeletion'
import { api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  AISummaryView,
  ConsultationView,
  DiagnosticReportView,
  EvidenceRef,
  ExamCell,
  ExamMatrixRow,
  MeetingRecord,
  ParentMeetingRecord,
  PackageInfo,
  RenewalRecordView,
  RenewalReportView,
  ScoreOverview,
  StudentDetail,
  StudentExamMatrix,
  Task,
  TimelineEvent,
  LessonSummaryDraftResponse,
} from '@/types/api'
import {
  formatDateTime,
  formatShortDate,
} from '@/utils/feedback'
import {
  EXAM_CELL_STATUS_LABEL,
  formatPackageSource,
  RENEWAL_OUTCOME_DONE,
  RENEWAL_OUTCOME_OPTIONS,
  RENEWAL_RECORD_STAGE_OPTIONS,
  RENEWAL_STAGE_LABEL,
  TASK_KIND_LABEL,
  TIMELINE_KIND_LABEL,
} from '@/utils/labels'
import {
  canAccessMeetings,
  canAddFollowup,
  canCreateFeedback,
  canEditStudentProfile,
  canManagePackages,
} from '@/utils/permissions'
import { makeIdempotencyKey } from '@/utils/sourceLinks'
import { studentQuickFilter } from '@/utils/studentFilters'

type ProfileTab = 'overview' | 'enrollment' | 'learning' | 'renewal'
type LearningSub = 'all' | 'plan' | 'summary' | 'exams' | 'comm'

const VALID_TABS: ProfileTab[] = ['overview', 'enrollment', 'learning', 'renewal']
const LEARNING_SUB_TABS: { key: LearningSub; label: string }[] = [
  { key: 'all', label: '全部记录' },
  { key: 'plan', label: '教学计划' },
  { key: 'summary', label: '课堂总结' },
  { key: 'exams', label: '考试与试卷' },
  { key: 'comm', label: '家长会' },
]
const aiFailure = shallowRef<{ message: string; retry: () => unknown } | null>(null)

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const studentId = computed(() => String(route.params.id || ''))
const profilePath = computed(() => `/students/${encodeURIComponent(studentId.value)}`)

// Core data
const detail = ref<StudentDetail | null>(null)
const timeline = ref<TimelineEvent[]>([])
const aiSummary = ref<AISummaryView | null>(null)
const summaryUnavailable = ref(false)
const legacySummaryExpanded = ref(false)
const legacySummaryHtml = computed(() => DOMPurify.sanitize(marked.parse(aiSummary.value?.summary_text || '', { async: false })))
const canGenerateSummary = computed(() => !!(
  latestDiagnostic.value || detail.value?.assessment_status === 'completed' || aiSummary.value?.exists
  || timeline.value.some(event => ['feedback', 'followup', 'communication'].includes(event.kind))
  || scoreOverview.value?.items.some(item => item.latest_score != null)
))
function beginAssessment() {
  selectTab('enrollment')
  legacyAssessOpen.value = true
}
const scoreOverview = ref<ScoreOverview | null>(null)
const examMatrix = ref<StudentExamMatrix | null>(null)
const diagnosticReports = ref<DiagnosticReportView[]>([])
const consultation = ref<ConsultationView | null>(null)
const history = ref<PlanHistory>()
const planError = ref('')
const summaryComposerOpen = ref(false)
let historySeq = 0
function friendlyPlanError(_err: unknown): string {
  return '教学计划加载失败，请稍后重试'
}
async function refreshPlans() {
  const seq = ++historySeq
  try {
    const result = await api.teachingPlans(studentId.value)
    if (seq !== historySeq) return
    history.value = result
    planError.value = ''
  } catch (err) {
    if (seq === historySeq) planError.value = friendlyPlanError(err)
  }
}
async function refreshPlanReferences() {
  const id = studentId.value
  try {
    const result = await api.getStudentTimeline(id, 1, 50)
    if (id === studentId.value) timeline.value = result.items
  } catch {
    if (id === studentId.value) toast.warning('课堂总结关联刷新失败，请重新打开学生档案。')
  }
}
const meetings = ref<MeetingRecord[]>([])
const parentMeetingReports = ref<ParentMeetingRecord[]>([])
const meetingsUnavailable = ref(false)
const renewalReports = ref<RenewalReportView[]>([])
const renewalRecords = ref<RenewalRecordView[]>([])

const loading = ref(true)
const error = ref<string | null>(null)
let loadSeq = 0

// Navigation & UI state
const activeTab = ref<ProfileTab>('overview')
const learningSub = ref<LearningSub>('all')
const subjectFilter = ref('')

// Drawers & modals
const addMenuRef = ref<HTMLDetailsElement | null>(null)
const editProfileOpen = ref(false)
const recordDrawerOpen = ref(false)
const recordMode = ref<RecordMode>('followup')
const editingPackage = ref<PackageInfo | null>(null)
const legacyAssessOpen = ref(false)
const paperDrawerOpen = ref(false)
const examFormOpen = ref(false)
const paperMode = ref<'analysis' | 'alignment'>('analysis')
const examSubject = ref('')
const activeExamRow = ref<ExamMatrixRow | null>(null)
const activeExamCell = ref<ExamCell | null>(null)
const evidenceDrawerOpen = ref(false)
const activeEvent = ref<TimelineEvent | null>(null)

const reportModal = reactive({
  open: false,
  title: '',
  subtitle: '',
  mode: '' as string | null,
  htmlContent: null as string | null,
  markdownContent: null as string | null,
  sections: null as RenewalReportView['sections'] | null,
  evidenceRefs: null as EvidenceRef[] | null,
})

// Actions busy flags
const generatingSummary = ref(false)
const generatingAdvice = ref(false)
const pastingSummary = ref(false)
const pendingSummary = shallowRef<{ result: LessonSummaryDraftResponse; key: string } | null>(null)
const summaryRevision = shallowRef<{ id: string; action: 'restructure' | 'correct' } | null>(null)
const diagnosticPreview = ref<DiagnosticReportView | null>(null)
const { deleting, remove } = useRecordDeletion(() => studentId.value)
const generatingRenewalReport = ref(false)
const savingRenewalRecord = ref(false)

// Inline forms
const adviceNote = ref('')
const pasteForm = reactive({
  subject: '',
  lessonDate: '',
  raw: '',
})
watch(() => [pasteForm.subject, pasteForm.lessonDate, pasteForm.raw], () => { pendingSummary.value = null }, { flush: 'sync' })
const renewalForm = reactive({
  recordDate: '',
  stage: '续课沟通',
  outcome: '跟进中',
  note: '',
})

const canEditProfile = computed(() => canEditStudentProfile(session.role))
const canLogFollowup = computed(() => canAddFollowup(session.role))
const canLogFeedback = computed(() => canCreateFeedback(session.role))
const canEditPkg = computed(() => canManagePackages(session.role))
const canMeet = computed(() => canAccessMeetings(session.role))
const campusLocked = computed(() =>
  session.role === 'campus_manager' && session.me?.campus ? session.me.campus : null,
)
const showPackages = computed(
  () => session.canReadPackages || (detail.value !== null && detail.value.packages !== null),
)

const subjectOptions = computed(() => {
  const set = new Set<string>(detail.value?.subjects ?? [])
  for (const exam of detail.value?.exams ?? []) set.add(exam.subject)
  for (const row of examMatrix.value?.rows ?? []) {
    for (const key of Object.keys(row.cells ?? {})) set.add(key)
  }
  for (const e of timeline.value) {
    if (e.subject) set.add(e.subject)
  }
  if (!set.size) {
    set.add('数学')
    set.add('物理')
    set.add('英语')
  }
  if (pasteForm.subject) set.add(pasteForm.subject)
  return Array.from(set)
})

const matrixSubjects = computed(() => {
  const set = new Set<string>(detail.value?.subjects ?? [])
  for (const exam of detail.value?.exams ?? []) set.add(exam.subject)
  for (const row of examMatrix.value?.rows ?? []) {
    for (const key of Object.keys(row.cells ?? {})) set.add(key)
  }
  return Array.from(set)
})

const sortedReports = computed(() => {
  return [...new Map(diagnosticReports.value.map(r => [r.id, r])).values()]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
})
const latestDiagnostic = computed(() => sortedReports.value[0])
const pdfPreview = ref<DiagnosticReportView | null>(null)
function downloadUrl(report: DiagnosticReportView) {
  return report.pdf_download_url || '/api/v1/students/' + encodeURIComponent(report.student_id)
    + '/assessments/diagnostic-reports/' + encodeURIComponent(report.id) + '/pdf?download=1'
}
function previewReport(report: DiagnosticReportView) {
  if (report.html_content || report.report_html || (!report.preview_images?.length && isV3ReportJson(report.report_json))) {
    openDiagnosticPreview(report)
  } else pdfPreview.value = report
}

async function deleteDiagnostic(report: DiagnosticReportView) {
  const label = report.created_at.slice(0, 10) + ' ' + report.subject_labels.join('、') + '入学测评'
  if (!await remove(report.id, label, id => api.deleteDiagnosticReport(id, report.id))) return
  diagnosticReports.value = diagnosticReports.value.filter(item => item.id !== report.id)
  if (pdfPreview.value?.id === report.id) pdfPreview.value = null
  if (diagnosticPreview.value?.id === report.id) {
    diagnosticPreview.value = null
    reportModal.open = false
  }
  if (aiSummary.value?.source_report_id === report.id) aiSummary.value = null
  timeline.value = timeline.value.filter(item => item.kind !== 'assessment' || item.source_id !== report.id)
  await loadStudent(true)
}

async function deleteTimelineEvent(event: TimelineEvent) {
  const label = event.occurred_at.slice(0, 10) + ' ' + (TIMELINE_KIND_LABEL[event.kind] ?? '学习记录')
  const deleteEvent = event.kind === 'feedback' ? api.deleteLessonSummary : api.deleteTimelineEvent
  if (!await remove(event.source_id, label, id => deleteEvent(id, event.source_id))) return
  timeline.value = timeline.value.filter(item => item.kind !== event.kind || item.source_id !== event.source_id)
  if (activeEvent.value?.source_id === event.source_id && activeEvent.value.kind === event.kind) {
    activeEvent.value = null
    evidenceDrawerOpen.value = false
  }
  if (event.kind === 'feedback') void refreshPlans()
}

async function deleteMeetingRecord(meeting: MeetingRecord) {
  if (await remove(meeting.id, meeting.meeting_date + ' 家长会记录', id => api.deleteMeeting(id, meeting.id))) {
    meetings.value = meetings.value.filter(item => item.id !== meeting.id)
  }
}

async function deleteRenewalRecord(record: RenewalRecordView) {
  if (await remove(record.id, record.record_date + ' 续课跟进', id => api.deleteRenewalRecord(id, record.id))) {
    renewalRecords.value = renewalRecords.value.filter(item => item.id !== record.id)
  }
}

async function deleteRenewalReport(report: RenewalReportView) {
  if (await remove(report.id, '这份续课分析报告', id => api.deleteRenewalReport(id, report.id))) {
    renewalReports.value = renewalReports.value.filter(item => item.id !== report.id)
    if (reportModal.sections === report.sections) reportModal.open = false
  }
}

async function deletePackageRecord(pkg: PackageInfo) {
  if (await remove(pkg.id, pkg.subjects.join('、') + '课包', () => api.deletePackage(pkg.id))) {
    if (detail.value?.packages) detail.value.packages = detail.value.packages.filter(item => item.id !== pkg.id)
  }
}

async function deleteSummary(resource: 'ai-summary' | 'consultation/advice') {
  const label = resource === 'ai-summary' ? '当前学情摘要' : '当前谈单建议'
  if (!await remove(resource, label, id => api.deleteStudentSummary(id, resource))) return
  if (resource === 'ai-summary') aiSummary.value = null
  else if (consultation.value) consultation.value.advice_text = null
}

const recentDynamics = computed(() => timeline.value.slice(0, 4))

const dealEvents = computed(() =>
  timeline.value.filter((e) => e.kind === 'trial' || e.kind === 'followup'),
)

const summaryEvents = computed(() =>
  timeline.value.filter((e) => {
    if (e.kind !== 'feedback') return false
    if (subjectFilter.value && e.subject && e.subject !== subjectFilter.value) return false
    return true
  }),
)

const meetingReports = computed(() => {
  const byDate = new Map<string, { kind: 'report'; id: string; meeting_date: string; report: ParentMeetingRecord } | { kind: 'legacy'; id: string; meeting_date: string; meeting: MeetingRecord }>()
  for (const report of [...parentMeetingReports.value].sort((a, b) => b.meeting_date.localeCompare(a.meeting_date) || (b.created_at || '').localeCompare(a.created_at || ''))) {
    if (!byDate.has(report.meeting_date)) {
      byDate.set(report.meeting_date, { kind: 'report', id: report.id, meeting_date: report.meeting_date, report })
    }
  }
  for (const meeting of [...meetings.value].filter((m) => m.briefing || m.transcript).sort((a, b) => b.meeting_date.localeCompare(a.meeting_date) || (b.created_at || '').localeCompare(a.created_at || ''))) {
    if (!byDate.has(meeting.meeting_date)) {
      byDate.set(meeting.meeting_date, { kind: 'legacy', id: meeting.id, meeting_date: meeting.meeting_date, meeting })
    }
  }
  return [...byDate.values()].sort((left, right) => right.meeting_date.localeCompare(left.meeting_date))
})

const filteredExamRows = computed(() => examMatrix.value?.rows ?? [])
// Paper reminders come from the student's exam records, never the legacy dated collection task.
const profileTasks = computed(() => detail.value?.tasks.filter(task => task.kind !== 'collect_paper') ?? [])

const actionHints = computed(() => {
  const list: { text: string; actionLabel: string; onClick: () => void }[] = []
  for (const todo of examMatrix.value?.pending_todos ?? []) {
    list.push({
      text: `${todo.title}：${todo.missing_subjects.join('、')}待上传试卷`,
      actionLabel: '去导入试卷 →',
      onClick: () => openExamTodo(todo.exam_id, todo.missing_subjects[0]),
    })
  }
  const lowPkg = detail.value?.packages?.find(p => p.balance <= 4)
  if (lowPkg && ['enrolled', 'studying'].includes(detail.value?.stage ?? '')) {
    const weeks = Math.round((lowPkg.balance / (lowPkg.weekly_rate || 1)) * 10) / 10
    list.push({
      text: `${lowPkg.subjects.join('、')}剩余 ${lowPkg.balance} ${lowPkg.unit}（约 ${weeks} 周），建议准备续课`,
      actionLabel: '去续课管理 →',
      onClick: () => {
        activeTab.value = 'renewal'
      },
    })
  }
  if (detail.value?.next_followup_date && session.today && detail.value.next_followup_date <= session.today) {
    list.push({
      text:
        detail.value.next_followup_date < session.today
          ? `家长跟进已逾期（原定 ${detail.value.next_followup_date}）`
          : '今天有计划内的家长跟进',
      actionLabel: '去记录 →',
      onClick: () => openRecordDrawer('followup'),
    })
  }
  return list
})

const profileTabs: { key: ProfileTab; label: string }[] = [
  { key: 'overview', label: '整体概览' },
  { key: 'enrollment', label: '谈单与入学' },
  { key: 'learning', label: '学习过程' },
  { key: 'renewal', label: '续课管理' },
]

function selectTab(tab: ProfileTab) {
  activeTab.value = tab
  if (tab === 'learning') return selectLearningSub(learningSub.value)
  router.replace({ path: route.path, query: route.query, hash: '#' + tab })
}

function goToExam(subject: string, date: string | null, title: string | null, hasScore: boolean) {
  selectLearningSub('exams')
  if (!hasScore) {
    examSubject.value = subject
    examFormOpen.value = true
    return
  }
  const row = filteredExamRows.value.find(r => r.cells[subject] && (date || title)
    && (!date || r.exam_date === date) && (!title || r.title === title))
  if (row) openPaperCell(row, row.cells[subject])
}

function cellFor(row: ExamMatrixRow, subject: string): ExamCell | undefined {
  return row.cells?.[subject]
}

function cellTone(status?: string): 'success' | 'primary' | 'warning' | 'neutral' {
  if (status === 'analyzed') return 'success'
  if (status === 'uploaded') return 'primary'
  if (status === 'missing_paper') return 'warning'
  return 'neutral'
}

function cellHasPaper(cell: ExamCell): boolean {
  return cell.has_paper || cell.status === 'uploaded' || cell.status === 'analyzed'
}

function packageWeeksText(pkg: PackageInfo): string {
  if (!pkg.weekly_rate || pkg.weekly_rate <= 0) return '待补周耗'
  const w = Math.round((pkg.balance / pkg.weekly_rate) * 10) / 10
  return `约 ${w} 周`
}

function packageTone(pkg: PackageInfo): 'danger' | 'warning' | 'success' {
  if (!pkg.weekly_rate || pkg.weekly_rate <= 0) return 'success'
  const w = pkg.balance / pkg.weekly_rate
  if (w <= 2) return 'danger'
  if (w <= 4) return 'warning'
  return 'success'
}

function closeMenusOutside(event: Event) {
  const menu = addMenuRef.value
  if (menu?.open && !menu.contains(event.target as Node)) menu.open = false
}

function openRecordDrawer(mode: RecordMode, pkg: PackageInfo | null = null) {
  if (addMenuRef.value) addMenuRef.value.open = false
  recordMode.value = mode
  editingPackage.value = pkg
  recordDrawerOpen.value = true
}

function openEditProfile() {
  if (addMenuRef.value) addMenuRef.value.open = false
  editProfileOpen.value = true
}

function openPaperCell(row: ExamMatrixRow, cell: ExamCell, mode: 'analysis' | 'alignment' = 'analysis') {
  paperMode.value = mode
  activeExamRow.value = row
  activeExamCell.value = cell
  paperDrawerOpen.value = true
}

function refreshExamRecords() {
  appData.invalidateLists()
  loadStudent(true)
}

function backToStudentList() {
  if (route.query.from === 'workbench') {
    router.push({ name: 'workbench' })
    return
  }
  const filter = studentQuickFilter(route.query.from_filter)
  const page = typeof route.query.from_page === 'string' ? route.query.from_page : undefined
  router.push({
    name: 'students',
    query: {
      filter: filter === 'all' ? undefined : filter,
      todo: route.query.from_todo,
      subject: route.query.from_subject,
      owner: route.query.from_owner,
      page,
    },
  })
}

function openExamTodo(examId: string, subject?: string) {
  const row = examMatrix.value?.rows.find((r) => r.exam_id === examId)
  if (!row) {
    selectLearningSub('exams')
    return
  }
  const cell = (subject && row.cells?.[subject]) || Object.values(row.cells ?? {})[0]
  if (cell) {
    selectLearningSub('exams')
    openPaperCell(row, cell)
  }
}

function isV3ReportJson(value: unknown): boolean {
  return Boolean(value && typeof value === 'object' && 'module1_cover' in value)
}

function openDiagnosticPreview(report: DiagnosticReportView) {
  pdfPreview.value = null
  reportModal.title = `《学情诊断报告》 · ${report.subject_labels.join('、') || detail.value?.name || ''}`
  reportModal.subtitle = `生成于 ${formatDateTime(report.created_at)} · ${report.personality_hint || '学情诊断'}`
  reportModal.mode = report.mode
  diagnosticPreview.value = report
  reportModal.htmlContent = report.html_content || report.report_html || null
  reportModal.markdownContent = null
  reportModal.sections = null
  reportModal.evidenceRefs = null
  reportModal.open = true
}

async function openSummaryDiagnosticPreview() {
  const reportId = aiSummary.value?.source_report_id || latestDiagnostic.value?.id
  if (!reportId) return
  const id = studentId.value
  try {
    const report = diagnosticReports.value.find(item => item.id === reportId)
      ?? await api.getDiagnosticReport(id, reportId)
    if (studentId.value === id) previewReport(report)
  } catch (err) {
    if (studentId.value === id) toast.danger(err instanceof Error ? err.message : '查看诊断报告失败')
  }
}

function openRenewalPreview(report: RenewalReportView) {
  diagnosticPreview.value = null
  reportModal.title = `《续课分析报告》 · ${detail.value?.name || ''}`
  reportModal.subtitle = `生成于 ${formatDateTime(report.created_at)} · 统一 7 部分完整报告`
  reportModal.mode = report.mode
  reportModal.htmlContent = null
  reportModal.markdownContent = null
  reportModal.sections = report.sections
  reportModal.evidenceRefs = null
  reportModal.open = true
}

function openEvidenceFromRef(refItem: EvidenceRef) {
  const found = timeline.value.find((e) => e.source_id === refItem.source_id)
  if (found) {
    reportModal.open = false
    activeEvent.value = found
    evidenceDrawerOpen.value = true
  } else {
    toast.info(`${refItem.occurred_on} · ${refItem.quote}`)
  }
}

function openEventDrawer(event: TimelineEvent) {
  activeEvent.value = event
  evidenceDrawerOpen.value = true
}


// Actions
async function handleGenerateAiSummary() {
  if (generatingSummary.value || !canGenerateSummary.value) return
  generatingSummary.value = true
  try {
    aiSummary.value = await api.generateAiSummary(studentId.value)
    summaryUnavailable.value = false
    toast.success('已更新并保存 AI 学情摘要')
  } catch (err) {
    aiFailure.value = { message: err instanceof Error ? err.message : '生成学情摘要失败', retry: handleGenerateAiSummary }
  } finally {
    generatingSummary.value = false
  }
}

async function handleGenerateAdvice(note = adviceNote.value) {
  if (generatingAdvice.value) return
  generatingAdvice.value = true
  try {
    const res = await api.generateConsultationAdvice(studentId.value, note.trim())
    if (consultation.value) {
      consultation.value.advice_text = res.advice_text
      consultation.value.advice_scenario = res.scenario
      consultation.value.advice_mode = res.mode
      consultation.value.advice_generated_at = res.generated_at
    }
    adviceNote.value = ''
    toast.success('已生成 AI 谈单建议')
  } catch (err) {
    aiFailure.value = { message: err instanceof Error ? err.message : '生成谈单建议失败', retry: handleGenerateAdvice }
  } finally {
    generatingAdvice.value = false
  }
}

async function handlePasteSummary() {
  if (!pasteForm.raw.trim() || !pasteForm.subject || pastingSummary.value) return
  pastingSummary.value = true
  const id = studentId.value
  const input = {
    subject: pasteForm.subject,
    lesson_date: pasteForm.lessonDate || session.today,
    raw_text: pasteForm.raw.trim(),
  }
  try {
    const pending = pendingSummary.value ?? {
      result: await api.generateLessonSummaryDraft(id, input),
      key: makeIdempotencyKey('lesson-summary'),
    }
    if (studentId.value !== id) return
    pendingSummary.value = pending
    if (pending.result.input_conflicts?.length) return
    const confirmed = await api.confirmLessonSummary(id, {
      ...input,
      extract: pending.result.extract,
    }, pending.key)
    if (studentId.value !== id) return
    pasteForm.raw = ''
    toast.success(confirmed.completed_plan_items
      ? '课堂档案已保存，' + confirmed.completed_plan_items + ' 项课次已标记完成'
      : '课堂档案已保存')
    await loadStudent(true)
  } catch (err) {
    if (studentId.value === id) {
      aiFailure.value = { message: err instanceof Error ? err.message : '解析并保存课堂档案失败', retry: handlePasteSummary }
    }
  } finally {
    pastingSummary.value = false
  }
}

function useOriginalLessonMetadata() {
  const meta = pendingSummary.value?.result.extract.meta
  if (!meta) return
  if (meta.extracted_subject) pasteForm.subject = meta.extracted_subject
  if (meta.extracted_date) pasteForm.lessonDate = meta.extracted_date
  void handlePasteSummary()
}

async function updateLessonSummary(event: TimelineEvent, action: 'restructure' | 'correct') {
  if (summaryRevision.value || deleting.value === event.source_id) return
  const id = studentId.value
  const operation = { id: event.source_id, action }
  summaryRevision.value = operation
  try {
    const updated = await api.reviseLessonSummary(id, event, action === 'correct')
    if (studentId.value !== id) return
    if (subjectFilter.value === event.subject && updated.subject !== event.subject) subjectFilter.value = updated.subject || ''
    toast.success(action === 'correct' ? '课堂信息已修正' : '课堂档案已重新结构化')
    await loadStudent(true)
  } catch (err) {
    if (studentId.value === id) {
      toast.danger(err instanceof Error ? err.message : '更新课堂档案失败')
    }
  } finally {
    if (summaryRevision.value === operation) summaryRevision.value = null
  }
}

async function handleGenerateMeetingReport() {
  if (!canMeet.value) return
  await router.push({ path: `${profilePath.value}/meetings`, query: { configure: '1' } })
}

async function handleGenerateRenewalReport() {
  if (generatingRenewalReport.value) return
  generatingRenewalReport.value = true
  try {
    const report = await api.generateRenewalReport(studentId.value)
    renewalReports.value = [report, ...renewalReports.value]
    toast.success('已生成统一 7 部分《续课分析报告》')
    openRenewalPreview(report)
  } catch (err) {
    aiFailure.value = { message: err instanceof Error ? err.message : '生成《续课分析报告》失败', retry: handleGenerateRenewalReport }
  } finally {
    generatingRenewalReport.value = false
  }
}

async function handleAddRenewalRecord() {
  if (!renewalForm.note.trim() || savingRenewalRecord.value) {
    toast.warning('请填写本次续课跟进内容')
    return
  }
  savingRenewalRecord.value = true
  try {
    const rec = await api.createRenewalRecord(studentId.value, {
      record_date: renewalForm.recordDate || session.today,
      stage: renewalForm.stage,
      outcome: renewalForm.outcome,
      note: renewalForm.note.trim(),
    })
    renewalRecords.value = [rec, ...renewalRecords.value]
    renewalForm.note = ''
    toast.success('已保存续课跟进记录')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存续课跟进失败')
  } finally {
    savingRenewalRecord.value = false
  }
}

function handleStudentDeleted() {
  appData.invalidateStudent(studentId.value)
  appData.invalidateLists()
  editProfileOpen.value = false
  backToStudentList()
}

function handleProfileSaved(updated: StudentDetail) {
  detail.value = updated
  appData.invalidateStudent(updated.id)
  appData.invalidateLists()
}

async function handleRecordSaved(mode: RecordMode) {
  appData.invalidateStudent(studentId.value)
  appData.invalidateLists()
  await loadStudent(true)
  if (mode === 'feedback') {
    activeTab.value = 'learning'
    learningSub.value = 'summary'
  } else if (mode === 'package') {
    activeTab.value = 'renewal'
  } else if (mode === 'trial') {
    activeTab.value = 'enrollment'
  } else {
    activeTab.value = 'overview'
  }
}

async function handleDiagnosticGenerated(report: DiagnosticReportView) {
  appData.invalidateStudent(studentId.value)
  diagnosticReports.value = [report, ...diagnosticReports.value]
  previewReport(report)
  await loadStudent(true)
}

function handleTaskAction(task: Task) {
  if (task.kind === 'feedback') {
    router.push(`/lessons/${encodeURIComponent(task.object_id)}/feedback/${encodeURIComponent(task.student_id)}`)
  } else if (task.kind === 'renewal') {
    activeTab.value = 'renewal'
  } else {
    activeTab.value = 'learning'
  }
}

function selectLearningSub(sub: LearningSub) {
  activeTab.value = 'learning'
  learningSub.value = sub
  summaryComposerOpen.value = sub === 'summary'
  const hash = { all: 'learning', summary: 'teaching', exams: 'exams', comm: 'meetings', plan: 'plan' }[sub]
  router.replace({ path: route.path, query: route.query, hash: '#' + hash })
}

function syncTabFromHash() {
  const raw = route.hash.replace('#', '')
  if (raw === 'learning') {
    activeTab.value = 'learning'
    learningSub.value = 'all'
  } else if (VALID_TABS.includes(raw as ProfileTab)) activeTab.value = raw as ProfileTab
  else if (raw === 'packages') activeTab.value = 'renewal'
  else if (raw === 'coverage') {
    selectLearningSub('exams')
  } else if (raw === 'plan' || raw === 'meetings') {
    activeTab.value = 'learning'
    learningSub.value = raw === 'meetings' ? 'comm' : raw
  } else if (raw === 'exams' || raw === 'teaching') {
    activeTab.value = 'learning'
    learningSub.value = raw === 'exams' ? 'exams' : 'summary'
  } else if (raw === 'assessment') {
    activeTab.value = 'enrollment'
  } else {
    activeTab.value = 'overview'
    learningSub.value = 'all'
  }
}

async function loadStudent(force = false) {
  if (!studentId.value) return
  const seq = ++loadSeq
  if (!force && !detail.value) loading.value = true
  error.value = null
  try {
    if (!session.me) await session.loadMe()
    const [d, tl, sumRes, scoreRes, matrixRes, diagRes, consRes, mtgRes, parentMeetingRes, renRepRes, renRecRes] =
      await Promise.all([
        api.getStudentDetail(studentId.value),
        api.getStudentTimeline(studentId.value, 1, 50),
        api.getAiSummary(studentId.value).catch(() => null),
        api.getScoreOverview(studentId.value).catch(() => null),
        api.getStudentExamMatrix(studentId.value).catch(() => null),
        api.getDiagnosticReports(studentId.value).catch(() => []),
        api.getConsultation(studentId.value).catch(() => null),
        canMeet.value ? api.getStudentMeetings(studentId.value).catch(() => null) : Promise.resolve(null),
        canMeet.value ? api.getParentMeetingReports(studentId.value).catch(() => null) : Promise.resolve(null),
        api.getRenewalReports(studentId.value).catch(() => []),
        api.getRenewalRecords(studentId.value).catch(() => []),
      ])
    if (seq !== loadSeq) return
    detail.value = d
    timeline.value = tl.items
    aiSummary.value = sumRes
    legacySummaryExpanded.value = false
    summaryUnavailable.value = sumRes === null
    scoreOverview.value = scoreRes
    examMatrix.value = matrixRes
    if (paperDrawerOpen.value && activeExamCell.value) {
      const row = matrixRes?.rows.find(r => r.exam_id === activeExamRow.value?.exam_id)
      const cell = row?.cells[activeExamCell.value.subject]
      if (row && cell) {
        activeExamRow.value = row
        activeExamCell.value = cell
      }
    }
    if (!force && route.query.from === 'workbench') {
      if (route.hash === '#exams' && typeof route.query.exam === 'string' && typeof route.query.subject === 'string') {
        openExamTodo(route.query.exam, route.query.subject)
      } else if (route.hash === '#followup' && canLogFollowup.value) {
        openRecordDrawer('followup')
      }
    }
    diagnosticReports.value = diagRes
    consultation.value = consRes
    void refreshPlans()
    meetings.value = mtgRes?.meetings ?? []
    parentMeetingReports.value = parentMeetingRes ?? []
    meetingsUnavailable.value = canMeet.value && !mtgRes && !parentMeetingRes
    renewalReports.value = renRepRes
    renewalRecords.value = renRecRes
    if (!pasteForm.lessonDate) pasteForm.lessonDate = session.today
    if (!renewalForm.recordDate) renewalForm.recordDate = session.today
    const preferredSubject = d.subjects?.[0] ?? subjectOptions.value[0]
    if (preferredSubject && (!pasteForm.subject || !d.subjects?.includes(pasteForm.subject))) pasteForm.subject = preferredSubject
  } catch (err) {
    if (seq !== loadSeq) return
    error.value = err instanceof Error ? err.message : '加载学生档案失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

watch(studentId, () => {
  historySeq++
  history.value = undefined
  planError.value = ''
  pendingSummary.value = null
  summaryRevision.value = null
  pasteForm.subject = ''
  pasteForm.raw = ''
  detail.value = null
  summaryComposerOpen.value = false
  activeEvent.value = null
  evidenceDrawerOpen.value = legacyAssessOpen.value = editProfileOpen.value = recordDrawerOpen.value = false
  paperDrawerOpen.value = reportModal.open = false
  pdfPreview.value = diagnosticPreview.value = null
  activeExamCell.value = activeExamRow.value = null
  examSubject.value = ''
  examFormOpen.value = false
  syncTabFromHash()
  loadStudent()
})
watch(learningSub, (sub) => {
  if (sub === 'summary') summaryComposerOpen.value = true
  else if (sub === 'all') summaryComposerOpen.value = false
})
watch(() => session.roleVersion, () => loadStudent(true))
watch(() => route.hash, syncTabFromHash)

onMounted(() => {
  syncTabFromHash()
  document.addEventListener('click', closeMenusOutside)
  loadStudent()
})

onBeforeUnmount(() => {
  document.removeEventListener('click', closeMenusOutside)
})
</script>

<template>
  <AiErrorModal :failure="aiFailure" @close="aiFailure = null" />
  <PageShell class="detail-page">
    <div v-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载学生档案…" />
    </div>
    <div v-else-if="error" class="surface-card">
      <AppButton size="sm" @click="backToStudentList"><ArrowLeft />返回</AppButton>
      <StatePanel mode="error" title="无法加载学生档案" :description="error" @retry="loadStudent(true)" />
    </div>

    <template v-else-if="detail">
      <!-- 顶部固定学生身份卡 -->
      <section class="surface-card identity-bar">
        <div class="identity-bar__info">
          <div class="identity-bar__title-row">
            <AppButton size="sm" variant="ghost" icon-only @click="backToStudentList"
              :title="route.query.from === 'workbench' ? '返回待办工作台' : '返回学生列表'"
              :aria-label="route.query.from === 'workbench' ? '返回待办工作台' : '返回学生列表'">
              <ArrowLeft aria-hidden="true" />
            </AppButton>
            <h1 class="page-title">{{ detail.name }}</h1>
            <AppBadge tone="neutral">{{ detail.id }}</AppBadge>
            <StudentStageSelect
              :key="detail.id"
              :student="detail"
              compact
              @saved="handleProfileSaved($event); loadStudent(true)"
            />
          </div>
          <p class="text-aux identity-bar__meta">
            <span>{{ detail.campus }}</span>
            <span class="meta-dot">·</span>
            <span>{{ detail.school }} {{ detail.grade }}</span>
            <template v-if="detail.textbook">
              <span class="meta-dot">·</span>
              <span>教材：{{ detail.textbook }}</span>
            </template>
            <template v-if="detail.subjects?.length">
              <span class="meta-dot">·</span>
              <span>科目：{{ detail.subjects.join(' / ') }}</span>
            </template>
            <span class="meta-dot">·</span>
            <span>班主任：{{ detail.owner }}</span>
            <template v-if="detail.consultant">
              <span class="meta-dot">·</span>
              <span>顾问：{{ detail.consultant }}</span>
            </template>
            <template v-if="detail.guardian_name">
              <span class="meta-dot">·</span>
              <span>监护人：{{ detail.guardian_name }}<template v-if="detail.guardian_phone">（{{ detail.guardian_phone }}）</template></span>
            </template>
            <template v-if="detail.next_followup_date">
              <span class="meta-dot">·</span>
              <span class="followup-chip tabular-nums">
                <CalendarDays :size="13" aria-hidden="true" />
                下次跟进：{{ detail.next_followup_date }}
              </span>
            </template>
          </p>
        </div>

        <div class="identity-bar__actions">
          <details
            v-if="canLogFollowup || canLogFeedback || canEditPkg"
            ref="addMenuRef"
            class="add-menu"
            @keydown.esc="($event.currentTarget as HTMLDetailsElement).open = false"
          >
            <summary class="ui-btn ui-btn--primary ui-btn--md add-menu__trigger">
              <Plus :size="15" aria-hidden="true" />
              添加记录
              <ChevronDown :size="14" aria-hidden="true" />
            </summary>
            <div class="surface-card add-menu__panel">
              <button
                type="button"
                @click="addMenuRef && (addMenuRef.open = false); selectLearningSub('summary')"
              >
                <MessageSquareText :size="15" aria-hidden="true" />
                粘贴课堂总结
              </button>
              <button
                type="button"
                @click="addMenuRef && (addMenuRef.open = false); selectLearningSub('exams')"
              >
                <FileText :size="15" aria-hidden="true" />
                录入考试 / 上传试卷
              </button>
              <button v-if="canLogFollowup" type="button" @click="openRecordDrawer('followup')">
                <MessageSquarePlus :size="15" aria-hidden="true" />
                记录家校沟通
              </button>
              <button v-if="canLogFollowup" type="button" @click="openRecordDrawer('trial')">
                <Sparkles :size="15" aria-hidden="true" />
                记录体验课
              </button>
              <button
                type="button"
                @click="addMenuRef && (addMenuRef.open = false); legacyAssessOpen = true"
              >
                <ClipboardCheck :size="15" aria-hidden="true" />
                入学测评
              </button>
              <button v-if="canEditPkg" type="button" @click="openRecordDrawer('package')">
                <Package :size="15" aria-hidden="true" />
                新增课程课包
              </button>
            </div>
          </details>

          <AppButton v-if="canEditProfile" size="md" variant="secondary" @click="openEditProfile">
            <Edit3 :size="15" aria-hidden="true" />
            编辑资料
          </AppButton>
          <AppButton size="md" variant="secondary" icon-only title="刷新档案" aria-label="刷新档案" @click="loadStudent(true)">
            <RefreshCw :size="15" aria-hidden="true" />
          </AppButton>
        </div>
      </section>

      <!-- 4 个一级分区 Tab -->
      <AppTabs
        :model-value="activeTab"
        :items="profileTabs"
        variant="underline"
        aria-label="学生档案四个一级分区"
        class="profile-tabs"
        @update:model-value="selectTab($event)"
      />

      <!-- ==================== TAB 1：整体概览 ==================== -->
      <div v-if="activeTab === 'overview'" class="two-col-layout">
        <div class="col-main">
          <!-- 顶部行动提示条 -->
          <section v-if="actionHints.length" class="action-strip">
            <div v-for="(hint, idx) in actionHints" :key="idx" class="action-strip__row">
              <div class="action-strip__text">
                <AlertTriangle :size="15" aria-hidden="true" />
                <span>{{ hint.text }}</span>
              </div>
              <button type="button" class="inline-link-btn" @click="hint.onClick">{{ hint.actionLabel }}</button>
            </div>
          </section>

          <section class="surface-card panel-card overview-summary" :class="{ 'overview-summary--empty': !aiSummary?.exists }">
            <div class="panel-head summary-head">
              <div>
                <h2 class="section-title">AI 当前学情摘要</h2>
                <p v-if="aiSummary?.exists && aiSummary.generated_at" class="text-caption">
                  {{ aiSummary.summary?.source_label || '生成于' }} · {{ formatDateTime(aiSummary.generated_at) }}
                  <span v-if="aiSummary.is_stale" class="stale-hint"> · 新增 {{ aiSummary.new_records_since_generated }} 条记录</span>
                </p>
              </div>
              <div class="diagnostic-actions head-links summary-actions">
                <AppButton v-if="latestDiagnostic" size="sm" variant="primary" @click="openSummaryDiagnosticPreview">查看完整测评报告</AppButton>
                <AppButton size="sm" variant="secondary" :loading="generatingSummary" :disabled="!canGenerateSummary || deleting === 'ai-summary'" @click="handleGenerateAiSummary">
                  {{ aiSummary?.exists || !canGenerateSummary ? '重新生成摘要' : '生成学情摘要' }}
                </AppButton>
                <AppButton v-if="aiSummary?.exists" size="sm" variant="danger" :disabled="generatingSummary" :loading="deleting === 'ai-summary'" @click="deleteSummary('ai-summary')">删除</AppButton>
              </div>
            </div>
            <template v-if="aiSummary?.exists && aiSummary.summary">
              <div class="headline-strip">
                <AppBadge v-if="aiSummary.summary.stage_tag" tone="primary">{{ aiSummary.summary.stage_tag }}</AppBadge>
                <strong>{{ aiSummary.summary.headline }}</strong>
              </div>
              <div class="summary-tags">
                <div v-if="aiSummary.summary.strengths.length" class="summary-tag-group strengths">
                  <strong>优势</strong>
                  <span v-for="item in aiSummary.summary.strengths" :key="item">{{ item }}</span>
                </div>
                <div v-if="aiSummary.summary.weak_points.length" class="summary-tag-group weaknesses">
                  <strong>薄弱点</strong>
                  <span v-for="item in aiSummary.summary.weak_points" :key="item">{{ item }}</span>
                </div>
              </div>
              <div v-if="aiSummary.summary.teaching_advice" class="teaching-advice"><strong>教学建议</strong>　{{ aiSummary.summary.teaching_advice }}</div>
            </template>
            <template v-else-if="aiSummary?.exists && aiSummary.summary_text">
              <div class="legacy-summary" :class="{ 'legacy-summary--expanded': legacySummaryExpanded }" v-html="legacySummaryHtml" />
              <AppButton v-if="aiSummary.summary_text.length > 150" size="sm" variant="ghost" @click="legacySummaryExpanded = !legacySummaryExpanded">{{ legacySummaryExpanded ? '收起' : '展开全部' }}</AppButton>
            </template>
            <p v-else-if="summaryUnavailable" class="text-aux" role="alert">
              暂时无法读取学情摘要。<AppButton size="sm" @click="loadStudent(true)">重试</AppButton>
            </p>
            <div v-else class="summary-empty">
              <p class="text-aux">暂未生成学情摘要，完成入学测评后将自动生成</p>
              <AppButton size="sm" variant="primary" @click="beginAssessment">去进行入学测评</AppButton>
            </div>
          </section>

          <section class="surface-card profile-observations">
            <div class="summary-meta-grid">
              <div class="meta-block">
                <div class="text-caption">家长最初核心诉求与期望</div>
                <p class="text-aux">{{ detail.core_needs || '暂未录入，可在「编辑资料」或入学测评问卷中补充。' }}</p>
              </div>
              <div class="meta-block">
                <div class="text-caption">习惯与性格观察 <span v-if="detail.habits_updated_at"> · {{ formatDateTime(detail.habits_updated_at) }}</span></div>
                <p class="text-aux">{{ detail.habit_changes || '暂未录入' }}</p>
              </div>
            </div>
          </section>

          <!-- 成绩概览表（突出最近考试成绩，保留入学/目标对照） -->
          <section class="surface-card panel-card">
            <div class="panel-head">
              <h2 class="section-title">成绩概览</h2>
              <span class="score-hint text-caption" tabindex="0" aria-describedby="score-note">
                同口径成绩方可对比 <CircleHelp :size="15" aria-hidden="true" />
                <span id="score-note" role="tooltip">{{ scoreOverview?.comparability_note || '入学成绩为自报估分，请核对考试范围与满分后再比较。' }}</span>
              </span>
            </div>
            <p v-if="!scoreOverview?.items?.length" class="text-aux">暂无成绩记录，可在「谈单与入学」录入入学成绩或在「学习过程」登记考试成绩。</p>
            <div v-else class="table-scroll">
              <table class="data-table score-overview-table">
                <thead>
                  <tr>
                    <th>科目</th>
                    <th>最近考试成绩</th>
                    <th>入学成绩</th>
                    <th>目标成绩</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody class="tabular-nums">
                  <tr v-for="item in scoreOverview.items" :key="item.subject">
                    <td class="font-medium">{{ item.subject }}</td>
                    <td>
                      <div v-if="item.latest_score != null" class="score-primary">
                        <div class="score-primary__value">
                          <span class="score-primary__num">{{ item.latest_score }}</span>
                          <span v-if="item.latest_full_score" class="score-full"> / {{ item.latest_full_score }}</span>
                          <AppBadge v-if="item.latest_score_source === 'enrollment_paper'" tone="neutral">入学测评</AppBadge>
                        </div>
                        <div v-if="item.latest_exam_title || item.latest_exam_date" class="score-primary__meta text-caption">
                          <span>{{ item.latest_exam_title || '最近考试' }}</span>
                          <span v-if="item.latest_exam_date"> · {{ item.latest_exam_date }}</span>
                        </div>
                      </div>
                      <span v-else class="text-caption">暂无考试</span>
                    </td>
                    <td class="score-ref">
                      <template v-if="item.baseline_score != null">
                        {{ item.baseline_score }}<span v-if="item.baseline_full_score" class="score-full"> / {{ item.baseline_full_score }}</span>
                      </template>
                      <span v-else class="text-caption">未记录</span>
                    </td>
                    <td class="score-ref">
                      <template v-if="item.target_score != null">
                        {{ item.target_score }}<span v-if="item.target_full_score" class="score-full"> / {{ item.target_full_score }}</span>
                      </template>
                      <span v-else class="text-caption">未设定</span>
                    </td>
                    <td style="white-space: nowrap;">
                      <button
                        type="button"
                        class="inline-link-btn"
                        style="white-space: nowrap;"
                        @click="item.latest_score_source === 'enrollment_paper' ? openSummaryDiagnosticPreview() : goToExam(item.subject, item.latest_exam_date, item.latest_exam_title, item.latest_score != null)"
                      >
                        {{ item.latest_score != null ? '看试卷' : '录入考试' }}
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <!-- 最近学习动态 -->
          <section class="surface-card panel-card">
            <div class="panel-head">
              <h2 class="section-title">最近学习动态</h2>
              <button
                type="button"
                class="inline-link-btn"
                @click="selectLearningSub('all')"
              >
                进入「学习过程」查看全部 →
              </button>
            </div>
            <p v-if="!recentDynamics.length" class="text-aux">暂无记录，可点击右上角「+ 添加记录」开始录入。</p>
            <div v-else class="recent-list">
              <div
                v-for="ev in recentDynamics"
                :key="`${ev.kind}-${ev.source_id}`"
                class="recent-item"
                @click="openEventDrawer(ev)"
              >
                <div class="recent-item__left">
                  <AppBadge :tone="ev.kind === 'feedback' ? 'primary' : ev.kind === 'followup' ? 'success' : 'neutral'">
                    {{ TIMELINE_KIND_LABEL[ev.kind] ?? ev.kind }}
                  </AppBadge>
                  <span class="text-aux recent-item__text">{{ ev.summary || ev.text }}</span>
                </div>
                <div class="recent-item__actions">
                  <span class="text-caption tabular-nums">{{ formatShortDate(ev.occurred_at) }}</span>
                  <AppButton size="sm" variant="danger" :loading="deleting === ev.source_id" @click.stop="deleteTimelineEvent(ev)">删除</AppButton>
                </div>
              </div>
            </div>
          </section>
        </div>

        <aside class="col-side">
          <!-- 当前重要待办 -->
          <section class="surface-card panel-card">
            <div class="panel-head">
              <h2 class="section-title">当前重要待办</h2>
              <AppBadge tone="warning">{{ (examMatrix?.pending_todos?.length ?? 0) + profileTasks.length }}</AppBadge>
            </div>
            <p v-if="!(examMatrix?.pending_todos?.length) && !profileTasks.length" class="text-aux">当前暂无待办事项。</p>
            <div v-else class="side-task-list">
              <div v-for="todo in examMatrix?.pending_todos ?? []" :key="todo.exam_id" class="side-task-item">
                <div class="side-task-item__top">
                  <AppBadge tone="primary">近期考试</AppBadge>
                  <span class="text-caption">确认试卷</span>
                </div>
                <p class="text-aux">{{ todo.title }}：{{ todo.missing_subjects.join('、') }}</p>
                <div class="side-task-item__foot">
                  <AppButton size="sm" variant="upload" @click="openExamTodo(todo.exam_id, todo.missing_subjects[0])">
                    <Upload aria-hidden="true" />去导入试卷
                  </AppButton>
                </div>
              </div>
              <div v-for="task in profileTasks" :key="task.id" class="side-task-item">
                <div class="side-task-item__top">
                  <AppBadge tone="neutral">{{ task.subject }} · {{ TASK_KIND_LABEL[task.kind] }}</AppBadge>
                  <span class="text-caption tabular-nums">截止 {{ task.due_on }}</span>
                </div>
                <p class="text-aux">{{ task.reason }}</p>
                <div class="side-task-item__foot">
                  <AppButton size="sm" variant="secondary" @click="handleTaskAction(task)">去处理</AppButton>
                </div>
              </div>
            </div>
          </section>

          <!-- 剩余课时与续课提醒 -->
          <section v-if="showPackages && ['enrolled', 'studying'].includes(detail.stage ?? '')" class="surface-card panel-card">
            <div class="panel-head">
              <h2 class="section-title">剩余课时与续课提醒</h2>
            </div>
            <p v-if="!detail.packages?.length" class="text-aux">暂无课包记录。</p>
            <div v-else class="pkg-mini-list">
              <div v-for="pkg in detail.packages" :key="pkg.id" class="pkg-mini-item">
                <span class="text-aux font-medium">{{ pkg.subjects.join('、') }}</span>
                <AppBadge :tone="packageTone(pkg)">{{ pkg.balance }} {{ pkg.unit }} · {{ packageWeeksText(pkg) }}</AppBadge>
              </div>
            </div>
            <div class="panel-foot-link">
              <button type="button" class="inline-link-btn" @click="selectTab('renewal')">
                进入「续课管理」查看与生成报告 →
              </button>
            </div>
          </section>

          <section v-if="detail.notes" class="surface-card panel-card">
            <div class="panel-head">
              <h2 class="section-title">跟进备注</h2>
            </div>
            <p class="text-aux prose-measure">{{ detail.notes }}</p>
          </section>
        </aside>
      </div>

      <!-- ==================== TAB 2：谈单与入学 ==================== -->
      <div v-else-if="activeTab === 'enrollment'" class="enrollment-layout">
          <section class="surface-card panel-card enrollment-section">
            <div class="panel-head">
              <h2 class="section-title">入学测评</h2>
              <AppButton size="sm" variant="primary" @click="legacyAssessOpen = true">
                <ClipboardCheck :size="14" aria-hidden="true" />
                {{ diagnosticReports.length ? '新增/补充测评' : '开始入学测评' }}
              </AppButton>
            </div>

            <div v-if="!sortedReports.length && !detail.has_baseline" class="three-mod-grid">
              <div class="mod-card">
                <strong>① 问卷调查</strong>
                <p class="text-caption">了解咨询背景、学习习惯和家长期望。</p>
              </div>
              <div class="mod-card">
                <strong>② 学科分析</strong>
                <p class="text-caption">录入估分与目标，结合试卷梳理知识薄弱点。</p>
              </div>
              <div class="mod-card">
                <strong>③ 性格分析</strong>
                <p class="text-caption">通过性格问卷了解适合学生的学习方法。</p>
              </div>
            </div>
            <RouterLink v-else-if="!sortedReports.length" :to="profilePath + '/assessments'">查看历史测评</RouterLink>
            <div v-else class="diagnostic-list">
              <article v-for="rep in sortedReports" :key="rep.id" class="diagnostic-row">
                <div class="diagnostic-copy">
                  <div class="list-row__meta">
                    <strong>{{ rep.subject_labels.join('、') || '综合测评' }}</strong>
                    <time class="text-caption tabular-nums">{{ rep.created_at.slice(0, 10) }}</time>
                    <AppBadge :tone="rep.status === 'draft' ? 'warning' : 'success'">{{ rep.status === 'draft' ? '已生成 · 待复核' : '已生成' }}</AppBadge>
                  </div>
                  <p class="text-aux">{{ rep.summary_excerpt || rep.personality_hint || '暂无结论摘要' }}</p>
                </div>
                <div class="diagnostic-actions">
                  <AppButton size="sm" @click="previewReport(rep)"><Eye />查看完整测评报告</AppButton>
                  <a v-if="rep.pdf_available !== false" class="action-link" :href="downloadUrl(rep)" download><Download />下载 PDF</a>
                  <AppButton size="sm" variant="danger" :loading="deleting === rep.id" @click="deleteDiagnostic(rep)">删除</AppButton>
                </div>
              </article>
            </div>
          </section>

          <!-- 体验课与谈单跟进记录 -->
          <section class="surface-card panel-card enrollment-section">
            <div class="panel-head">
              <h2 class="section-title">体验课与谈单跟进记录（{{ dealEvents.length }}）</h2>
              <div class="head-links">
                <button v-if="canLogFollowup" type="button" class="inline-link-btn" @click="openRecordDrawer('trial')">
                  + 体验课
                </button>
                <button v-if="canLogFollowup" type="button" class="inline-link-btn" @click="openRecordDrawer('followup')">
                  + 谈单跟进
                </button>
              </div>
            </div>
            <p v-if="!dealEvents.length" class="text-aux">暂无体验课或跟进记录，可点击右上角新增。</p>
            <div v-else class="history-section">
              <article v-for="ev in dealEvents" :key="ev.source_id" class="record-box">
                <div class="list-row__meta">
                  <span class="text-caption tabular-nums">{{ formatShortDate(ev.occurred_at) }}</span>
                  <AppBadge :tone="ev.kind === 'trial' ? 'primary' : 'success'">{{ TIMELINE_KIND_LABEL[ev.kind] ?? ev.kind }}</AppBadge>
                  <span v-if="ev.channel" class="text-caption">{{ ev.channel }}</span>
                </div>
                <p class="text-aux prose-measure">{{ ev.content || ev.summary || ev.text }}</p>
                <FeedbackCard v-if="ev.parent_card || ev.structured_tags" :card="ev.parent_card" :tags="ev.structured_tags" :status="ev.status" :lesson-date="ev.occurred_at.slice(0, 10)" />
                <p v-if="ev.parent_feedback" class="text-caption">家长反馈：{{ ev.parent_feedback }}</p>
                <AppButton size="sm" variant="danger" :loading="deleting === ev.source_id" @click="deleteTimelineEvent(ev)">删除这条记录</AppButton>
              </article>
            </div>
          </section>

          <section v-if="consultation?.open_questions?.length" class="surface-card panel-card enrollment-section">
            <div class="panel-head">
              <h2 class="section-title">待确认问题</h2>
            </div>
            <div class="info-block">
              <ul class="bullet-list">
                <li v-for="(q, idx) in consultation.open_questions" :key="idx" class="text-aux">{{ q }}</li>
              </ul>
            </div>
          </section>

        <ConsultationAdvicePanel
          :advice-text="consultation?.advice_text"
          :scenario="consultation?.advice_scenario"
          :generated-at="consultation?.advice_generated_at"
          :generating="generatingAdvice"
          :deleting="deleting === 'consultation/advice'"
          :note="adviceNote"
          @update:note="adviceNote = $event"
          @generate="handleGenerateAdvice($event)"
          @delete="deleteSummary('consultation/advice')"
        />
      </div>

      <!-- ==================== TAB 3：学习过程 ==================== -->
      <section v-else-if="activeTab === 'learning'" class="tab-stack">
        <!-- 轻量分类切换 + 科目筛选 -->
        <div class="surface-card sub-filter-bar">
          <AppTabs
            :model-value="learningSub"
            :items="LEARNING_SUB_TABS"
            variant="segmented"
            item-class="capsule"
            aria-label="学习过程分类筛选"
            @update:model-value="selectLearningSub($event)"
          />
          <select v-if="learningSub === 'summary' || learningSub === 'all'" v-model="subjectFilter" class="form-select sub-subject-select" aria-label="按科目筛选">
            <option value="">全部科目</option>
            <option v-for="s in subjectOptions" :key="s" :value="s">{{ s }}</option>
          </select>
        </div>

        <!-- 考试与试卷矩阵（学年 4 次核心考 + 自定义考） -->
        <section v-if="learningSub === 'all' || learningSub === 'exams'" class="surface-card panel-card">
          <div class="panel-head">
            <div>
              <h2 class="section-title">考试与试卷</h2>
              <p class="text-caption">点击成绩可登记分数、补传试卷或标记未考。</p>
            </div>
            <div class="head-links">
              <AppButton size="sm" variant="primary" @click="examSubject = ''; examFormOpen = true">
                <Plus aria-hidden="true" />录入考试
              </AppButton>
            </div>
          </div>

          <p v-if="!filteredExamRows.length" class="text-aux">暂无考试记录。</p>
          <div v-else class="table-frame">
            <table class="data-table matrix-table">
              <thead>
                <tr>
                  <th class="matrix-col-exam">考试名称 / 日期</th>
                  <th v-for="sub in matrixSubjects" :key="sub" class="matrix-col-subject">{{ sub }}</th>
                </tr>
              </thead>
              <tbody class="tabular-nums">
                <tr v-for="row in filteredExamRows" :key="row.exam_id">
                  <td class="matrix-col-exam">
                    <div class="font-medium">{{ row.title }}</div>
                    <div class="text-caption">
                      {{ row.exam_date }}
                    </div>
                  </td>
                  <td v-for="sub in matrixSubjects" :key="sub" class="matrix-col-subject">
                    <template v-if="cellFor(row, sub)">
                      <button
                        type="button"
                        class="matrix-cell-btn"
                        :class="{ 'matrix-cell-btn--empty': !cellHasPaper(cellFor(row, sub)!) }"
                        @click="openPaperCell(row, cellFor(row, sub)!)"
                      >
                        <AppBadge :tone="cellTone(cellFor(row, sub)!.status)">
                          {{ EXAM_CELL_STATUS_LABEL[cellFor(row, sub)!.status] ?? cellFor(row, sub)!.status }}
                          <template v-if="cellFor(row, sub)!.score != null"> · {{ cellFor(row, sub)!.score }}<template v-if="cellFor(row, sub)!.full_score"> / {{ cellFor(row, sub)!.full_score }}</template></template>
                        </AppBadge>
                        <span v-if="cellFor(row, sub)!.difficulty != null" class="text-caption">难度 {{ cellFor(row, sub)!.difficulty?.toFixed(1) }}</span>
                        <span v-if="cellFor(row, sub)!.weak_points?.length" class="text-caption">{{ cellFor(row, sub)!.weak_points?.join('、') }}</span>
                        <span v-if="!cellHasPaper(cellFor(row, sub)!)" class="matrix-cell-add">+ 录入/上传</span>
                      </button>
                      <div v-if="cellHasPaper(cellFor(row, sub)!)" class="paper-actions">
                        <button type="button" class="inline-link-btn" @click="openPaperCell(row, cellFor(row, sub)!)">试卷分析</button>
                        <button type="button" class="inline-link-btn" @click="openPaperCell(row, cellFor(row, sub)!, 'alignment')">考情解读</button>
                      </div>
                    </template>
                    <span v-else class="text-caption">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <!-- 课堂总结：内部结构化档案 -->
        <section v-if="learningSub === 'all' || learningSub === 'summary'" class="surface-card panel-card">
          <div class="panel-head">
            <div>
              <h2 class="section-title">课堂总结</h2>
              <p class="text-caption">仅供机构内部与下游 AI 使用。粘贴原文后由 AI 生成结构化档案并自动匹配当前教学计划。</p>
            </div>
            <div class="head-links">
              <AppButton
                v-if="learningSub === 'all' && canLogFeedback && !summaryComposerOpen"
                size="sm"
                variant="secondary"
                @click="summaryComposerOpen = true"
              >
                <Plus :size="14" aria-hidden="true" />
                粘贴课堂总结
              </AppButton>
              <span class="text-caption tabular-nums">共 {{ summaryEvents.length }} 条</span>
            </div>
          </div>

          <div v-if="canLogFeedback && (learningSub === 'summary' || summaryComposerOpen)" class="paste-box">
            <div class="paste-box__meta">
              <select v-model="pasteForm.subject" :disabled="pastingSummary" class="form-select paste-select" aria-label="课堂科目">
                <option v-for="s in subjectOptions" :key="s" :value="s">{{ s }}</option>
              </select>
              <input v-model="pasteForm.lessonDate" :disabled="pastingSummary" type="date" class="form-input paste-date tabular-nums" aria-label="上课日期" />
            </div>
            <textarea
              v-model="pasteForm.raw"
              :disabled="pastingSummary" maxlength="4000"
              class="form-textarea"
              rows="3"
              placeholder="直接复制粘贴授课老师在微信里发送的课堂总结原文…"
            />
            <div class="paste-box__foot">
              <span class="text-caption">只需处理明显的科目或日期冲突，教学计划关联由 AI 自动完成。</span>
              <AppButton size="sm" variant="primary" :loading="pastingSummary" :disabled="!pasteForm.raw.trim() || !pasteForm.subject || !!pendingSummary?.result.input_conflicts?.length" @click="handlePasteSummary">
                <Sparkles :size="14" aria-hidden="true" />
                解析并保存课堂档案
              </AppButton>
            </div>
          </div>

          <div v-if="pendingSummary?.result.input_conflicts?.length && canLogFeedback" class="inline-alert inline-alert--warning summary-input-conflict" role="alert">
            <span>{{ pendingSummary.result.input_conflicts.join('；') }}</span>
            <AppButton size="sm" :disabled="pastingSummary" @click="useOriginalLessonMetadata">按原文修正并保存</AppButton>
          </div>

          <p v-if="!summaryEvents.length" class="text-aux">暂无课堂总结记录。</p>
          <div v-else class="collapse-list">
            <LessonSummaryCard
              v-for="(event, index) in summaryEvents"
              :key="event.source_id"
              :event="event"
              :initially-expanded="index === 0"
              :deleting="deleting === event.source_id"
              :has-revision-in-progress="!!summaryRevision"
              :revision-action="summaryRevision?.id === event.source_id ? summaryRevision.action : undefined"
              @remove="deleteTimelineEvent(event)"
              @restructure="updateLessonSummary(event, 'restructure')"
              @correct="updateLessonSummary(event, 'correct')"
            />
          </div>
        </section>

        <!-- 教学计划 -->
        <section v-if="learningSub === 'all' || learningSub === 'plan'" class="surface-card panel-card">
          <div class="panel-head">
            <div class="title-inline">
              <h2 class="section-title">教学计划与调整记录</h2>
            </div>
          </div>
          <p v-if="planError" role="alert">{{ planError }} <AppButton size="sm" @click="refreshPlans">重试</AppButton></p>
          <TeachingPlanPanel v-else-if="history" :key="studentId" :student-id="studentId" :history="history" :subjects="detail.subjects ?? []" @refresh="refreshPlans" @references-changed="refreshPlanReferences" />
        </section>

        <section v-if="canMeet && (learningSub === 'all' || learningSub === 'comm')" class="surface-card panel-card">
          <div class="panel-head">
            <h2 class="section-title">家长会报告与会后记录</h2>
            <AppButton variant="primary" size="sm" @click="handleGenerateMeetingReport">生成家长会报告</AppButton>
          </div>
          <p v-if="meetingsUnavailable" class="text-aux">暂时无法加载家长会记录。<button class="inline-link-btn" @click="loadStudent(true)">重新加载</button></p>
          <p v-else-if="!meetingReports.length" class="text-aux">开会前生成学情报告，会后可在同一份报告中记录和修改会议内容。</p>
          <div v-for="(entry, index) in meetingReports" :key="entry.id" class="meeting-row">
            <div class="meeting-row__summary">
              <strong>{{ entry.meeting_date }} · {{ entry.kind === 'report' ? `${entry.report.subject}家长会报告` : entry.meeting.briefing ? '家长会报告' : '历史记录' }} #{{ meetingReports.length - index }}</strong>
              <span class="text-aux">{{ entry.kind === 'report'
                ? (entry.report.parent_sentiment || entry.report.parent_feedback || entry.report.agreed_actions || entry.report.next_follow_up_date ? '已记录总结' : '待补会后总结')
                : entry.meeting.transcript || '待补会后总结' }}</span>
            </div>
            <div class="meeting-row__actions">
              <RouterLink class="inline-link-btn" :to="{ path: `${profilePath}/meetings`, query: { report: entry.id } }">
                {{ entry.kind === 'report' || entry.meeting.briefing ? '查看报告' : '查看记录' }} →
              </RouterLink>
              <button
                v-if="entry.kind === 'legacy'"
                type="button"
                class="meeting-delete-btn"
                :disabled="deleting === entry.meeting.id"
                :aria-busy="deleting === entry.meeting.id"
                @click="deleteMeetingRecord(entry.meeting)"
              >
                <Trash2 :size="14" aria-hidden="true" />删除
              </button>
            </div>
          </div>
        </section>
      </section>

      <!-- ==================== TAB 4：续课管理 ==================== -->
      <div v-else-if="activeTab === 'renewal'" class="renewal-layout">
        <!-- 课包与课时概览（预留教务排课同步字段） -->
        <section class="surface-card panel-card renewal-packages">
            <div class="panel-head">
              <div>
                <div class="title-inline">
                  <h2 class="section-title">课包与课时概览</h2>
                </div>
                <p class="text-caption">提交课堂总结不会自动扣课；仅教务负责人、校区老板、大老板可新增或修正课包。</p>
              </div>
              <AppButton v-if="canEditPkg" size="sm" variant="primary" @click="openRecordDrawer('package')">
                <Plus :size="14" aria-hidden="true" />
                新增课包
              </AppButton>
            </div>

            <p v-if="!detail.packages?.length" class="text-aux">暂无课包记录。</p>
            <div v-else class="table-scroll">
              <table class="data-table pkg-table">
                <thead>
                  <tr>
                    <th>科目 / 课程</th>
                    <th>总课时</th>
                    <th>已消耗</th>
                    <th>剩余</th>
                    <th>预计结课</th>
                    <th>数据来源 / 同步</th>
                    <th v-if="canEditPkg" class="pkg-col-action">操作</th>
                  </tr>
                </thead>
                <tbody class="tabular-nums">
                  <tr v-for="pkg in detail.packages" :key="pkg.id">
                    <td class="font-medium">{{ pkg.subjects.join('、') }}</td>
                    <td>{{ pkg.total_lessons ?? '—' }}</td>
                    <td>{{ pkg.used_lessons ?? '—' }}</td>
                    <td>
                      <AppBadge :tone="packageTone(pkg)">{{ pkg.balance }} {{ pkg.unit }} · {{ packageWeeksText(pkg) }}</AppBadge>
                    </td>
                    <td>{{ pkg.expires_on || '待测算' }}</td>
                    <td class="text-caption">
                      {{ pkg.external_system || formatPackageSource(pkg.source) }}
                      <template v-if="pkg.last_synced_at"> · {{ formatShortDate(pkg.last_synced_at) }}</template>
                    </td>
                    <td v-if="canEditPkg" class="pkg-col-action">
                      <div class="pkg-row-actions">
                        <AppButton size="sm" variant="ghost" @click="openRecordDrawer('package', pkg)">修正</AppButton>
                        <AppButton size="sm" variant="danger" :loading="deleting === pkg.id" @click="deletePackageRecord(pkg)">删除</AppButton>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
        </section>

        <div class="renewal-bottom-grid">
          <!-- 历史续课记录与跟进 -->
          <section class="surface-card panel-card">
            <div class="panel-head">
              <div>
                <h2 class="section-title">历史续课记录与跟进</h2>
                <p class="text-caption">共 {{ renewalRecords.length }} 条记录</p>
              </div>
            </div>

            <div class="renewal-form">
              <div class="renewal-form__row">
                <input v-model="renewalForm.recordDate" type="date" class="form-input tabular-nums" aria-label="跟进日期" />
                <select v-model="renewalForm.stage" class="form-select" aria-label="续课阶段">
                  <option v-for="option in RENEWAL_RECORD_STAGE_OPTIONS" :key="option" :value="option">{{ option }}</option>
                </select>
                <select v-model="renewalForm.outcome" class="form-select" aria-label="跟进结果">
                  <option v-for="option in RENEWAL_OUTCOME_OPTIONS" :key="option" :value="option">{{ option }}</option>
                </select>
              </div>
              <textarea
                v-model="renewalForm.note"
                class="form-textarea"
                rows="2"
                placeholder="记录本次续课沟通重点、家长关切及下次约定…"
              />
              <div class="paste-box__foot">
                <span class="text-caption">保存后长期留存在续课管理中。</span>
                <AppButton size="sm" variant="secondary" :loading="savingRenewalRecord" @click="handleAddRenewalRecord">
                  保存续课跟进
                </AppButton>
              </div>
            </div>

            <p v-if="!renewalRecords.length" class="text-caption">暂无历史续课跟进记录。</p>
            <div v-else class="history-section">
              <div v-for="rec in renewalRecords" :key="rec.id" class="record-box">
                <div class="list-row__meta">
                  <span class="text-caption tabular-nums">{{ rec.record_date }}</span>
                  <AppBadge tone="neutral">{{ RENEWAL_STAGE_LABEL[rec.stage] || rec.stage }}</AppBadge>
                  <AppBadge :tone="rec.outcome === RENEWAL_OUTCOME_DONE ? 'success' : 'primary'">{{ rec.outcome }}</AppBadge>
                </div>
                <p class="text-aux prose-measure">{{ rec.note }}</p>
                <AppButton size="sm" variant="danger" :loading="deleting === rec.id" @click="deleteRenewalRecord(rec)">删除</AppButton>
              </div>
            </div>
          </section>

          <!-- 唯一一份 7 部分《续课分析报告》 -->
          <aside class="surface-card panel-card renewal-report-card">
            <div>
              <h2 class="section-title">《续课分析报告》</h2>
              <p class="text-caption renewal-report-card__desc">
                统一生成一份 7 部分完整报告，覆盖当前情况、学习成果、问题与下阶段课程建议。
              </p>
            </div>
            <AppButton size="sm" variant="primary" :loading="generatingRenewalReport" @click="handleGenerateRenewalReport">
              <Sparkles :size="14" aria-hidden="true" />
              {{ generatingRenewalReport ? '正在生成报告…' : '一键生成《续课分析报告》' }}
            </AppButton>

            <div class="history-section renewal-report-history">
              <div class="panel-head">
                <strong class="text-aux">历史报告（{{ renewalReports.length }}）</strong>
                <span v-if="renewalReports.length" class="text-caption">点击预览查看详情</span>
              </div>
              <p v-if="!renewalReports.length" class="text-caption">尚未生成报告。</p>
              <div v-for="rep in renewalReports" :key="rep.id" class="list-row">
                <div class="list-row__meta">
                  <span class="text-caption tabular-nums">{{ formatShortDate(rep.created_at) }}</span>
                </div>
                <div class="diagnostic-actions">
                  <AppButton size="sm" variant="secondary" @click="openRenewalPreview(rep)">预览报告</AppButton>
                  <AppButton size="sm" variant="danger" :loading="deleting === rep.id" @click="deleteRenewalReport(rep)">删除</AppButton>
                </div>
              </div>
            </div>
          </aside>
        </div>
      </div>
    </template>

    <!-- 原始记录详情抽屉 -->
    <AppDrawer :open="evidenceDrawerOpen" title="记录详情" width="560px" @close="evidenceDrawerOpen = false">
      <template v-if="activeEvent">
        <div class="list-row__meta">
          <AppBadge :tone="activeEvent.kind === 'feedback' ? 'primary' : 'neutral'">
            {{ TIMELINE_KIND_LABEL[activeEvent.kind] ?? activeEvent.kind }}
          </AppBadge>
          <span class="text-caption tabular-nums">{{ formatDateTime(activeEvent.occurred_at) }}</span>
          <span class="text-caption tabular-nums">编号 {{ activeEvent.source_id }}</span>
          <AppButton size="sm" variant="danger" :loading="deleting === activeEvent.source_id" @click="deleteTimelineEvent(activeEvent)">删除</AppButton>
        </div>
        <div class="surface-card panel-card">
          <strong class="text-aux">原始记录</strong>
          <p class="text-aux prose-measure">{{ activeEvent.raw_note || activeEvent.content || activeEvent.text }}</p>
          <p v-if="activeEvent.parent_feedback" class="text-aux"><strong>家长反馈：</strong>{{ activeEvent.parent_feedback }}</p>
        </div>
        <FeedbackCard v-if="activeEvent.parent_card || activeEvent.structured_tags" :card="activeEvent.parent_card" :tags="activeEvent.structured_tags" :status="activeEvent.status" :lesson-date="activeEvent.occurred_at.slice(0, 10)" />
        <div v-else-if="activeEvent.ai_analysis" class="surface-card panel-card">
          <strong class="text-aux">AI 自动分析</strong>
          <p class="text-aux"><strong>涉及内容：</strong>{{ activeEvent.ai_analysis.covered_topics_summary }}</p>
          <p class="text-aux"><strong>课堂表现：</strong>{{ activeEvent.ai_analysis.student_performance }}</p>
        </div>
      </template>
    </AppDrawer>

    <!-- 编辑基础资料抽屉 -->
    <StudentEditProfileDrawer
      v-if="detail"
      :open="editProfileOpen"
      :detail="detail"
      :campus-locked="campusLocked"
      @close="editProfileOpen = false"
      @saved="handleProfileSaved"
      @deleted="handleStudentDeleted"
    />

    <!-- 统一添加记录抽屉 -->
    <StudentRecordDrawer
      v-if="detail"
      :open="recordDrawerOpen"
      :mode="recordMode"
      :detail="detail"
      :editing-package="editingPackage"
      @close="recordDrawerOpen = false"
      @saved="handleRecordSaved"
    />

    <!-- 入学测评抽屉 -->
    <AssessmentLegacyDrawer
      v-if="detail"
      :key="detail.id"
      :open="legacyAssessOpen"
      :detail="detail"
      @close="legacyAssessOpen = false"
      @generated="handleDiagnosticGenerated"
      @draft-saved="loadStudent(true)"
    />

    <ExamFormModal
      v-if="detail"
      :open="examFormOpen"
      :today="session.today"
      :defaults="{ grade: detail.grade, school: detail.school, subjects: examSubject ? [examSubject] : detail.subjects ?? [] }"
      @close="examFormOpen = false"
      @saved="refreshExamRecords"
    />

    <AppModal :open="!!pdfPreview" title="学情诊断报告" width="980px" @close="pdfPreview = null">
      <DiagnosticPdfPreview v-if="pdfPreview" :report="pdfPreview" @open-full="openDiagnosticPreview">
        <template #actions>
          <AppButton size="sm" variant="danger" :loading="deleting === pdfPreview.id" @click="deleteDiagnostic(pdfPreview)">删除</AppButton>
        </template>
      </DiagnosticPdfPreview>
    </AppModal>

    <!-- 考试与《试卷分析报告》抽屉 -->
    <PaperAnalysisDrawer
      v-if="detail"
      :open="paperDrawerOpen"
      :initial-mode="paperMode"
      :name="detail.name"
      :rows="filteredExamRows"
      :timeline="timeline"
      :diagnostics="diagnosticReports"
      :student-id="detail.id"
      :exam="activeExamRow"
      :cell="activeExamCell"
      @close="paperDrawerOpen = false"
      @updated="refreshExamRecords"
    />

    <!-- 报告统一预览 / 打印弹窗 -->
    <ReportPreviewModal
      :open="reportModal.open"
      :title="reportModal.title"
      :subtitle="reportModal.subtitle"
      :mode="reportModal.mode"
      :html-content="reportModal.htmlContent"
      :markdown-content="reportModal.markdownContent"
      :sections="reportModal.sections"
      :evidence-refs="reportModal.evidenceRefs"
      @close="reportModal.open = false"
      @open-evidence="openEvidenceFromRef"
    >
      <template v-if="diagnosticPreview">
        <div v-if="!reportModal.htmlContent" class="modal-diag-bar no-print">
          <AppBadge :tone="diagnosticPreview.status === 'draft' ? 'warning' : 'success'">{{ diagnosticPreview.status === 'draft' ? '草稿待复核' : '已生成' }}</AppBadge>
          <a
            v-if="diagnosticPreview.pdf_available !== false" class="action-link"
            :href="diagnosticPreview.pdf_download_url || `/api/v1/students/${encodeURIComponent(diagnosticPreview.student_id)}/assessments/diagnostic-reports/${encodeURIComponent(diagnosticPreview.id)}/pdf?download=1`"
            download
          >下载 PDF</a>
          <a
            v-if="diagnosticPreview.pdf_available !== false" class="action-link"
            :href="diagnosticPreview.pdf_url || `/api/v1/students/${encodeURIComponent(diagnosticPreview.student_id)}/assessments/diagnostic-reports/${encodeURIComponent(diagnosticPreview.id)}/pdf?download=0`"
            target="_blank"
            rel="noopener noreferrer"
          >新窗口打开</a>
          <AppButton size="sm" variant="danger" :loading="deleting === diagnosticPreview.id" @click="deleteDiagnostic(diagnosticPreview)">删除</AppButton>
        </div>
        <DiagnosticResult v-if="!reportModal.htmlContent && isV3ReportJson(diagnosticPreview.report_json)" :result="diagnosticPreview.report_json!" :report="diagnosticPreview" />
      </template>
    </ReportPreviewModal>
  </PageShell>
</template>

<style src="@/styles/modules/student-detail.css" scoped></style>
