<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  FileUp,
  Plus,
  Printer,
  RefreshCw,
  Save,
  Send,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api, ApiError } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  ErrorReason,
  ExamReviewResponse,
  QuestionInput,
  RemediationStatus,
  ReviewedQuestion,
} from '@/types/api'
import { formatShortDate } from '@/utils/feedback'
import {
  DEFAULT_SUBJECTS,
  EVIDENCE_SOURCE_LABEL,
  REMEDIATION_STATUS_LABEL,
} from '@/utils/labels'
import { canAccessExamReview } from '@/utils/permissions'
import { makeIdempotencyKey, resolveSourceLink } from '@/utils/sourceLinks'
import { useAppDataStore } from '@/stores/appData'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const studentId = computed(() => String(route.params.id || ''))
const examId = computed(() => String(route.params.examId || ''))
const canWrite = computed(() => canAccessExamReview(session.role))

const loading = ref(true)
const error = ref<string | null>(null)
const missingPaper = ref(false)
const review = ref<ExamReviewResponse | null>(null)
const subject = ref(typeof route.query.subject === 'string' && route.query.subject ? route.query.subject : '数学')
const selectedQNo = ref('')
const mobilePane = ref<'questions' | 'evidence' | 'handle'>('questions')
const activeReport = ref<'quality' | 'parent' | 'teacher'>('quality')

const importModalOpen = ref(false)
const importing = ref(false)
const importForm = reactive({ source_name: '', score: null as number | null, full_score: 100 })

const savingQuestions = ref(false)
const approvingParent = ref(false)
const assigningRem = ref(false)
const assignTeacher = ref('')
const editDraft = ref<QuestionInput[]>([])
const draftScore = ref<number | null>(null)
const draftFullScore = ref<number>(100)
const draftDirty = ref(false)
const updatingRem = ref<Record<string, boolean>>({})
let loadSeq = 0

const subjectOptions = computed(() => {
  const set = new Set<string>(DEFAULT_SUBJECTS)
  for (const s of review.value?.exam.subjects ?? []) set.add(s)
  if (subject.value) set.add(subject.value)
  return Array.from(set)
})

const selectedQuestion = computed<ReviewedQuestion | null>(() => {
  const qs = review.value?.questions ?? []
  return qs.find((q) => q.q_no === selectedQNo.value) || null
})

const selectedEdit = computed<QuestionInput | null>(() =>
  editDraft.value.find((q) => q.q_no === selectedQNo.value) || editDraft.value[0] || null,
)

function reviewedFor(qNo: string): ReviewedQuestion | undefined {
  return review.value?.questions.find((q) => q.q_no === qNo)
}

function hydrateDraft(res: ExamReviewResponse) {
  draftScore.value = res.score ?? null
  draftFullScore.value = res.full_score || 100
  draftDirty.value = false
  editDraft.value = res.questions.map((q) => ({
    q_no: q.q_no,
    stem: q.stem || '',
    score: q.score ?? null,
    full_score: q.full_score ?? null,
    item_type: q.item_type || 'unspecified',
    observed_error: q.observed_error ?? null,
    outside_teaching_scope: Boolean(q.outside_teaching_scope),
    observation_note: q.observation_note || '',
    error_reason: q.error_reason,
    approved_for_parent: Boolean(q.approved_for_parent),
  }))
  if (!selectedQNo.value || !editDraft.value.some((q) => q.q_no === selectedQNo.value)) {
    selectedQNo.value = editDraft.value[0]?.q_no || ''
  }
}

