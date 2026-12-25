<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { CheckCircle2, ChevronDown, FileText, Sparkles } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import ExamAlignmentPanel from './ExamAlignmentPanel.vue'
import PaperImageInput from './PaperImageInput.vue'
import AiGenerationProgress from './AiGenerationProgress.vue'
import { useGeneration } from './useGeneration'
import PaperReportRow from './PaperReportRow.vue'
import { useRecordDeletion } from './useRecordDeletion'
import { api } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { ExamCell, ExamMatrixRow, PaperAnalysis, DiagnosticReportView, TimelineEvent } from '@/types/api'
import { EXAM_CELL_STATUS_LABEL } from '@/utils/labels'


const props = defineProps<{
  open: boolean
  initialMode?: 'analysis' | 'alignment'
  name?: string
  rows?: ExamMatrixRow[]
  timeline?: TimelineEvent[]
  diagnostics?: DiagnosticReportView[]
  studentId: string
  exam: ExamMatrixRow | null
  cell: ExamCell | null
}>()

const emit = defineEmits<{
  close: []
  updated: []
}>()

const mode = ref<'analysis' | 'alignment'>('analysis')
const alignmentVisited = ref(false)

function showAlignment() {
  mode.value = 'alignment'
  alignmentVisited.value = true
}


const toast = useToastStore()
const generation = useGeneration()
const savingRecord = ref(false)
const analyzing = ref(false)
const loadingHistory = ref(false)
const history = ref<PaperAnalysis[]>([])
const images = ref<string[]>([])
const pdfBase64 = ref('')
const reading = ref(false)
const showHistory = ref(false)
const alignmentReportId = ref('')
const currentReport = computed(() => history.value[0])
const olderReports = computed(() => history.value.slice(1))
const alignmentReport = computed(() => history.value.find(report => report.id === alignmentReportId.value) ?? currentReport.value ?? null)
const confirming = ref('')
const { deleting, remove } = useRecordDeletion(() => props.studentId)
const reportActionsDisabled = computed(() => analyzing.value || savingRecord.value || !!confirming.value || !!deleting.value)
let selectionRevision = 0

const form = reactive({
  score: '' as string,
  fullScore: '',
  sourceName: '',
  paperText: '',
  wrongNotes: '',
  note: '',
})

async function loadHistory() {
  if (!props.exam || !props.cell) return
  const revision = selectionRevision
  loadingHistory.value = true
  try {
    const res = await api.getPaperAnalyses(props.studentId, props.exam.exam_id, props.cell.subject)
    if (revision === selectionRevision) {
      history.value = [...new Map(res.items.map(report => [report.id, report])).values()]
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    }
  } catch {
    if (revision === selectionRevision) history.value = []
  } finally {
    if (revision === selectionRevision) loadingHistory.value = false
  }
}

watch(
  () => [props.open, props.exam?.exam_id, props.cell?.subject, props.studentId] as const,
  ([isOpen]) => {
    generation.reset()
    selectionRevision++
    if (isOpen && props.cell) {
      history.value = []
      mode.value = props.initialMode ?? 'analysis'
      alignmentVisited.value = mode.value === 'alignment'
      form.score = props.cell.score != null ? String(props.cell.score) : ''
      form.fullScore = props.cell.full_score != null ? String(props.cell.full_score) : ''
      form.sourceName = ''
      images.value = []
      pdfBase64.value = ''
      reading.value = false
      showHistory.value = false
      alignmentReportId.value = ''
      form.paperText = ''
      form.wrongNotes = ''
      form.note = props.cell.note || ''
      loadHistory()
    }
  },
  { immediate: true },
)

function parseOptionalNumber(raw: string): number | null {
  const s = raw.trim()
  if (!s) return null
  const n = Number(s)
  return Number.isFinite(n) && n >= 0 ? n : null
}

async function handleSaveScoreOnly() {
  if (!props.exam || !props.cell || deleting.value || savingRecord.value || analyzing.value || confirming.value) return
  savingRecord.value = true
  try {
    await api.updateExamSubjectRecord(props.studentId, props.exam.exam_id, {
      subject: props.cell.subject,
      status: props.cell.has_paper ? 'uploaded' : 'missing_paper',
      score: parseOptionalNumber(form.score),
      full_score: parseOptionalNumber(form.fullScore),
      note: form.note.trim(),
    })
    toast.success('已登记成绩，后续可随时在同一条记录补充试卷')
    emit('updated')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存成绩失败')
  } finally {
    savingRecord.value = false
  }
}

async function handleMarkNotTaken() {
  if (!props.exam || !props.cell || deleting.value || savingRecord.value || analyzing.value || confirming.value) return
  savingRecord.value = true
  try {
    await api.updateExamSubjectRecord(props.studentId, props.exam.exam_id, {
      subject: props.cell.subject,
      status: 'not_taken',
      note: form.note.trim() || '本次未考 / 暂无试卷',
    })
    toast.success('已标记为未考/无卷，对应待办已自动销项')
    emit('updated')
    emit('close')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '更新状态失败')
  } finally {
    savingRecord.value = false
  }
}

