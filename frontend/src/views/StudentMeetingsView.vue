<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  ChevronDown,
  Download,
  ExternalLink,
  MessageSquare,
  Sparkles,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import ParentMeetingDisplay from '@/components/student/ParentMeetingDisplay.vue'
import ReportPreviewModal from '@/components/student/ReportPreviewModal.vue'
import { useRecordDeletion } from '@/components/student/useRecordDeletion'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  MeetingRecord,
  ParentMeetingGenerateInput,
  ParentMeetingGoal,
  ParentMeetingOptions,
  ParentMeetingRecord,
  ParentSentiment,
} from '@/types/api'
import { formatLegacyMeetingMarkdown, meetingGoalLabel } from '@/utils/parentMeetingMarkdown'

type HistoryEntry =
  | { kind: 'report'; id: string; meeting_date: string; created_at: string; report: ParentMeetingRecord }
  | { kind: 'legacy'; id: string; meeting_date: string; created_at: string; meeting: MeetingRecord }

type SentimentOption = {
  value: ParentSentiment
  label: string
  tone: 'success' | 'neutral' | 'warning' | 'danger'
}

const SENTIMENT_OPTIONS: SentimentOption[] = [
  { value: 'positive', label: '认可配合', tone: 'success' },
  { value: 'neutral', label: '平稳观望', tone: 'neutral' },
  { value: 'anxious', label: '焦虑担心', tone: 'warning' },
  { value: 'risk', label: '有异议', tone: 'danger' },
]

const SENTIMENT_MAP = Object.fromEntries(
  SENTIMENT_OPTIONS.map((item) => [item.value, item]),
) as Record<ParentSentiment, SentimentOption>

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const toast = useToastStore()
const { deleting, remove } = useRecordDeletion(() => studentId.value)

const studentId = computed(() => String(route.params.id || ''))
const loading = ref(true)
const generating = ref(false)
const saving = ref(false)
const savingLegacy = ref(false)
const error = ref<string | null>(null)
const partialError = ref<string | null>(null)
const studentName = ref('')
const options = ref<ParentMeetingOptions | null>(null)
const reports = ref<ParentMeetingRecord[]>([])
const legacyMeetings = ref<MeetingRecord[]>([])
const showGenerate = ref(false)
const demoMode = ref(false)
const expandedEntryId = ref('')
const materialsLoading = ref(false)
const materialsError = ref('')

// Minimalist minutes modal state
const minutesModalOpen = ref(false)
const minutesTarget = ref<ParentMeetingRecord | null>(null)
const minutesForm = reactive<{
  parent_sentiment: ParentSentiment | null
  parent_feedback: string
}>({
  parent_sentiment: null,
  parent_feedback: '',
})

// Legacy notes modal state
const legacyModalOpen = ref(false)
const legacyTarget = ref<MeetingRecord | null>(null)
const legacyNotes = ref('')

// HTML report preview modal state
const previewModal = reactive<{
  open: boolean
  loading: boolean
  title: string
  subtitle: string
  htmlContent: string | null
  markdownContent: string | null
  downloadFilename: string
  openUrl: string | null
  variant: 'parent' | 'teacher' | 'legacy'
  report: ParentMeetingRecord | null
}>({
  open: false,
  loading: false,
  title: '',
  subtitle: '',
  htmlContent: null,
  markdownContent: null,
  downloadFilename: '家长会报告.html',
  openUrl: null,
  variant: 'parent',
  report: null,
})

const generationForm = reactive<ParentMeetingGenerateInput>({
  subject: '',
  plan_id: null,
  date_range: 'last_30_days',
  date_from: '',
  date_to: '',
  meeting_goal: 'routine_care',
  internal_note: '',
  selected_assessment_ids: [],
  selected_plan_ids: [],
  selected_summary_ids: [],
  selected_exam_ids: [],
})

/** Deduplicate by meeting_date (1 accordion bar per day). Prefer dual AI report over legacy. */
const historyEntries = computed<HistoryEntry[]>(() => {
  const byDate = new Map<string, HistoryEntry>()
  const sortedReports = [...reports.value].sort(
    (a, b) => b.meeting_date.localeCompare(a.meeting_date) || (b.created_at || '').localeCompare(a.created_at || ''),
  )
  for (const report of sortedReports) {
    if (!byDate.has(report.meeting_date)) {
      byDate.set(report.meeting_date, {
        kind: 'report',
        id: report.id,
        meeting_date: report.meeting_date,
        created_at: report.created_at || report.meeting_date,
        report,
      })
    }
  }
  const sortedLegacy = [...legacyMeetings.value]
    .filter((meeting) => meeting.briefing || meeting.transcript)
    .sort(
      (a, b) => b.meeting_date.localeCompare(a.meeting_date) || (b.created_at || '').localeCompare(a.created_at || ''),
    )
  for (const meeting of sortedLegacy) {
    if (!byDate.has(meeting.meeting_date)) {
      byDate.set(meeting.meeting_date, {
        kind: 'legacy',
        id: meeting.id,
        meeting_date: meeting.meeting_date,
        created_at: meeting.created_at || meeting.meeting_date,
        meeting,
      })
    }
  }
  return [...byDate.values()].sort(
    (left, right) => right.meeting_date.localeCompare(left.meeting_date)
      || right.created_at.localeCompare(left.created_at),
  )
})

const selectedEntry = computed(() => historyEntries.value.find((item) => item.id === expandedEntryId.value) ?? null)
const requestedReportMissing = computed(() => typeof route.query.report === 'string'
  && Boolean(route.query.report) && !selectedEntry.value)