async function loadReview() {
  if (!studentId.value || !examId.value) return
  const seq = ++loadSeq
  missingPaper.value = false
  importModalOpen.value = false
  Object.assign(importForm, { source_name: '', score: null, full_score: 100 })
  loading.value = true
  error.value = null
  review.value = null
  editDraft.value = []
  draftDirty.value = false
  try {
    if (!session.me) await session.loadMe()
    let targetSubject = subject.value
    const hasExplicitSubject = typeof route.query.subject === 'string' && Boolean(route.query.subject)
    if (!hasExplicitSubject) {
      try {
        const list = await api.getExamsOverview()
        const matched = list.exams.find((e) => e.id === examId.value)
        if (matched?.subjects?.length && !matched.subjects.includes(targetSubject)) {
          targetSubject = matched.subjects[0]
          subject.value = targetSubject
        }
      } catch {
        // Fallback to current subject when exam catalog lookup is unavailable.
      }
    }
    const res = await api.getExamReview(studentId.value, examId.value, targetSubject)
    if (seq !== loadSeq) return
    review.value = res
    hydrateDraft(res)
  } catch (err) {
    if (seq !== loadSeq) return
    review.value = null
    if (err instanceof ApiError && err.code === 'EXAM_PAPER_NOT_FOUND') {
      missingPaper.value = true
      return
    }
    error.value = err instanceof Error ? err.message : '加载试卷复盘失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function handleImportPaper() {
  if (!canWrite.value) return
  const seq = loadSeq
  importing.value = true
  try {
    const scoreVal = importForm.score !== null && Number.isFinite(Number(importForm.score)) ? Number(importForm.score) : null
    const fullVal = Number.isFinite(Number(importForm.full_score)) && Number(importForm.full_score) > 0 ? Number(importForm.full_score) : 100
    await api.importExamPaper(
      studentId.value,
      examId.value,
      {
        subject: subject.value,
        source_name: importForm.source_name.trim() || `${subject.value}试卷扫描件.pdf`,
        score: scoreVal,
        full_score: fullVal,
      },
      makeIdempotencyKey(`ocr-${studentId.value}`),
    )
    if (seq !== loadSeq) return
    appData.invalidateStudent(studentId.value)
    importModalOpen.value = false
    await loadReview()
    toast.success('已模拟识别并导入试卷题目，请人工核分与确认归因后保存')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '导入试卷失败')
  } finally {
    importing.value = false
  }
}

function nextUniqueQNo(): string {
  const existing = new Set(editDraft.value.map((q) => q.q_no))
  let n = editDraft.value.length + 1
  while (existing.has(String(n))) n += 1
  return String(n)
}

function addQuestion() {
  const nextNo = nextUniqueQNo()
  editDraft.value.push({
    q_no: nextNo,
    stem: '新增失分题（请补充题干）',
    score: 0,
    full_score: 5,
    item_type: 'unspecified',
    observed_error: null,
    outside_teaching_scope: false,
    observation_note: '',
    error_reason: null,
    approved_for_parent: false,
  })
  draftDirty.value = true
  selectedQNo.value = nextNo
  mobilePane.value = 'handle'
}

function removeQuestion(qNo: string) {
  const idx = editDraft.value.findIndex((q) => q.q_no === qNo)
  if (idx < 0) return
  editDraft.value.splice(idx, 1)
  draftDirty.value = true
  if (selectedQNo.value === qNo) {
    selectedQNo.value = editDraft.value[0]?.q_no || ''
  }
}

function markDirty() {
  draftDirty.value = true
}

function sanitizeNumber(val: unknown): number | null {
  if (val === '' || val === null || val === undefined) return null
  const num = Number(val)
  return Number.isFinite(num) ? num : null
}

async function handleSaveQuestions() {
  if (!canWrite.value || !review.value) return
  savingQuestions.value = true
  try {
    const cleanQuestions: QuestionInput[] = editDraft.value.map((q) => ({
      ...q,
      score: sanitizeNumber(q.score),
      full_score: sanitizeNumber(q.full_score),
    }))
    const res = await api.updateExamQuestions(studentId.value, examId.value, {
      subject: subject.value,
      score: sanitizeNumber(draftScore.value),
      full_score: sanitizeNumber(draftFullScore.value) ?? 100,
      questions: cleanQuestions,
    })
    review.value = res
    hydrateDraft(res)
    appData.invalidateStudent(studentId.value)
    toast.success('已保存题目并重算考前证据链与三份受众报告')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存题目失败')
  } finally {
    savingQuestions.value = false
  }
}

async function handleApproveParent() {
  if (!canWrite.value) return
  approvingParent.value = true
  try {
    await api.approveParentExamReport(
      studentId.value,
      examId.value,
      subject.value,
      makeIdempotencyKey(`approve-${studentId.value}`),
    )
    appData.invalidateStudent(studentId.value)
    toast.success('已审核通过家长版分析报告（仅展示白名单审核项）')
    await loadReview()
    activeReport.value = 'parent'
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '审核失败（请确认已勾选至少一题允许发家长）')
  } finally {
    approvingParent.value = false
  }
}