async function handleAnalyzePaper() {
  if (!props.exam || !props.cell || deleting.value || reading.value || analyzing.value || confirming.value || savingRecord.value || (!form.paperText.trim() && !images.value.length && !pdfBase64.value && !form.wrongNotes.trim() && !form.note.trim())) return
  const revision = selectionRevision
  analyzing.value = true
  try {
    const { exam, cell } = props
    const report = await generation.run(stream => api.createPaperAnalysis(props.studentId, exam.exam_id, {
      subject: cell.subject,
      score: parseOptionalNumber(form.score),
      full_score: parseOptionalNumber(form.fullScore),
      source_name: form.sourceName.trim() || `${exam.title}-${cell.subject}试卷`,
      paper_text: form.paperText.trim(),
      wrong_notes: [form.wrongNotes.trim(), form.note.trim()].filter(Boolean).join('\n'),
      stage: 'ongoing',
      pdf_base64: pdfBase64.value || undefined, images: !pdfBase64.value && images.value.length ? images.value : undefined,
    }, undefined, stream))
    if (!report) return
    if (revision !== selectionRevision) return
    toast.success('已生成试卷分析草稿，请复核后归档')
    await loadHistory()
    if (revision !== selectionRevision) return
    history.value = [report, ...history.value.filter(item => item.id !== report.id)]
    alignmentReportId.value = ''
    emit('updated')
  } finally {
    analyzing.value = false
  }
}
async function confirmReport(report: PaperAnalysis) {
  if (!report.exam_id || reportActionsDisabled.value || report.status !== 'draft') return
  confirming.value = report.id
  const revision = selectionRevision
  try {
    const result = await api.confirmPaperAnalysis(props.studentId, report.exam_id, report.id)
    if (revision !== selectionRevision) return
    history.value = history.value.map(item => item.id === result.id ? result : item)
    emit('updated')
    toast.success('已确认归档')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '确认归档失败')
  } finally {
    confirming.value = ''
  }
}

async function deleteReport(report: PaperAnalysis) {
  const exam = props.exam
  const revision = selectionRevision
  if (!exam || reportActionsDisabled.value || !await remove(report.id, '这份试卷分析报告', id => api.deletePaperAnalysis(id, exam.exam_id, report.id))) return
  if (revision !== selectionRevision) return
  history.value = history.value.filter(item => item.id !== report.id)
  if (alignmentReportId.value === report.id) alignmentReportId.value = ''
  if (!olderReports.value.length) showHistory.value = false
  emit('updated')
}

async function deleteSubject() {
  const { exam, cell } = props
  if (!exam || !cell) return
  const revision = selectionRevision
  const label = '该生「' + exam.title + ' · ' + cell.subject + '」的考试记录'
  if (await remove('subject', label, id => api.deleteExamSubjectRecord(id, exam.exam_id, cell.subject))) {
    if (revision !== selectionRevision) return
    emit('close')
    emit('updated')
  }
}
</script>