const dualReportCount = computed(() => historyEntries.value.filter((item) => item.kind === 'report').length)
const reviewedCount = computed(() => historyEntries.value.filter((entry) => isEntryReviewed(entry)).length)
const hasTodayReport = computed(() => Boolean(
  options.value?.today && reports.value.some((item) => item.meeting_date === (generationForm.meeting_date || options.value?.today)),
))

const materialCounts = computed(() => ({
  assessments: options.value?.assessments.length ?? 0,
  plans: options.value?.selectable_plans.length ?? 0,
  summaries: options.value?.summaries.length ?? 0,
  exams: options.value?.exams.length ?? 0,
}))

const dirtyMinutes = computed(() => {
  const report = minutesTarget.value
  if (!minutesModalOpen.value || !report) return false
  return minutesForm.parent_sentiment !== report.parent_sentiment
    || minutesForm.parent_feedback !== (report.parent_feedback || '')
})

const dirtyLegacy = computed(() => legacyModalOpen.value && legacyNotes.value !== (legacyTarget.value?.transcript ?? ''))

const legacyDiscussion = computed(() => {
  const meeting = legacyTarget.value
  if (!meeting) return []
  return [
    ...(meeting.briefing?.suggestions ?? []).filter((item) => !item.includes('承诺')),
    ...(meeting.briefing?.recent_performance ?? []).slice(0, 2).map((item) =>
      `${item.occurred_on} ${item.subject} · ${item.topic}`,
    ),
  ].slice(0, 3)
})

const goalCards: { value: ParentMeetingGoal; title: string; detail: string }[] = [
  { value: 'routine_care', title: '日常维系', detail: '回顾学习过程，巩固家长信任' },
  { value: 'post_exam_recovery', title: '考后止损', detail: '核对考试与课堂证据，梳理下一步' },
  { value: 'renewal_prep', title: '续费铺垫', detail: '基于阶段变化说明后续学习安排' },
]

function reportPeriodFor(report: ParentMeetingRecord) {
  return report.request.date_range === 'all'
    ? `全部历史 · 截至 ${report.source_summary.period_end}`
    : `${report.source_summary.period_start} 至 ${report.source_summary.period_end}`
}

function shortTime(value: string) {
  const match = value?.match(/T(\d{2}:\d{2})/)
  return match ? match[1] : ''
}

function hasMinutes(report: ParentMeetingRecord) {
  return Boolean(
    report.parent_sentiment
    || report.parent_feedback.trim(),
  )
}

function hasLegacyMinutesOnly(report: ParentMeetingRecord) {
  return !hasMinutes(report) && Boolean(report.agreed_actions?.trim() || report.next_follow_up_date)
}

function isEntryReviewed(entry: HistoryEntry) {
  return entry.kind === 'report'
    ? hasMinutes(entry.report) || hasLegacyMinutesOnly(entry.report)
    : Boolean(entry.meeting.transcript?.trim())
}

function parentSummaryLines(report: ParentMeetingRecord) {
  const parent = report.parent_report
  const parts: string[] = [`周期 ${reportPeriodFor(report)}`]
  if (parent.exam_score !== null && parent.exam_score !== undefined && parent.full_score) {
    parts.push(`成绩 ${parent.exam_score} / ${parent.full_score}`)
  } else if (parent.lesson_count != null) {
    parts.push(`课堂 ${parent.lesson_count} 次`)
  }
  const topicCount = parent.topic_mastery.length || parent.focus_topics.length
  if (topicCount) parts.push(`覆盖 ${topicCount} 专题`)
  const selected = report.source_summary.selected_materials
  if (selected) {
    const total = selected.assessment_count + selected.plan_count + selected.summary_count + selected.exam_count
    if (total) parts.push(`纳入 ${total} 项素材`)
  }
  const topics = parent.focus_topics.slice(0, 3).join(' · ')
  return { metrics: parts.join(' · '), secondary: topics || parent.stage_summary || '' }
}

function teacherSummaryLines(report: ParentMeetingRecord) {
  const brief = report.teacher_brief
  const issues = brief.translations.map((item) => item.learning_issue).filter(Boolean).slice(0, 3)
  const line1 = issues.length
    ? `主要卡点：${issues.join('、')}`
    : brief.strategy || '含会前沟通策略、控场剧本与异议回应'
  const hints: string[] = []
  if (brief.package_overview) hints.push(brief.package_overview)
  if (brief.check_items.length) hints.push(`${brief.check_items.length} 项会前核查`)
  if (brief.objections.length) hints.push(`${brief.objections.length} 张异议拆弹卡`)
  return { primary: line1, secondary: hints.join(' · ') }
}

function legacySummaryLine(meeting: MeetingRecord) {
  const briefing = meeting.briefing
  if (!briefing) return '早期记录未保存结构化报告内容'
  return briefing.baseline_comparison || briefing.habit_changes || '早期单版家长会报告，可点击查看详情或补生成双版报告'
}

function pdfUrl(report: ParentMeetingRecord, variant: 'parent' | 'teacher') {
  return api.getParentMeetingPdfUrl(studentId.value, report.id, variant)
}

function confirmDiscardDirty() {
  const dirty = dirtyMinutes.value || dirtyLegacy.value
  return !saving.value && !savingLegacy.value && (!dirty || window.confirm('会后总结尚未保存，确定放弃修改？'))
}