async function handleAssignRemediation() {
  if (!canWrite.value || !selectedQuestion.value) return
  if (!assignTeacher.value.trim()) {
    toast.warning('请填写负责重讲的老师姓名')
    return
  }
  assigningRem.value = true
  try {
    await api.assignRemediation(
      studentId.value,
      examId.value,
      {
        subject: subject.value,
        q_no: selectedQuestion.value.q_no,
        assigned_teacher: assignTeacher.value.trim(),
        schedule_days: [3, 7, 14],
      },
      makeIdempotencyKey(`rem-${studentId.value}-${selectedQuestion.value.q_no}`),
    )
    toast.success(`已将第 ${selectedQuestion.value.q_no} 题分派给 ${assignTeacher.value.trim()}，并生成 3/7/14 天复测待办`)
    await loadReview()
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '分派错题失败')
  } finally {
    assigningRem.value = false
  }
}

async function handleUpdateRemediationStatus(
  id: string,
  status: RemediationStatus,
  selectEl: HTMLSelectElement,
  prevStatus: RemediationStatus,
) {
  updatingRem.value[id] = true
  try {
    await api.updateRemediation(id, { status })
    toast.success(`已更新复测状态为「${REMEDIATION_STATUS_LABEL[status]}」`)
    await loadReview()
  } catch (err) {
    selectEl.value = prevStatus
    toast.danger(err instanceof Error ? err.message : '更新状态失败')
  } finally {
    updatingRem.value[id] = false
  }
}

async function handleSaveVariationNote(id: string, note: string) {
  updatingRem.value[id] = true
  try {
    await api.updateRemediation(id, { variation_note: note })
    toast.success('已保存变式训练备注')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存备注失败')
  } finally {
    updatingRem.value[id] = false
  }
}

function evidenceLink(sourceKind: string, sourceId: string) {
  return resolveSourceLink({
    studentId: studentId.value,
    sourceKind,
    sourceId,
    subject: subject.value,
  })
}

function reasonTone(reason?: ErrorReason | null): 'danger' | 'warning' | 'primary' | 'neutral' {
  if (reason === '已讲但掌握不足' || reason === '学生缺勤导致遗漏') return 'danger'
  if (reason === '已计划但尚未讲授' || reason === '基础掌握但综合应用不足') return 'warning'
  if (reason === '审题或计算过程错误') return 'primary'
  return 'neutral'
}

function printReport() {
  window.print()
}

function handleSubjectChange(nextSubject: string) {
  if (draftDirty.value) {
    toast.warning('当前题目修改尚未保存，切换学科后已放弃未保存草稿')
  }
  subject.value = nextSubject
  router.replace({ query: { ...route.query, subject: nextSubject } })
}

watch(
  () => route.query.subject,
  (qSubj) => {
    if (typeof qSubj === 'string' && qSubj && qSubj !== subject.value) {
      subject.value = qSubj
    }
  },
)
watch([studentId, examId, subject], loadReview)
watch(() => session.roleVersion, loadReview)
onMounted(loadReview)
</script>