<template>
  <AppDrawer
    :open="open"
    :title="exam && cell ? `${exam.title} · ${cell.subject}` : '考试与试卷分析'"
    width="900px"
    @close="emit('close')"
  >
    <div v-if="exam && cell" class="paper-drawer">
      <div class="paper-switch" role="group" aria-label="单卷详情">
        <button type="button" :aria-pressed="mode === 'analysis'" @click="mode = 'analysis'">试卷解析</button>
        <button type="button" :aria-pressed="mode === 'alignment'" @click="showAlignment">考情解读（考教对照）</button>
      </div>
      <div class="paper-drawer__status">
        <AppBadge :tone="cell.status === 'analyzed' ? 'success' : cell.status === 'missing_paper' ? 'warning' : 'neutral'">
          {{ EXAM_CELL_STATUS_LABEL[cell.status] ?? cell.status }}
        </AppBadge>
        <span class="text-caption tabular-nums">考试节点：{{ exam.exam_date }}</span>
        <AppButton v-if="cell.score != null || cell.full_score != null || cell.note || cell.has_paper || cell.status === 'not_taken'"
          variant="danger" size="sm" :disabled="reportActionsDisabled"
          :loading="deleting === 'subject'" @click="deleteSubject">删除该科考试记录</AppButton>
        <span v-if="mode === 'alignment'" class="alignment-score text-caption tabular-nums">当前记录：{{ cell.score ?? '—' }}<template v-if="cell.full_score != null"> / {{ cell.full_score }}</template> 分</span>
      </div>

      <div v-if="alignmentVisited" v-show="mode === 'alignment'" class="paper-drawer">
        <label v-if="olderReports.length" class="field">
          <span class="field__label">试卷分析版本</span>
          <select v-model="alignmentReportId" class="form-select">
            <option value="">最新版本</option>
            <option v-for="report in olderReports" :key="report.id" :value="report.id">
              {{ report.source_name || exam.title }} · {{ report.created_at.slice(0, 16).replace('T', ' ') }}
            </option>
          </select>
        </label>
        <ExamAlignmentPanel :student-id="studentId" :exam="exam" :cell="cell" :source="alignmentReport" :loading-source="loadingHistory" />
      </div>

      <div v-show="mode === 'analysis'" class="paper-drawer">
      <div class="score-row">
        <label class="field">
          <span class="field__label">得分（可先登记）</span>
          <input v-model="form.score" class="form-input tabular-nums" placeholder="如 98" />
        </label>
        <label class="field">
          <span class="field__label">满分</span>
          <input v-model="form.fullScore" class="form-input tabular-nums" placeholder="如 120" />
        </label>
      </div>

      <label class="field">
        <span class="field__label">试卷文件名 / 来源备注（可选）</span>
        <input v-model="form.sourceName" class="form-input" maxlength="255" placeholder="如：九上期中数学原卷.pdf" />
      </label>

      <label class="field">
        <span class="field__label">试卷内容 / 题目文本（可选）</span>
        <textarea
          v-model="form.paperText"
          class="form-textarea"
          rows="4"
          placeholder="可粘贴试卷题目文字、考点分布或拍照 OCR 后的文字；仅登记分数可留空。"
        />
      </label>
      <PaperImageInput v-model:images="images" v-model:pdf-base64="pdfBase64" :disabled="analyzing || !!confirming" @reading="reading = $event" @selected="form.sourceName = $event" />

      <label class="field">
        <span class="field__label">错题标注 / 老师备注（可选）</span>
        <textarea
          v-model="form.wrongNotes"
          class="form-textarea"
          rows="3"
          placeholder="如 第 8、18、19 题错了，可选填错因"
        />
      </label>

      <label class="field">
        <span class="field__label">补充说明</span>
        <input v-model="form.note" class="form-input" placeholder="如 110/150，错题 8、18、19，无需逐题扣分" />
      </label>

      <div class="action-row">
        <AppButton variant="ghost" size="sm" :disabled="savingRecord || analyzing" @click="handleMarkNotTaken">
          标记未考 / 无卷
        </AppButton>
        <div class="action-row__right">
          <AppButton variant="secondary" size="sm" :loading="savingRecord" :disabled="analyzing || !!confirming" @click="handleSaveScoreOnly">
            <CheckCircle2 :size="14" aria-hidden="true" />
            仅保存分数
          </AppButton>
          <AppButton variant="primary" size="sm" :loading="analyzing" :disabled="reading || !!confirming || savingRecord || (!form.paperText.trim() && !images.length && !pdfBase64 && !form.wrongNotes.trim() && !form.note.trim())" @click="handleAnalyzePaper">
            <Sparkles :size="14" aria-hidden="true" />
            {{ analyzing ? '分析中…' : '生成《试卷分析报告》草稿' }}
          </AppButton>
        </div>
      </div>

      <AiGenerationProgress :state="generation.state" @stop="generation.stop" @retry="handleAnalyzePaper" />
      <section class="paper-reports" aria-label="《试卷分析报告》">
        <h3 class="paper-reports__heading">
          <FileText :size="15" aria-hidden="true" />
          《试卷分析报告》
        </h3>
        <PaperReportRow v-if="currentReport" :key="currentReport.id" :report="currentReport" :exam-title="exam.title"
          :disabled="reportActionsDisabled" :confirming="confirming === currentReport.id" :deleting="deleting === currentReport.id"
          @confirm="confirmReport(currentReport)" @delete="deleteReport(currentReport)" />
        <p v-else class="text-caption" role="status">{{ loadingHistory ? '正在加载试卷分析报告…' : '暂无试卷分析报告。' }}</p>
        <template v-if="olderReports.length">
          <button type="button" class="paper-reports__toggle" :aria-expanded="showHistory" @click="showHistory = !showHistory">
            <ChevronDown :size="16" aria-hidden="true" />
            {{ showHistory ? '收起历史报告' : '查看历史报告' }}（{{ olderReports.length }} 份）
          </button>
          <template v-if="showHistory">
            <PaperReportRow v-for="report in olderReports" :key="report.id" :report="report" :exam-title="exam.title"
              :disabled="reportActionsDisabled" :confirming="confirming === report.id" :deleting="deleting === report.id"
              @confirm="confirmReport(report)" @delete="deleteReport(report)" />
          </template>
        </template>
      </section>
      </div>
    </div>
  </AppDrawer>
</template>

<style src="@/styles/modules/paper-analysis-drawer.css" scoped></style>