async function toggleEntry(id: string) {
  const next = expandedEntryId.value === id ? '' : id
  const query = { ...route.query }
  if (next) query.report = next
  else delete query.report
  const failure = await router.replace({ query })
  if (failure) return
  expandedEntryId.value = next
}

watch(() => route.query.report, (reportId, previousId) => {
  if (reportId === previousId) return
  if (typeof reportId === 'string' && reportId) {
    expandedEntryId.value = historyEntries.value.some((item) => item.id === reportId) ? reportId : ''
  } else {
    expandedEntryId.value = ''
  }
})

function openMinutesModal(report: ParentMeetingRecord) {
  minutesTarget.value = report
  minutesForm.parent_sentiment = report.parent_sentiment
  minutesForm.parent_feedback = report.parent_feedback || ''
  minutesModalOpen.value = true
}

function closeMinutesModal() {
  if (dirtyMinutes.value && !window.confirm('会后总结尚未保存，确定关闭？')) return
  minutesModalOpen.value = false
  minutesTarget.value = null
}

function openLegacyModal(meeting: MeetingRecord) {
  legacyTarget.value = meeting
  legacyNotes.value = meeting.transcript ?? ''
  legacyModalOpen.value = true
}

function closeLegacyModal() {
  if (dirtyLegacy.value && !window.confirm('会后记录尚未保存，确定关闭？')) return
  legacyModalOpen.value = false
  legacyTarget.value = null
}

function quoteLegacyReport() {
  const outline = legacyDiscussion.value.map((line) => `· ${line}`).join('\n')
  legacyNotes.value = [legacyNotes.value.trimEnd(), `本次报告要点\n${outline}`, '家长反馈与教学调整\n'].filter(Boolean).join('\n\n')
}

function selectAll(
  field: 'selected_assessment_ids' | 'selected_plan_ids' | 'selected_summary_ids' | 'selected_exam_ids',
  ids: string[],
) {
  generationForm[field] = [...ids]
}

function selectDefaults() {
  generationForm.selected_assessment_ids = options.value?.assessments.filter((item) => item.selected_by_default).map((item) => item.id) ?? []
  generationForm.selected_plan_ids = options.value?.selectable_plans.filter((item) => item.selected_by_default).map((item) => item.id) ?? []
  generationForm.selected_summary_ids = options.value?.summaries.filter((item) => item.selected_by_default).map((item) => item.id) ?? []
  generationForm.selected_exam_ids = options.value?.exams.filter((item) => item.selected_by_default).map((item) => item.id) ?? []
}

function openGenerateFromLegacy(meeting: MeetingRecord) {
  if (options.value) {
    const meetingSubject = meeting.briefing?.recent_performance?.[0]?.subject
    if (meetingSubject && options.value.subjects.includes(meetingSubject)) {
      generationForm.subject = meetingSubject
      void loadMaterialsForSubject(meetingSubject)
    }
    generationForm.meeting_date = meeting.meeting_date
  }
  const snippet = (meeting.transcript || '').trim().slice(0, 400)
  generationForm.internal_note = snippet ? `参考 ${meeting.meeting_date} 既有家长会记录：${snippet}` : ''
  showGenerate.value = true
}