<template>
  <PageShell class="review-page">
    <div class="back-row no-print">
      <button type="button" class="back-link" @click="router.push(`/students/${encodeURIComponent(studentId)}`)">
        <ArrowLeft :size="15" aria-hidden="true" />
        返回学生档案
      </button>
      <div class="back-row__right">
        <select
          class="form-select subj-select"
          :value="subject"
          aria-label="切换学科"
          @change="handleSubjectChange(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="s in subjectOptions" :key="s" :value="s">{{ s }}</option>
        </select>
        <AppButton v-if="review" variant="secondary" size="sm" @click="printReport">
          <Printer :size="14" aria-hidden="true" />
          打印当前报告
        </AppButton>
        <AppButton variant="ghost" size="sm" @click="loadReview">
          <RefreshCw :size="14" aria-hidden="true" />
          刷新
        </AppButton>
      </div>
    </div>

    <div v-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载试卷与考前授课证据链…" />
    </div>
    <section v-else-if="missingPaper" class="surface-card identity-bar">
      <div>
        <h1 class="page-title">{{ subject }} · 尚未导入试卷</h1>
        <p class="text-aux">当前使用模拟识别，导入后请核对题目和成绩。</p>
      </div>
      <AppButton v-if="canWrite" variant="upload" @click="importModalOpen = true">
        <FileUp :size="14" aria-hidden="true" />导入试卷（模拟）
      </AppButton>
    </section>
    <div v-else-if="error" class="surface-card">
      <StatePanel mode="error" title="无法加载试卷复盘" :description="error" @retry="loadReview" />
    </div>

    <template v-else-if="review">
      <!-- 顶部信息栏 -->
      <section class="surface-card identity-bar no-print">
        <div>
          <div class="title-row">
            <h1 class="page-title">{{ review.student.name }} · {{ review.exam.title }}（{{ review.subject }}）</h1>
            <AppBadge v-if="draftDirty" tone="warning">有未保存修改</AppBadge>
            <AppBadge :tone="review.parent_report_approved ? 'success' : 'warning'">
              {{ review.parent_report_approved ? '家长版已审核' : '家长版待审核' }}
            </AppBadge>
          </div>
          <div class="score-meta-row text-aux tabular-nums">
            <span>总分：</span>
            <input
              v-if="canWrite"
              v-model.number="draftScore"
              type="number"
              min="0"
              class="form-input score-mini"
              aria-label="试卷总得分"
              @input="markDirty"
            />
            <span v-else>{{ review.score ?? '待录分' }}</span>
            <span>/</span>
            <input
              v-if="canWrite"
              v-model.number="draftFullScore"
              type="number"
              min="1"
              class="form-input score-mini"
              aria-label="试卷满分"
              @input="markDirty"
            />
            <span v-else>{{ review.full_score }}</span>
            <span>· 来源：{{ review.source_name || '暂无导入文件' }} · 考试日期：{{ review.exam.exam_date }}</span>
          </div>
        </div>

        <div v-if="canWrite" class="header-actions">
          <AppButton variant="upload" size="sm" @click="importModalOpen = true">
            <FileUp :size="14" aria-hidden="true" />
            重新导入试卷（模拟）
          </AppButton>
          <AppButton variant="secondary" size="sm" :loading="savingQuestions" @click="handleSaveQuestions">
            <Save :size="14" aria-hidden="true" />
            保存核分与归因
          </AppButton>
          <AppButton variant="primary" size="sm" :loading="approvingParent" @click="handleApproveParent">
            <CheckCircle2 :size="14" aria-hidden="true" />
            审核通过家长版
          </AppButton>
        </div>
      </section>

      <!-- <1200px 三栏切换 Tab -->
      <div class="mobile-tabs no-print" role="tablist" aria-label="复盘面板切换">
        <button
          type="button"
          role="tab"
          :aria-selected="mobilePane === 'questions'"
          class="mobile-tab"
          :class="{ 'is-active': mobilePane === 'questions' }"
          @click="mobilePane = 'questions'"
        >
          题目（{{ editDraft.length }}）
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="mobilePane === 'evidence'"
          class="mobile-tab"
          :class="{ 'is-active': mobilePane === 'evidence' }"
          @click="mobilePane = 'evidence'"
        >
          证据链
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="mobilePane === 'handle'"
          class="mobile-tab"
          :class="{ 'is-active': mobilePane === 'handle' }"
          @click="mobilePane = 'handle'"
        >
          处理
        </button>
      </div>

      <!-- 核心三栏复盘区 -->
      <div class="three-col-grid no-print">
        <!-- 左栏：失分题（实时渲染 editDraft，避免新增题目保存前不可见） -->
        <aside class="surface-card pane" :class="{ 'is-mobile-hidden': mobilePane !== 'questions' }">
          <div class="pane__head">
            <h2 class="section-title">失分题清单</h2>
            <AppButton v-if="canWrite" variant="ghost" size="sm" @click="addQuestion">
              <Plus :size="14" aria-hidden="true" />
              增题
            </AppButton>
          </div>
          <div v-if="editDraft.length === 0" class="text-aux">
            暂无题目记录，点击「重新导入试卷（模拟）」或「增题」开始核分。
          </div>
          <div v-else class="q-list">
            <button
              v-for="q in editDraft"
              :key="q.q_no"
              type="button"
              class="q-card"
              :class="{ 'is-active': selectedQNo === q.q_no }"
              @click="selectedQNo = q.q_no"
            >
              <div class="q-card__top">
                <strong class="tabular-nums">第 {{ q.q_no }} 题</strong>
                <span class="text-caption tabular-nums">{{ q.score ?? '—' }}/{{ q.full_score ?? '—' }} 分</span>
              </div>
              <div class="q-card__badges">
                <AppBadge v-if="!reviewedFor(q.q_no)" tone="warning">待保存</AppBadge>
                <AppBadge v-else-if="reviewedFor(q.q_no)?.scoring_status === 'pending_score'" tone="warning">待核分</AppBadge>
                <AppBadge v-if="q.error_reason" :tone="reasonTone(q.error_reason)">{{ q.error_reason }}</AppBadge>
                <AppBadge v-if="reviewedFor(q.q_no)?.self_report_only_warning" tone="warning">仅自评未检测</AppBadge>
                <AppBadge v-if="q.approved_for_parent" tone="parent">发家长</AppBadge>
              </div>
            </button>
          </div>
        </aside>

        <!-- 中栏：试卷题目核分与处理 -->
        <section class="surface-card pane" :class="{ 'is-mobile-hidden': mobilePane !== 'handle' }">
          <div class="pane__head">
            <h2 class="section-title">核分、归因与错题分派</h2>
            <div class="header-actions">
              <AppBadge v-if="selectedEdit" tone="neutral">第 {{ selectedEdit.q_no }} 题</AppBadge>
              <AppButton v-if="canWrite && selectedEdit" variant="ghost" size="sm" @click="removeQuestion(selectedEdit.q_no)">
                删除此题
              </AppButton>
            </div>
          </div>

          <StatePanel v-if="!selectedEdit" mode="empty" title="请选择左侧题目" />
          <div v-else class="edit-stack">
            <div class="form-row-2">
              <label class="field">
                <span class="field__label">得分 / 满分</span>
                <div class="score-pair">
                  <input v-model.number="selectedEdit.score" type="number" min="0" class="form-input" :disabled="!canWrite" @input="markDirty" />
                  <span>/</span>
                  <input v-model.number="selectedEdit.full_score" type="number" min="1" class="form-input" :disabled="!canWrite" @input="markDirty" />
                </div>
              </label>
            </div>

            <div class="form-row-2">
              <label class="field">
                <span class="field__label">题型定位</span>
                <select v-model="selectedEdit.item_type" class="form-select" :disabled="!canWrite" @change="markDirty">
                  <option value="unspecified">未区分</option>
                  <option value="basic">基础题</option>
                  <option value="application">综合应用题</option>
                </select>
              </label>
              <label class="field">
                <span class="field__label">过程错误观察</span>
                <select v-model="selectedEdit.observed_error" class="form-select" :disabled="!canWrite" @change="markDirty">
                  <option :value="null">无明确过程错误</option>
                  <option value="reading">审题漏读条件</option>
                  <option value="calculation">计算过程失误</option>
                </select>
              </label>
            </div>

            <label class="field">
              <span class="field__label">题目摘要</span>
              <textarea v-model="selectedEdit.stem" class="form-textarea short-ta" :disabled="!canWrite" @input="markDirty" />
            </label>

            <label class="field">
              <span class="field__label">观察备注（选填）</span>
              <input v-model="selectedEdit.observation_note" type="text" class="form-input" :disabled="!canWrite" placeholder="记录卷面涂改或思路断点…" @input="markDirty" />
            </label>

            <label class="field">
              <span class="field__label">8 类标准失分原因（客观证据归因）</span>
              <select v-model="selectedEdit.error_reason" class="form-select" :disabled="!canWrite" @change="markDirty">
                <option :value="null">保存时自动按证据链推断</option>
                <option v-for="r in review.available_reasons" :key="r" :value="r">{{ r }}</option>
              </select>
            </label>

            <label class="inline-check">
              <input v-model="selectedEdit.outside_teaching_scope" type="checkbox" :disabled="!canWrite" @change="markDirty" />
              <span>标注为「尚未纳入教学范围」</span>
            </label>

            <label class="inline-check parent-toggle">
              <input v-model="selectedEdit.approved_for_parent" type="checkbox" :disabled="!canWrite" @change="markDirty" />
              <span>允许此题进入《家长/学生考试分析报告》（仅脱敏白名单字段）</span>
            </label>

            <div class="assign-box internal-surface">
              <div class="assign-box__title">分派错题重讲与 3/7/14 天间隔复测</div>
              <div class="assign-row">
                <input v-model="assignTeacher" type="text" class="form-input" placeholder="输入负责老师姓名" aria-label="负责老师姓名" :disabled="!canWrite" />
                <AppButton variant="primary" size="sm" :loading="assigningRem" :disabled="!canWrite || !selectedQuestion" @click="handleAssignRemediation">
                  <Send :size="14" aria-hidden="true" />
                  分派复测
                </AppButton>
              </div>
              <p v-if="!selectedQuestion" class="text-caption">新增题目请先点击顶部「保存核分与归因」后再分派复测。</p>
            </div>
          </div>
        </section>

        <!-- 右栏：考前授课证据链 -->
        <aside class="internal-surface pane" :class="{ 'is-mobile-hidden': mobilePane !== 'evidence' }">
          <div class="pane__head">
            <h2 class="section-title">考前授课证据链</h2>
          </div>

          <div v-if="selectedQuestion?.self_report_only_warning" class="warn-strip">
            <AlertTriangle :size="15" aria-hidden="true" />
            <strong>{{ selectedQuestion.self_report_only_warning }}</strong>
          </div>

          <p class="text-caption">以下仅按原始日期展示客观事实记录，系统不生成“机构无责”等武断结论。</p>

          <div v-if="!selectedQuestion || selectedQuestion.evidence_chain.length === 0" class="text-aux">
            该题暂无考前授课或检测证据。
          </div>
          <div v-else class="ev-list">
            <article v-for="(ev, idx) in selectedQuestion.evidence_chain" :key="`${ev.source_id}-${idx}`" class="ev-card">
              <div class="ev-card__top">
                <strong class="tabular-nums">{{ formatShortDate(ev.occurred_at) }}</strong>
                <RouterLink
                  v-if="evidenceLink(ev.source_kind, ev.source_id)"
                  :to="evidenceLink(ev.source_kind, ev.source_id)!.to"
                  class="ev-link"
                >
                  {{ EVIDENCE_SOURCE_LABEL[ev.source_kind] || ev.source_kind }} · {{ ev.source_id }}
                </RouterLink>
                <AppBadge v-else tone="neutral">{{ EVIDENCE_SOURCE_LABEL[ev.source_kind] || ev.source_kind }} · {{ ev.source_id }}</AppBadge>
              </div>
              <div class="ev-badges">
                <AppBadge v-if="ev.attendance === 'absent'" tone="danger">缺勤 / 请假</AppBadge>
                <AppBadge v-else-if="ev.taught === true" tone="primary">已讲授</AppBadge>
                <AppBadge :tone="ev.check_total == null ? 'absent' : ev.check_correct === 0 ? 'danger' : 'primary'">
                  {{ ev.check_total == null ? '未检测' : `检测 ${ev.check_correct}/${ev.check_total}` }}
                </AppBadge>
              </div>
              <p v-if="ev.quote" class="text-caption">原话：{{ ev.quote }}</p>
              <p v-if="ev.note" class="text-caption">{{ ev.note }}</p>
            </article>
          </div>
        </aside>
      </div>

      <!-- 三份独立受众报告预览（应用内预览与打印） -->
      <section class="surface-card reports-panel printable-area">
        <div class="print-header">
          <h1>{{ review.student.name }}（{{ review.student.id }}）· {{ review.exam.title }}（{{ review.subject }}）</h1>
          <p>总分：{{ review.score ?? '待录分' }} / {{ review.full_score }} · 考试日期：{{ review.exam.exam_date }}</p>
        </div>
        <div class="pane__head no-print">
          <div>
            <h2 class="section-title">三份独立受众报告视图</h2>
            <p class="text-caption">家长版使用独立脱敏白名单模型，只展示人工审核通过的题目内容。</p>
          </div>
          <div class="report-tabs">
            <button
              type="button"
              class="r-tab"
              :class="{ 'is-active': activeReport === 'quality' }"
              @click="activeReport = 'quality'"
            >
              ① 教学质量复盘
            </button>
            <button
              type="button"
              class="r-tab"
              :class="{ 'is-active': activeReport === 'parent' }"
              @click="activeReport = 'parent'"
            >
              ② 学生考试分析（发家长）
            </button>
            <button
              type="button"
              class="r-tab"
              :class="{ 'is-active': activeReport === 'teacher' }"
              @click="activeReport = 'teacher'"
            >
              ③ 教师调整方案
            </button>
          </div>
        </div>

        <div v-if="activeReport === 'quality'" class="internal-surface report-body">
          <div class="pane__head">
            <h3>{{ review.reports.quality_review.title }}</h3>
          </div>
          <div class="summary-strip tabular-nums">
            <span>失分题总数：{{ review.reports.quality_review.coverage_summary.total_lost_items }}</span>
            <span>已讲授：{{ review.reports.quality_review.coverage_summary.taught_items }}</span>
            <span>已计划：{{ review.reports.quality_review.coverage_summary.planned_items }}</span>
            <span>缺勤相关：{{ review.reports.quality_review.coverage_summary.absence_items }}</span>
            <span>已独立检测：{{ review.reports.quality_review.coverage_summary.independently_checked_items }}</span>
            <span>证据缺口：{{ review.reports.quality_review.evidence_gap_count }}</span>
          </div>
          <div class="reason-pills">
            <AppBadge v-for="(cnt, reason) in review.reports.quality_review.reason_counts" :key="reason" tone="neutral">
              {{ reason }}：{{ cnt }}
            </AppBadge>
          </div>
          <ul v-if="review.reports.quality_review.findings?.length" class="parent-items">
            <li v-for="f in review.reports.quality_review.findings" :key="f.q_no">
              <strong>第 {{ f.q_no }} 题</strong>：{{ f.reason }}
              <span class="text-caption">（关联 {{ f.evidence_chain.length }} 条证据）</span>
              <span v-if="f.warning" class="text-caption"> · {{ f.warning }}</span>
            </li>
          </ul>
        </div>

        <div v-else-if="activeReport === 'parent'" class="parent-surface report-body">
          <div class="pane__head">
            <h3>{{ review.reports.parent_analysis.title }}</h3>
            <AppBadge :tone="review.reports.parent_analysis.approved ? 'parent' : 'warning'">
              {{ review.reports.parent_analysis.approved ? '已审核 · 可发家长' : '待审核预览' }}
            </AppBadge>
          </div>
          <p class="prose-measure">{{ review.reports.parent_analysis.encouragement }}</p>
          <div v-if="review.reports.parent_analysis.approved_items.length === 0" class="text-aux">
            尚未勾选任何题目允许发家长（未勾选题目已自动脱敏隔离）。
          </div>
          <ul v-else class="parent-items">
            <li v-for="item in review.reports.parent_analysis.approved_items" :key="item.q_no">
              <strong>第 {{ item.q_no }} 题</strong>（{{ item.score ?? '—' }}/{{ item.full_score ?? '—' }} 分）：
              {{ item.next_practice }}
              <span v-if="item.self_report_only_warning" class="text-caption">（{{ item.self_report_only_warning }}）</span>
            </li>
          </ul>
          <div class="home-steps">
            <strong>家庭配合建议：</strong>
            <ul>
              <li v-for="(s, idx) in review.reports.parent_analysis.next_home_steps" :key="idx">{{ s }}</li>
            </ul>
          </div>
        </div>

        <div v-else class="internal-surface report-body">
          <div class="pane__head">
            <h3>{{ review.reports.teacher_adjustment.title }}</h3>
          </div>
          <ul class="parent-items">
            <li v-for="adj in review.reports.teacher_adjustment.adjustment_items" :key="adj.q_no">
              <strong>第 {{ adj.q_no }} 题：</strong>{{ adj.action }} · 变式建议：{{ adj.variation_prompt }}
            </li>
          </ul>
          <div v-if="review.reports.teacher_adjustment.retest_suggestions?.length" class="home-steps">
            <strong>建议复测节奏：</strong>
            <div class="todo-chips">
              <AppBadge v-for="rt in review.reports.teacher_adjustment.retest_suggestions" :key="rt.day_offset" tone="neutral">
                {{ rt.label }}（{{ rt.due_on }}）
              </AppBadge>
            </div>
          </div>
        </div>
      </section>

      <!-- 错题追踪与 3/7/14 天复测闭环 -->
      <section class="surface-card reports-panel no-print">
        <div class="pane__head">
          <h2 class="section-title">错题补救与 3/7/14 天间隔复测闭环</h2>
          <AppBadge tone="neutral">{{ review.remediations.length }} 条任务</AppBadge>
        </div>
        <div v-if="review.remediations.length === 0" class="text-aux">
          尚未分派错题补救任务，可在中栏选择题目并分派给授课老师。
        </div>
        <div v-else class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>题号</th>
                <th>归因</th>
                <th>负责老师</th>
                <th>间隔复测待办</th>
                <th>状态流转</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rem in review.remediations" :key="rem.id">
                <td style="white-space: nowrap;">
                  <strong>第 {{ rem.q_no }} 题</strong>
                </td>
                <td><AppBadge :tone="reasonTone(rem.error_reason)">{{ rem.error_reason }}</AppBadge></td>
                <td>{{ rem.assigned_teacher }}</td>
                <td>
                  <div class="todo-chips">
                    <AppBadge v-for="t in rem.retest_todos" :key="t.day_offset" :tone="t.done ? 'success' : 'neutral'">
                      {{ t.label }}（{{ t.due_on }}）
                    </AppBadge>
                  </div>
                  <div class="var-note-row">
                    <input
                      v-model="rem.variation_note"
                      type="text"
                      class="form-input var-note-in"
                      placeholder="变式训练/重讲备注…"
                      :aria-label="`第 ${rem.q_no} 题变式训练备注`"
                      :disabled="!canWrite"
                    />
                    <AppButton v-if="canWrite" variant="secondary" size="sm" :disabled="updatingRem[rem.id]" @click="handleSaveVariationNote(rem.id, rem.variation_note)">
                      存备注
                    </AppButton>
                  </div>
                </td>
                <td>
                  <select
                    class="form-select rem-select"
                    :aria-label="`更新第 ${rem.q_no} 题复测状态`"
                    :value="rem.status"
                    :disabled="!canWrite || updatingRem[rem.id]"
                    @change="handleUpdateRemediationStatus(rem.id, ($event.target as HTMLSelectElement).value as RemediationStatus, $event.target as HTMLSelectElement, rem.status)"
                  >
                    <option v-for="(label, val) in REMEDIATION_STATUS_LABEL" :key="val" :value="val">{{ label }}</option>
                  </select>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- 手机端吸底操作栏 -->
    <div v-if="review && canWrite" class="mobile-sticky-bar no-print">
      <AppButton variant="secondary" :loading="savingQuestions" @click="handleSaveQuestions">保存核分</AppButton>
      <AppButton variant="primary" :loading="approvingParent" @click="handleApproveParent">审核家长版</AppButton>
    </div>

    <!-- 重新导入试卷（模拟）弹窗 -->
    <AppModal :open="importModalOpen" title="模拟上传 / OCR 导入试卷" @close="importModalOpen = false">
      <p class="text-caption">本地环境暂未接入外部 OCR 服务，将生成示例题目结构并支持人工增改核分。</p>
      <div class="modal-form">
        <label class="field">
          <span class="field__label">文件名称（模拟 PDF / 图片）</span>
          <input v-model="importForm.source_name" type="text" class="form-input" />
        </label>
        <div class="form-row-2">
          <label class="field">
            <span class="field__label">总得分</span>
            <input v-model.number="importForm.score" type="number" min="0" class="form-input" />
          </label>
          <label class="field">
            <span class="field__label">试卷满分</span>
            <input v-model.number="importForm.full_score" type="number" min="1" class="form-input" />
          </label>
        </div>
      </div>
      <template #footer>
        <AppButton variant="secondary" @click="importModalOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="importing" @click="handleImportPaper">开始识别导入</AppButton>
      </template>
    </AppModal>
  </PageShell>
</template>

<style src="@/styles/modules/exam-review.css" scoped></style>