function safeFilename(raw: string) {
  return raw.replace(/[\\/:*?"<>|]/g, '_')
}

async function openHtmlPreview(report: ParentMeetingRecord, variant: 'parent' | 'teacher') {
  const label = variant === 'parent' ? '家长版报告' : '教师内部版内参'
  previewModal.open = true
  previewModal.loading = true
  previewModal.variant = variant
  previewModal.report = report
  previewModal.title = `${studentName.value || studentId.value} · ${report.meeting_date} ${label}`
  previewModal.subtitle = variant === 'parent'
    ? `面向家长展示 · 周期 ${reportPeriodFor(report)}`
    : `内部控场资料 · ${meetingGoalLabel(report.meeting_goal)} · 仅限班主任与教研查看`
  previewModal.htmlContent = null
  previewModal.markdownContent = null
  previewModal.openUrl = api.getParentMeetingHtmlUrl(studentId.value, report.id, variant)
  previewModal.downloadFilename = safeFilename(`${studentName.value || studentId.value}-${report.meeting_date}-${report.subject}-${label}.html`)
  try {
    previewModal.htmlContent = await api.getParentMeetingHtml(studentId.value, report.id, variant)
  } catch (err) {
    previewModal.open = false
    toast.danger(err instanceof Error ? err.message : '加载报告 HTML 失败')
  } finally {
    previewModal.loading = false
  }
}

function openLegacyPreview(meeting: MeetingRecord) {
  previewModal.open = true
  previewModal.loading = false
  previewModal.variant = 'legacy'
  previewModal.report = null
  previewModal.title = `${studentName.value || studentId.value} · ${meeting.meeting_date} 既有家长会报告`
  previewModal.subtitle = '早期单版记录'
  previewModal.htmlContent = null
  previewModal.markdownContent = formatLegacyMeetingMarkdown(meeting)
  previewModal.openUrl = null
}

function openDemoFromModal() {
  if (!previewModal.report) return
  previewModal.open = false
  demoMode.value = true
  document.body.classList.add('meeting-parent-demo')
}

function leaveDemoMode() {
  demoMode.value = false
  document.body.classList.remove('meeting-parent-demo')
}

function onDemoKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') leaveDemoMode()
}

async function handleDeleteReport(report: ParentMeetingRecord) {
  const label = `${report.meeting_date} 家长会报告（含家长版、教师内部版及会后总结）`
  const ok = await remove(report.id, label, (id) => api.deleteParentMeetingReport(id, report.id))
  if (!ok) return
  reports.value = reports.value.filter((item) => item.id !== report.id)
  if (expandedEntryId.value === report.id) {
    expandedEntryId.value = historyEntries.value[0]?.id ?? ''
  }
  if (previewModal.report?.id === report.id) previewModal.open = false
}

onBeforeRouteLeave(confirmDiscardDirty)
onBeforeRouteUpdate(confirmDiscardDirty)

async function loadMeetings() {
  if (!studentId.value) return
  loading.value = true
  error.value = null
  partialError.value = null
  try {
    if (!session.me) await session.loadMe()
    const [reportResult, legacyResult, optionResult] = await Promise.allSettled([
      api.getParentMeetingReports(studentId.value),
      api.getStudentMeetings(studentId.value),
      api.getParentMeetingOptions(studentId.value),
    ])
    if (reportResult.status === 'rejected' && legacyResult.status === 'rejected') {
      throw reportResult.reason
    }
    if (reportResult.status === 'fulfilled') {
      reports.value = reportResult.value
    } else {
      reports.value = []
      const reason = reportResult.reason instanceof Error ? reportResult.reason.message : '接口异常'
      partialError.value = `AI 双版报告列表加载失败（${reason}），当前仅展示既有家长会记录。`
      toast.danger('AI 双版报告加载失败，请重试')
    }
    legacyMeetings.value = legacyResult.status === 'fulfilled' ? legacyResult.value.meetings : []
    options.value = optionResult.status === 'fulfilled' ? optionResult.value : null

    const detail = await api.getStudentDetail(studentId.value).catch(() => null)
    studentName.value = detail?.name ?? ''

    if (options.value) {
      const preferredSubject = options.value.subjects.find((subject) => subject !== '全科')
      generationForm.subject = preferredSubject ?? '全科'
      generationForm.meeting_date = options.value.today
      await loadMaterialsForSubject(generationForm.subject)
    }

    const requestedId = typeof route.query.report === 'string' ? route.query.report : ''
    if (requestedId) {
      expandedEntryId.value = historyEntries.value.some((item) => item.id === requestedId) ? requestedId : ''
    } else {
      expandedEntryId.value = historyEntries.value[0]?.id ?? ''
    }

    if (route.query.configure === '1') {
      showGenerate.value = true
      const query = { ...route.query }
      delete query.configure
      await router.replace({ query })
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载家长会报告失败'
  } finally {
    loading.value = false
  }
}

async function loadMaterialsForSubject(subject: string) {
  if (!subject) return
  const currentStudentId = studentId.value
  materialsLoading.value = true
  materialsError.value = ''
  try {
    const result = await api.getParentMeetingOptions(currentStudentId, subject)
    if (studentId.value !== currentStudentId || generationForm.subject !== subject) return
    options.value = result
    selectDefaults()
  } catch (err) {
    materialsError.value = err instanceof Error ? err.message : '读取可选素材失败'
  } finally {
    materialsLoading.value = false
  }
}

function changeSubject(event: Event) {
  generationForm.subject = (event.target as HTMLSelectElement).value
  void loadMaterialsForSubject(generationForm.subject)
}

async function generateReport() {
  if (!options.value || generating.value) return
  generating.value = true
  try {
    const payload: ParentMeetingGenerateInput = {
      ...generationForm,
      plan_id: generationForm.plan_id || null,
      date_from: generationForm.date_range === 'custom' ? generationForm.date_from || null : null,
      date_to: generationForm.date_range === 'custom' ? generationForm.date_to || null : null,
    }
    const result = await api.generateParentMeetingReport(studentId.value, payload)
    // Upsert by (id / meeting_date) so same-day regeneration overwrites in place
    reports.value = [
      result.report,
      ...reports.value.filter(
        (item) => item.id !== result.report.id && item.meeting_date !== result.report.meeting_date,
      ),
    ].sort((left, right) => right.meeting_date.localeCompare(left.meeting_date)
      || (right.created_at || '').localeCompare(left.created_at || ''))
    expandedEntryId.value = result.report.id
    showGenerate.value = false
    await router.replace({ query: { report: result.report.id } })
    toast.success(result.mode === 'llm' ? '双版家长会报告已生成（同日已覆盖更新）' : '已根据现有档案更新家长会报告')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '生成家长会报告失败')
  } finally {
    generating.value = false
  }
}

async function saveMinutes() {
  const report = minutesTarget.value
  if (!report || saving.value) return
  saving.value = true
  try {
    const saved = await api.saveParentMeetingMinutes(studentId.value, report.id, {
      expected_updated_at: report.minutes_updated_at,
      parent_sentiment: minutesForm.parent_sentiment,
      parent_feedback: minutesForm.parent_feedback,
    })
    const index = reports.value.findIndex((item) => item.id === saved.id)
    if (index >= 0) reports.value[index] = saved
    minutesModalOpen.value = false
    minutesTarget.value = null
    toast.success('会后沟通总结已保存')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存会后沟通总结失败')
  } finally {
    saving.value = false
  }
}

async function saveLegacyMemory() {
  const meeting = legacyTarget.value
  const value = legacyNotes.value.trim()
  if (!meeting || !value || savingLegacy.value) return
  savingLegacy.value = true
  try {
    const saved = await api.saveMeetingMemory(studentId.value, meeting, value)
    const index = legacyMeetings.value.findIndex((item) => item.id === saved.id)
    if (index >= 0) legacyMeetings.value[index] = saved
    legacyModalOpen.value = false
    legacyTarget.value = null
    toast.success('会后记录已保存')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存会后记录失败')
  } finally {
    savingLegacy.value = false
  }
}

watch(demoMode, (active) => {
  if (active) window.addEventListener('keydown', onDemoKeydown)
  else window.removeEventListener('keydown', onDemoKeydown)
})

onBeforeUnmount(leaveDemoMode)
onMounted(loadMeetings)
</script>

<template>
  <PageShell class="meetings-page">
    <RouterLink class="back-link no-print" :to="`/students/${encodeURIComponent(studentId)}#learning`">
      <ArrowLeft :size="15" /> 返回学生详情
    </RouterLink>

    <StatePanel v-if="loading" mode="loading" title="正在加载家长会报告…" />
    <StatePanel v-else-if="error" mode="error" title="加载失败" :description="error" @retry="loadMeetings" />
    <template v-else>
      <header class="page-head no-print">
        <div>
          <span class="eyebrow">学习过程 · 家长会</span>
          <h1 class="page-title">{{ studentName || studentId }} · 学情沟通</h1>
          <p v-if="historyEntries.length" class="page-subtitle">
            共 {{ historyEntries.length }} 天记录 · {{ dualReportCount }} 天已出 AI 双报告 · {{ reviewedCount }} 天已完成复盘
          </p>
        </div>
        <div class="head-actions">
          <AppButton variant="primary" size="sm" :disabled="!options || materialsLoading" @click="showGenerate = true">
            <Sparkles :size="15" />生成家长会报告
          </AppButton>
        </div>
      </header>

      <div v-if="partialError" class="partial-alert no-print" role="alert">
        <AlertTriangle :size="16" />
        <span>{{ partialError }}</span>
        <AppButton variant="secondary" size="sm" @click="loadMeetings">重试加载</AppButton>
      </div>

      <StatePanel
        v-if="!historyEntries.length"
        mode="empty"
        title="还没有家长会记录"
        description="先配置会议目的和学习素材，再生成家长版报告与教师/内部版报告。"
      />
      <StatePanel
        v-else-if="requestedReportMissing"
        mode="error"
        title="找不到这次家长会，请核对记录"
        description="当前链接对应的记录不存在或已被清理，可返回全部家长会列表查看。"
        @retry="router.replace({ query: {} })"
      />

      <section v-else class="meeting-accordion-list" aria-label="家长会记录列表">
        <article
          v-for="(entry, index) in historyEntries"
          :key="entry.id"
          :class="['accordion-row surface-card', { 'accordion-row--expanded': selectedEntry?.id === entry.id }]"
        >
          <div class="accordion-row__bar">
            <button
              type="button"
              class="accordion-row__trigger"
              :aria-expanded="selectedEntry?.id === entry.id"
              @click="toggleEntry(entry.id)"
            >
              <span class="accordion-row__left">
                <span class="row-index">{{ String(historyEntries.length - index).padStart(2, '0') }}</span>
                <span class="row-date-group">
                  <strong class="row-date">{{ entry.meeting_date }}</strong>
                  <span v-if="shortTime(entry.created_at)" class="row-time">{{ shortTime(entry.created_at) }}</span>
                </span>
                <span class="row-subject">
                  {{ entry.kind === 'report' ? entry.report.subject : '历史档案' }}
                </span>
                <span v-if="entry.kind === 'report'" class="row-tag row-tag--ai">AI 双报告</span>
                <span v-else class="row-tag row-tag--legacy">既有记录</span>
                <span v-if="entry.kind === 'report'" class="row-tag row-tag--goal">
                  {{ meetingGoalLabel(entry.report.meeting_goal) }}
                </span>
                <span :class="['row-tag', isEntryReviewed(entry) ? 'row-tag--done' : 'row-tag--pending']">
                  {{ isEntryReviewed(entry) ? '已完成复盘' : '待补会后总结' }}
                </span>
              </span>
              <span class="accordion-row__right">
                <ChevronDown
                  :size="18"
                  :class="['row-chevron', { 'row-chevron--open': selectedEntry?.id === entry.id }]"
                />
              </span>
            </button>
          </div>

          <!-- 展开区：3 条紧凑结构化子条（禁止直接内嵌平铺整张海报） -->
          <div v-if="selectedEntry?.id === entry.id && entry.kind === 'report'" class="accordion-row__sublist">
            <!-- 1. 家长版报告 -->
            <article class="paper-report-row">
              <div class="paper-report-row__info">
                <div class="paper-report-row__title">
                  <strong class="paper-report-row__name">家长版报告</strong>
                  <AppBadge tone="success">家长可见</AppBadge>
                  <AppBadge tone="neutral">{{ entry.report.subject }}</AppBadge>
                </div>
                <div class="paper-report-row__summary text-caption">
                  <span class="tabular-nums">{{ parentSummaryLines(entry.report).metrics }}</span>
                </div>
                <div v-if="parentSummaryLines(entry.report).secondary" class="paper-report-row__desc text-caption">
                  {{ parentSummaryLines(entry.report).secondary }}
                </div>
              </div>
              <div class="paper-report-row__actions">
                <button
                  type="button"
                  class="paper-report-link paper-report-link--primary"
                  @click="openHtmlPreview(entry.report, 'parent')"
                >
                  <ExternalLink :size="14" aria-hidden="true" />查看 HTML
                </button>
                <a class="paper-report-link" :href="pdfUrl(entry.report, 'parent')" download>
                  <Download :size="14" aria-hidden="true" />下载 PDF
                </a>
                <AppButton
                  variant="danger"
                  size="sm"
                  :loading="deleting === entry.report.id"
                  @click="handleDeleteReport(entry.report)"
                >
                  删除
                </AppButton>
              </div>
            </article>

            <!-- 2. 教师/内部版报告 -->
            <article class="paper-report-row paper-report-row--internal">
              <div class="paper-report-row__info">
                <div class="paper-report-row__title">
                  <strong class="paper-report-row__name">教师/内部版报告</strong>
                  <AppBadge tone="warning">内部控场</AppBadge>
                  <AppBadge tone="neutral">{{ meetingGoalLabel(entry.report.meeting_goal) }}</AppBadge>
                </div>
                <div class="paper-report-row__summary text-caption">
                  <span>{{ teacherSummaryLines(entry.report).primary }}</span>
                </div>
                <div v-if="teacherSummaryLines(entry.report).secondary" class="paper-report-row__desc text-caption">
                  {{ teacherSummaryLines(entry.report).secondary }}
                </div>
              </div>
              <div class="paper-report-row__actions">
                <button
                  type="button"
                  class="paper-report-link paper-report-link--primary"
                  @click="openHtmlPreview(entry.report, 'teacher')"
                >
                  <ExternalLink :size="14" aria-hidden="true" />查看 HTML
                </button>
                <a class="paper-report-link" :href="pdfUrl(entry.report, 'teacher')" download>
                  <Download :size="14" aria-hidden="true" />下载 PDF
                </a>
                <AppButton
                  variant="danger"
                  size="sm"
                  :loading="deleting === entry.report.id"
                  @click="handleDeleteReport(entry.report)"
                >
                  删除
                </AppButton>
              </div>
            </article>

            <!-- 3. 会后沟通总结 -->
            <article class="paper-report-row paper-report-row--minutes">
              <div class="paper-report-row__info">
                <div class="paper-report-row__title">
                  <strong class="paper-report-row__name">会后沟通总结</strong>
                  <AppBadge
                    v-if="entry.report.parent_sentiment && SENTIMENT_MAP[entry.report.parent_sentiment]"
                    :tone="SENTIMENT_MAP[entry.report.parent_sentiment].tone"
                  >
                    {{ SENTIMENT_MAP[entry.report.parent_sentiment].label }}
                  </AppBadge>
                  <AppBadge v-else-if="hasMinutes(entry.report)" tone="success">已填写</AppBadge>
                  <AppBadge v-else-if="hasLegacyMinutesOnly(entry.report)" tone="neutral">含历史纪要</AppBadge>
                  <AppBadge v-else tone="warning">待补充</AppBadge>
                </div>
                <div class="paper-report-row__desc text-caption">
                  <template v-if="entry.report.parent_feedback.trim()">
                    {{ entry.report.parent_feedback.trim() }}
                  </template>
                  <template v-else-if="hasLegacyMinutesOnly(entry.report)">
                    {{ entry.report.agreed_actions || '可补充家长态度与意见反馈' }}
                  </template>
                  <template v-else>
                    点击右侧「填写」记录家长态度与意见反馈
                  </template>
                </div>
              </div>
              <div class="paper-report-row__actions">
                <AppButton variant="secondary" size="sm" @click="openMinutesModal(entry.report)">
                  <MessageSquare :size="14" aria-hidden="true" />
                  {{ hasMinutes(entry.report) ? '编辑' : '填写' }}
                </AppButton>
              </div>
            </article>
          </div>

          <!-- 既有历史记录展开区：紧凑子条 -->
          <div v-else-if="selectedEntry?.id === entry.id && entry.kind === 'legacy'" class="accordion-row__sublist">
            <article class="paper-report-row">
              <div class="paper-report-row__info">
                <div class="paper-report-row__title">
                  <strong class="paper-report-row__name">历史单版报告</strong>
                  <AppBadge tone="neutral">早期档案</AppBadge>
                </div>
                <div class="paper-report-row__desc text-caption">
                  {{ legacySummaryLine(entry.meeting) }}
                </div>
              </div>
              <div class="paper-report-row__actions">
                <button
                  v-if="entry.meeting.briefing"
                  type="button"
                  class="paper-report-link paper-report-link--primary"
                  @click="openLegacyPreview(entry.meeting)"
                >
                  <ExternalLink :size="14" aria-hidden="true" />查看报告
                </button>
                <AppButton
                  variant="secondary"
                  size="sm"
                  :disabled="!options || materialsLoading"
                  @click="openGenerateFromLegacy(entry.meeting)"
                >
                  <Sparkles :size="14" aria-hidden="true" />基于此补生成
                </AppButton>
              </div>
            </article>

            <article class="paper-report-row paper-report-row--minutes">
              <div class="paper-report-row__info">
                <div class="paper-report-row__title">
                  <strong class="paper-report-row__name">会后沟通总结</strong>
                  <AppBadge :tone="entry.meeting.transcript?.trim() ? 'success' : 'warning'">
                    {{ entry.meeting.transcript?.trim() ? '已填写' : '待补充' }}
                  </AppBadge>
                </div>
                <div class="paper-report-row__desc text-caption">
                  {{ entry.meeting.transcript?.trim() || '点击右侧「填写」补充沟通反馈与教学安排' }}
                </div>
              </div>
              <div class="paper-report-row__actions">
                <AppButton variant="secondary" size="sm" @click="openLegacyModal(entry.meeting)">
                  <MessageSquare :size="14" aria-hidden="true" />
                  {{ entry.meeting.transcript?.trim() ? '编辑记录' : '填写' }}
                </AppButton>
              </div>
            </article>
          </div>
        </article>
      </section>
    </template>

    <!-- 极简「会后沟通总结」表单弹窗 -->
    <AppModal
      :open="minutesModalOpen"
      :title="minutesTarget ? `会后沟通总结 · ${minutesTarget.meeting_date}` : '会后沟通总结'"
      width="540px"
      @close="closeMinutesModal"
    >
      <div class="minimal-form">
        <div class="minimal-field">
          <span class="field-label">家长态度</span>
          <div class="sentiment-options" role="radiogroup" aria-label="家长态度">
            <label
              v-for="item in SENTIMENT_OPTIONS"
              :key="item.value"
              :class="['sentiment-choice', `sentiment-choice--${item.value}`, { checked: minutesForm.parent_sentiment === item.value }]"
            >
              <input
                v-model="minutesForm.parent_sentiment"
                type="radio"
                name="parent-sentiment"
                :value="item.value"
              />
              {{ item.label }}
            </label>
          </div>
        </div>

        <div class="minimal-field">
          <label class="field-label" for="parent-feedback">家长意见与反馈</label>
          <textarea
            id="parent-feedback"
            v-model="minutesForm.parent_feedback"
            class="form-textarea"
            rows="4"
            maxlength="4000"
            placeholder="简洁记录家长认可的地方、关注点或具体建议。"
          />
        </div>
      </div>
      <template #footer>
        <AppButton variant="ghost" :disabled="saving" @click="closeMinutesModal">取消</AppButton>
        <AppButton variant="primary" :loading="saving" @click="saveMinutes">保存总结</AppButton>
      </template>
    </AppModal>

    <!-- 既有历史记录编辑弹窗 -->
    <AppModal
      :open="legacyModalOpen"
      :title="legacyTarget ? `会后记录 · ${legacyTarget.meeting_date}` : '会后记录'"
      width="560px"
      @close="closeLegacyModal"
    >
      <div class="minimal-form">
        <div v-if="legacyDiscussion.length && !legacyNotes" class="legacy-quote-bar">
          <AppButton variant="secondary" size="sm" @click="quoteLegacyReport">引用本次报告要点</AppButton>
        </div>
        <textarea
          v-model="legacyNotes"
          class="form-textarea"
          aria-label="会后记录"
          maxlength="12000"
          rows="7"
          placeholder="记录本次沟通反馈与教学安排"
        />
      </div>
      <template #footer>
        <AppButton variant="ghost" :disabled="savingLegacy" @click="closeLegacyModal">取消</AppButton>
        <AppButton variant="primary" :loading="savingLegacy" :disabled="!legacyNotes.trim()" @click="saveLegacyMemory">
          保存会后记录
        </AppButton>
      </template>
    </AppModal>

    <!-- 生成双版报告配置弹窗 -->
    <AppModal :open="showGenerate" title="生成家长会报告" width="880px" @close="showGenerate = false">
      <div class="generate-form">
        <p v-if="hasTodayReport" class="overwrite-notice">
          当前日期已有家长会报告，重新生成将覆盖更新该日期的 AI 双版报告（已填写的会后沟通总结会自动保留）。
        </p>
        <div class="generate-basic-grid">
          <label class="field-label" for="meeting-subject">报告科目</label>
          <select id="meeting-subject" :value="generationForm.subject" class="form-select" @change="changeSubject">
            <option v-for="subject in options?.subjects ?? []" :key="subject" :value="subject">{{ subject }}</option>
          </select>
          <span class="field-label">本次会议目的</span>
          <div class="goal-cards">
            <label v-for="item in goalCards" :key="item.value" :class="['goal-card', { chosen: generationForm.meeting_goal === item.value }]">
              <input v-model="generationForm.meeting_goal" type="radio" name="meeting-goal" :value="item.value" />
              <span><strong>{{ item.title }}</strong><small>{{ item.detail }}</small></span>
            </label>
          </div>
        </div>
        <label class="field-label" for="meeting-internal-note">班主任内部备注</label>
        <textarea
          id="meeting-internal-note"
          v-model="generationForm.internal_note"
          class="form-textarea"
          rows="2"
          maxlength="2000"
          placeholder="补充班主任会前关注点或沟通安排"
        />
        <p class="privacy-hint">仅用于教师/内部版报告，绝不进入家长版报告。</p>
        <p v-if="materialsLoading" class="material-loading">正在读取该科目可用素材…</p>
        <p v-else-if="materialsError" class="material-error" role="alert">
          {{ materialsError }}
          <button type="button" @click="loadMaterialsForSubject(generationForm.subject)">重新读取</button>
        </p>
        <div v-else class="material-picker">
          <p class="material-picker__note">已按上次家长会自动勾选新增记录，可手动调整。选择入学测评后，报告会结合本阶段记录呈现起点与进展。</p>
          <details open class="material-group">
            <summary>① 入学测评 <span>{{ generationForm.selected_assessment_ids?.length ?? 0 }} / {{ materialCounts.assessments }}</span></summary>
            <div v-if="options?.assessments.length" class="material-choices">
              <label v-for="item in options.assessments" :key="item.id" class="material-choice">
                <input v-model="generationForm.selected_assessment_ids" type="checkbox" :value="item.id" />
                <span><strong>{{ item.date || '日期未记录' }} · 入学测评</strong><small>{{ item.summary }}</small></span>
                <em v-if="item.added_since_last_meeting">上次会后新增</em>
              </label>
            </div>
            <p v-else class="text-caption">暂无入学测评记录。</p>
          </details>
          <details open class="material-group">
            <summary>② 教学计划与调整记录 <span>{{ generationForm.selected_plan_ids?.length ?? 0 }} / {{ materialCounts.plans }}</span></summary>
            <div v-if="options?.selectable_plans.length" class="material-choices">
              <label v-for="item in options.selectable_plans" :key="item.id" class="material-choice">
                <input v-model="generationForm.selected_plan_ids" type="checkbox" :value="item.id" />
                <span>
                  <strong>{{ item.subject }} · {{ item.title }}</strong>
                  <small>
                    已完成 {{ item.completed_sessions }} / {{ item.total_sessions }} 次 ·
                    {{ item.status === 'active' ? '进行中' : item.status === 'completed' ? '已完成' : '已终止' }}
                    <template v-if="item.adjustment_summary"> · 调整：{{ item.adjustment_summary }}</template>
                  </small>
                </span>
                <em v-if="item.added_since_last_meeting">上次会后新增</em>
              </label>
            </div>
            <p v-else class="text-caption">暂无该科目教学计划。</p>
          </details>
          <details open class="material-group">
            <summary>③ 课堂总结 <span>{{ generationForm.selected_summary_ids?.length ?? 0 }} / {{ materialCounts.summaries }}</span></summary>
            <div class="material-group__actions">
              <button type="button" @click="selectAll('selected_summary_ids', options?.summaries.map((item) => item.id) ?? [])">全选</button>
              <button type="button" @click="selectAll('selected_summary_ids', [])">清空</button>
            </div>
            <div v-if="options?.summaries.length" class="material-choices">
              <label v-for="item in options.summaries" :key="item.id" class="material-choice">
                <input v-model="generationForm.selected_summary_ids" type="checkbox" :value="item.id" />
                <span><strong>{{ item.date || '日期未记录' }} · {{ item.topic }}</strong><small>{{ item.summary }}</small></span>
                <em v-if="item.added_since_last_meeting">上次会后新增</em>
              </label>
            </div>
            <p v-else class="text-caption">暂无该科目课堂总结。</p>
          </details>
          <details open class="material-group">
            <summary>④ 考试与试卷总结 <span>{{ generationForm.selected_exam_ids?.length ?? 0 }} / {{ materialCounts.exams }}</span></summary>
            <div class="material-group__actions">
              <button type="button" @click="selectAll('selected_exam_ids', options?.exams.map((item) => item.id) ?? [])">全选</button>
              <button type="button" @click="selectAll('selected_exam_ids', [])">清空</button>
            </div>
            <div v-if="options?.exams.length" class="material-choices">
              <label v-for="item in options.exams" :key="item.id" class="material-choice">
                <input v-model="generationForm.selected_exam_ids" type="checkbox" :value="item.id" />
                <span>
                  <strong>{{ item.date || '日期未记录' }} · {{ item.title }}</strong>
                  <small>{{ item.score == null ? '暂无分数记录' : `${item.score} / ${item.full_score ?? '—'} 分` }}</small>
                </span>
                <em v-if="item.added_since_last_meeting">上次会后新增</em>
              </label>
            </div>
            <p v-else class="text-caption">暂无该科目考试或试卷总结。</p>
          </details>
        </div>
      </div>
      <template #footer>
        <AppButton variant="ghost" @click="showGenerate = false">取消</AppButton>
        <AppButton variant="primary" :loading="generating" :disabled="materialsLoading || Boolean(materialsError)" @click="generateReport">
          <Sparkles :size="15" />{{ hasTodayReport ? '覆盖更新双版报告' : '生成双版报告' }}
        </AppButton>
      </template>
    </AppModal>

    <!-- HTML 报告预览模态窗 -->
    <ReportPreviewModal
      :open="previewModal.open"
      :title="previewModal.title"
      :subtitle="previewModal.subtitle"
      :html-content="previewModal.htmlContent"
      :markdown-content="previewModal.markdownContent"
      :download-filename="previewModal.downloadFilename"
      :open-url="previewModal.openUrl"
      :demo-available="previewModal.variant === 'parent' && Boolean(previewModal.report)"
      @close="previewModal.open = false"
      @demo="openDemoFromModal"
    >
      <div v-if="previewModal.loading" class="preview-loading">正在渲染完整 HTML 报告…</div>
    </ReportPreviewModal>

    <!-- 全屏当面演示模式 -->
    <Teleport to="body">
      <div v-if="demoMode && previewModal.report" class="parent-demo-overlay">
        <header class="parent-demo-toolbar">
          <strong>家长版报告 · 当面演示</strong>
          <AppButton variant="secondary" size="sm" @click="leaveDemoMode">退出演示 · Esc</AppButton>
        </header>
        <ParentMeetingDisplay
          :report="previewModal.report"
          :student-name="studentName"
          :student-id="studentId"
          :report-period="reportPeriodFor(previewModal.report)"
          :show-actions="false"
        />
      </div>
    </Teleport>
  </PageShell>
</template>

<style src="@/styles/modules/meeting.css" scoped></style>
