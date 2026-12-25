<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ApiError, api } from '@/api/client'
import AppButton from '@/components/ui/AppButton.vue'
import { ChevronDown, Download, Eye, FileText, Sparkles, UploadCloud } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import ReportPreviewModal from '@/components/student/ReportPreviewModal.vue'
import { useToastStore } from '@/stores/toast'
import type { ExamAlignmentReportView, ExamCell, ExamMatrixRow, PaperAnalysis } from '@/types/api'
import { planStatuses, statuses } from '@/types/teachingPlan'
import { useRecordDeletion } from './useRecordDeletion'

const props = defineProps<{ studentId: string; exam: ExamMatrixRow; cell: ExamCell; source: PaperAnalysis | null; loadingSource: boolean }>()
type Materials = Awaited<ReturnType<typeof api.getExamAlignmentMaterials>>
type Material = Materials['lesson_summaries'][number]
const materials = ref<Materials>()
const reports = ref<ExamAlignmentReportView[]>([])
const sourceId = computed(() => props.source?.id || props.cell.latest_analysis_id)
const versions = computed(() => reports.value.filter((report) => (
  report.verified_ok && report.student_id === props.studentId
  && report.exam_id === props.exam.exam_id && report.subject === props.cell.subject
  && report.exam_date === props.exam.exam_date
  && ((report.paper_analysis_id ?? null) === (sourceId.value ?? null)
    || (!report.paper_analysis_id && report.materials_snapshot?.paper_source === 'custom_upload'))
)))
const selectedId = ref('')
const current = computed(() => versions.value.find((item) => item.id === selectedId.value) ?? versions.value[0])
interface AlignmentResultJson {
  score_summary?: {
    got_score?: number | null
    total_score?: number | null
    wrong_ids_summary?: Array<{ wrong_question_count?: number | string | null }>
  }
  questions?: Array<{ is_wrong?: boolean; kp_name?: string | null }>
}
interface PaperReportJson {
  knowledge_distribution?: {
    items?: Array<{ status?: string | null; q_no?: string | number | null }>
  }
}
interface CustomPaperFile {
  id?: string | null
  filename?: string | null
  size?: number | string | null
}

const reportSummary = computed(() => {
  const result = current.value?.result_json as AlignmentResultJson | undefined
  const score = result?.score_summary?.got_score
  const total = result?.score_summary?.total_score
  const wrong = result?.score_summary?.wrong_ids_summary?.reduce((sum, item) => sum + Number(item.wrong_question_count || 0), 0) || 0
  const pieces: string[] = []
  if (score != null && total != null) pieces.push(`得分 ${score} / ${total}`)
  if (wrong) pieces.push(`错 ${wrong} 题`)
  pieces.push('考教进度已对照')
  return pieces.join(' · ')
})
const reportPoints = computed(() => {
  const questions = ((current.value?.result_json as AlignmentResultJson | undefined)?.questions || [])
  return [...new Set(questions.filter((item) => item?.is_wrong).map((item) => String(item?.kp_name || '').trim()).filter(Boolean))].slice(0, 3).join(' · ')
})
const toast = useToastStore()
const previewOpen = ref(false)
const previewLoading = ref(false)
const previewHtml = ref<string | null>(null)
const previewedUrl = ref('')

async function openHtmlPreview() {
  if (!currentHtmlUrl.value) return
  previewOpen.value = true
  if (previewHtml.value && previewedUrl.value === currentHtmlUrl.value) return
  previewLoading.value = true
  try {
    const res = await fetch(currentHtmlUrl.value)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    previewHtml.value = await res.text()
    previewedUrl.value = currentHtmlUrl.value
  } catch {
    previewOpen.value = false
    toast.danger('加载考情解读 HTML 预览失败，请稍后重试')
  } finally {
    previewLoading.value = false
  }
}
const currentHtmlUrl = computed(() => current.value?.html_url
  || (current.value ? `/api/v1/students/${encodeURIComponent(props.studentId)}/exam-alignments/${encodeURIComponent(current.value.id)}/html` : ''))
const useCurrent = ref(props.cell.has_paper)
const historyIds = ref<string[]>([])
const lessonIds = ref<string[]>([])
const planIds = ref<string[]>([])
const planNodeIds = ref<string[]>([])
const placementId = ref('')
const advisorNote = ref('')
const customPapers = ref<{ id: string; filename: string; size: number }[]>([])
const customName = ref('')
const customScore = ref('')
const customFullScore = ref('')
const wrongQuestionsNote = ref('')
const loading = ref(false)
const generating = ref(false)
const uploading = ref(false)
const message = ref('')
const openGroups = reactive({ placement: true, history: true, plans: true, lessons: true })
const advisorTags = ['安抚家长焦虑', '强调基础稳固', '铺垫下阶段专题课', '指出粗心/时间分配问题']
let revision = 0


function idOf(row: Material) { return String(row.id ?? row.source_id ?? '') }
function label(row: Material) { return String(row.source_name || row.title || row.filename || row.topic || '教学记录') }
function summary(row: Material) { return String(row.summary_excerpt || row.summary || row.topic || row.text || '记录摘要') }
function lessonDate(row: Material) { return String(row.occurred_at || row.lesson_date || '').slice(0, 10) }
function lessonsWithin(days: number) {
  const cutoff = new Date(props.exam.exam_date + 'T00:00:00')
  cutoff.setDate(cutoff.getDate() - days)
  lessonIds.value = (materials.value?.lesson_summaries ?? []).filter((row) => {
    const day = lessonDate(row)
    return day && day <= props.exam.exam_date && new Date(day + 'T00:00:00') >= cutoff
  }).map(idOf)
}
const chosenNodes = computed(() => {
  const wholePlanNodes = new Set(materials.value?.teaching_plans
    .filter((row) => planIds.value.includes(row.id)).flatMap((row) => row.item_ids))
  return planNodeIds.value.filter((id) => !wholePlanNodes.has(id))
})
const canGenerate = computed(() => Boolean(materials.value) && !loading.value && !props.loadingSource && !uploading.value
  && (useCurrent.value ? Boolean(sourceId.value || props.cell.has_paper) : Boolean(customPapers.value.length)))
const currentWrongNote = computed(() => {
  const explicit = props.source?.wrong_notes?.trim()
  if (explicit) return explicit
  const items = (props.source?.report_json as PaperReportJson | undefined)?.knowledge_distribution?.items || []
  const wrong = items.filter((item) => item?.status === '已标错').map((item) => item?.q_no).filter(Boolean)
  return wrong.length ? `错题号：${wrong.join('、')}` : ''
})
watch(useCurrent, (next) => {
  if (loading.value) return
  customScore.value = ''
  customFullScore.value = ''
  wrongQuestionsNote.value = next ? currentWrongNote.value : ''
  if (!next) customPapers.value = []
})

async function load() {
  const request = ++revision
  message.value = ''
  loading.value = true
  materials.value = undefined
  reports.value = []
  try {
    const [data, list] = await Promise.all([
      api.getExamAlignmentMaterials(props.studentId, props.exam.exam_id, props.cell.subject),
      api.getExamAlignments(props.studentId, props.cell.subject),
    ])
    if (request !== revision) return
    materials.value = data
    reports.value = [...list].sort((a, b) => b.created_at.localeCompare(a.created_at))
    const latest = reports.value.find((report) => report.verified_ok && report.exam_id === props.exam.exam_id && report.subject === props.cell.subject && report.exam_date === props.exam.exam_date)
    const snapshot = latest?.materials_snapshot || {}
    if (latest) {
      useCurrent.value = snapshot.paper_source !== 'custom_upload'
      historyIds.value = Array.isArray(snapshot.historyExamIds) ? snapshot.historyExamIds.map(String) : historyIds.value
      lessonIds.value = Array.isArray(snapshot.lessonSummaryIds) ? snapshot.lessonSummaryIds.map(String) : lessonIds.value
      planIds.value = Array.isArray(snapshot.teachingPlanIds) ? snapshot.teachingPlanIds.map(String) : planIds.value
      planNodeIds.value = Array.isArray(snapshot.teachingPlanNodeIds) ? snapshot.teachingPlanNodeIds.map(String) : planNodeIds.value
      placementId.value = String(snapshot.placementTestId || placementId.value)
      customPapers.value = Array.isArray(snapshot.custom_paper_files)
        ? (snapshot.custom_paper_files as CustomPaperFile[]).filter((item) => item?.id).map((item) => ({ id: String(item.id), filename: String(item.filename || '本次试卷'), size: Number(item.size || 0) }))
        : []
      customScore.value = snapshot.custom_score == null ? '' : String(snapshot.custom_score)
      customFullScore.value = snapshot.custom_full_score == null ? '' : String(snapshot.custom_full_score)
      wrongQuestionsNote.value = String(snapshot.wrong_questions_note || (useCurrent.value ? currentWrongNote.value : ''))
      advisorNote.value = latest.advisor_note || ''
    } else {
      wrongQuestionsNote.value = useCurrent.value ? currentWrongNote.value : ''
    }
    historyIds.value = data.history_exams.slice(0, 1).map(idOf)
    lessonIds.value = data.lesson_summaries.slice(0, 5).map(idOf)
    const active = data.teaching_plans.find((plan) => plan.plan_status === 'active' && plan.subject === props.cell.subject)
    const savedPlanIds = Array.isArray(snapshot.teachingPlanIds) ? new Set(snapshot.teachingPlanIds) : null
    const savedNodeIds = Array.isArray(snapshot.teachingPlanNodeIds) ? new Set(snapshot.teachingPlanNodeIds) : null
    planIds.value = savedPlanIds
      ? data.teaching_plans.filter((plan) => savedPlanIds.has(plan.id) || savedPlanIds.has(plan.revision_id ?? '')).map((plan) => plan.id)
      : active ? [active.id] : []
    planNodeIds.value = savedNodeIds
      ? data.teaching_plans.flatMap((plan) => plan.item_ids).filter((id) => savedNodeIds.has(id))
      : []
    placementId.value = data.placement_tests[0] ? idOf(data.placement_tests[0]) : ''
  } catch {
    if (request === revision) message.value = '暂时无法读取考情材料，请重试。'
  } finally {
    if (request === revision) loading.value = false
  }
}
watch(() => [props.studentId, props.exam.exam_id, props.cell.subject], () => {
  useCurrent.value = props.cell.has_paper
  customPapers.value = []
  customName.value = customScore.value = customFullScore.value = advisorNote.value = wrongQuestionsNote.value = ''
  selectedId.value = ''
  void load()
}, { immediate: true })
onBeforeUnmount(() => { revision++ })
async function uploadPaper(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  if (!files.length) return
  if (files.some((file) => file.size > 10 * 1024 * 1024)) { message.value = '每个文件不能超过 10 MB'; return }
  const hasPdf = files.some((file) => file.name.toLowerCase().endsWith('.pdf'))
  if ((hasPdf && (files.length > 1 || customPapers.value.length > 0)) || (!hasPdf && customPapers.value.some((file) => file.filename.toLowerCase().endsWith('.pdf')))) {
    message.value = '本次上传支持单份 PDF，或多张 JPG、PNG、WebP 图片'
    return
  }
  const request = revision
  uploading.value = true
  try {
    for (const file of files) {
      const uploaded = await api.uploadExamAlignmentPaper(props.studentId, file)
      customPapers.value.push(uploaded)
    }
    if (request !== revision) return
    customName.value = customPapers.value.map((item) => item.filename).join('、')
    message.value = ''
  } catch (err) {
    if (request === revision) message.value = err instanceof Error ? err.message : '试卷上传失败'
  } finally {
    uploading.value = false
  }
}
function uploadDropped(event: DragEvent) {
  if (!event.dataTransfer?.files.length) return
  void uploadPaper({ target: { files: event.dataTransfer.files, value: '' } } as unknown as Event)
}

async function generate() {
  if (!canGenerate.value || generating.value) return
  const request = revision
  generating.value = true
  message.value = ''
  try {
    const report = await api.generateExamAlignment(props.studentId, {
      exam_id: props.exam.exam_id,
      exam_date: props.exam.exam_date,
      exam_title: props.exam.title,
      subject: props.cell.subject,
      paper_analysis_id: useCurrent.value ? sourceId.value : null,
      score_mode: 'wrong_ids_only',
      paper_source: useCurrent.value ? 'current_exam' : 'custom_upload',
      custom_paper_file_id: customPapers.value[0]?.id,
      custom_paper_file_ids: customPapers.value.map((item) => item.id),
      custom_paper_name: customName.value,
      custom_score: useCurrent.value ? null : (customScore.value ? Number(customScore.value) : null),
      custom_full_score: useCurrent.value ? null : (customFullScore.value ? Number(customFullScore.value) : null),
      wrong_questions_note: wrongQuestionsNote.value,
      selected_materials: {
        includePlacementTest: !!placementId.value,
        placementTestId: placementId.value || undefined,
        historyExamIds: historyIds.value,
        lessonSummaryIds: lessonIds.value,
        teachingPlanIds: planIds.value,
        teachingPlanNodeIds: chosenNodes.value,
      },
      advisor_note: advisorNote.value,
    })
    if (request === revision) {
      reports.value = [report, ...reports.value.filter((item) => item.id !== report.id)]
      selectedId.value = report.id
    }
  } catch (err) {
    if (request === revision) message.value = err instanceof ApiError && err.status === 422
      ? err.message : '暂时无法生成考情解读，请稍后重试。'
  } finally {
    generating.value = false
  }
}

const { deleting, remove } = useRecordDeletion(() => props.studentId)
async function deleteAlignment(report: ExamAlignmentReportView) {
  if (await remove(report.id, '这份考情解读', (id) => api.deleteStudentRecord(id, 'exam-alignments', report.id))) {
    reports.value = reports.value.filter((item) => item.id !== report.id)
  }
}
</script>

<template>
  <section class="alignment">
    <div class="align-card">
      <div class="align-card__head">
        <h3 class="align-card__title">本次解读试卷</h3>
      </div>
      <div class="source-options" role="radiogroup" aria-label="本次解读试卷来源">
        <label class="source-card" :class="{ 'is-active': useCurrent, 'is-disabled': !sourceId && !cell.has_paper }">
          <input v-model="useCurrent" class="source-card__radio" type="radio" :value="true" :disabled="!sourceId && !cell.has_paper" />
          <span class="source-card__body">
            <span class="source-card__title">复用当前考试试卷 · {{ source?.source_name || exam.title }}</span>
            <span v-if="source?.created_at" class="source-card__meta tabular-nums">上传于 {{ source.created_at.slice(0, 10) }}</span>
          </span>
        </label>
        <label class="source-card" :class="{ 'is-active': !useCurrent }">
          <input v-model="useCurrent" class="source-card__radio" type="radio" :value="false" />
          <span class="source-card__body">
            <span class="source-card__title">上传新试卷（仅用于本次考情解读）</span>
            <span class="source-card__meta">支持 PDF 或多张 JPG、PNG、WebP 图片</span>
          </span>
        </label>
      </div>

      <div v-if="!useCurrent" class="custom-upload">
        <label class="upload-box" @dragover.prevent @drop.prevent="uploadDropped">
          <UploadCloud :size="20" aria-hidden="true" />
          <span>拖拽或点击上传 PDF、JPG、PNG、WebP（单个文件 ≤ 10 MB）</span>
          <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.webp" :disabled="uploading" @change="uploadPaper" />
        </label>
        <ul v-if="customPapers.length" class="file-list">
          <li v-for="file in customPapers" :key="file.id" class="file-list__item">
            <span class="file-list__name">{{ file.filename }} · <span class="tabular-nums">{{ (file.size / 1024).toFixed(0) }} KB</span></span>
            <button type="button" class="file-list__remove" @click="customPapers = customPapers.filter(item => item.id !== file.id)">移除</button>
          </li>
        </ul>
        <div class="custom-meta">
          <input v-model="customName" class="form-input" placeholder="本次试卷名称（选填）" />
          <input v-model="customScore" class="form-input tabular-nums" inputmode="decimal" placeholder="得分（选填）" />
          <input v-model="customFullScore" class="form-input tabular-nums" inputmode="decimal" placeholder="满分（选填）" />
        </div>
      </div>

      <div v-else class="score-grid">
        <label class="align-field">
          <span class="align-field__label">本次得分</span>
          <input :value="source?.got_score ?? cell.score ?? '—'" class="form-input score-input tabular-nums" disabled />
        </label>
        <label class="align-field">
          <span class="align-field__label">满分</span>
          <input :value="source?.total_score ?? cell.full_score ?? '—'" class="form-input score-input tabular-nums" disabled />
        </label>
      </div>
      <p v-if="!sourceId && useCurrent" class="align-card__hint">本场暂无可复用的已解析试卷。</p>
    </div>

    <div class="align-card">
      <div class="align-card__head">
        <h3 class="align-card__title">本次错题与失分情况</h3>
        <span class="align-card__hint">选填 · 老师告知时补充</span>
      </div>
      <label class="align-field">
        <span class="align-field__label">错题号与失分说明（选填）</span>
        <textarea
          v-model="wrongQuestionsNote"
          class="form-textarea align-textarea"
          rows="3"
          placeholder="若老师已告知具体错题可填于此（如：错第 8、10、14 题，第 18 题扣 14 分）；不填也可直接生成整卷考点与教学进度对照解读"
        />
      </label>
      <p class="align-card__hint">{{ wrongQuestionsNote ? 'AI 将严格以填写的错题和失分说明为依据。' : '未填错题，将基于试卷内容与已选教学进度生成整卷考情对照。' }}</p>
    </div>

    <div class="align-card">
      <div class="align-card__head">
        <h3 class="align-card__title">参考学情材料</h3>
        <span class="align-card__hint">按需勾选</span>
      </div>
      <p v-if="loading" class="align-card__hint">正在读取学情材料…</p>
      <template v-else-if="!materials">
        <div><AppButton size="sm" @click="load">重试读取</AppButton></div>
        <p class="align-card__hint">入学检测 · 历史考卷 / 考试报告 · AI 提取的教学计划 · 课堂总结</p>
      </template>
      <div v-else class="material-groups">
        <section class="material-group">
          <div class="material-group__head">
            <button type="button" class="material-group__toggle" :aria-expanded="openGroups.placement" @click="openGroups.placement = !openGroups.placement">
              <ChevronDown :size="15" class="material-group__chevron" :class="{ 'is-open': openGroups.placement }" aria-hidden="true" />
              <span>入学检测（{{ placementId ? 1 : 0 }}/{{ materials.placement_tests.length }}）</span>
            </button>
          </div>
          <div v-show="openGroups.placement" class="material-group__body">
            <p v-if="!materials.placement_tests.length" class="material-empty">暂无该生入学检测记录</p>
            <label v-for="row in materials.placement_tests" :key="idOf(row)" class="material-item" :class="{ 'is-checked': placementId === idOf(row) }">
              <input class="material-item__check" type="checkbox" :checked="placementId === idOf(row)" @change="placementId = placementId === idOf(row) ? '' : idOf(row)" />
              <span class="material-item__content">
                <span class="material-item__row">
                  <span class="material-item__title">{{ label(row) }}</span>
                  <span v-if="row.created_at" class="material-item__meta tabular-nums">{{ row.created_at.slice(0, 10) }}</span>
                </span>
                <span class="material-item__excerpt">{{ summary(row) }}</span>
              </span>
            </label>
          </div>
        </section>

        <section class="material-group">
          <div class="material-group__head">
            <button type="button" class="material-group__toggle" :aria-expanded="openGroups.history" @click="openGroups.history = !openGroups.history">
              <ChevronDown :size="15" class="material-group__chevron" :class="{ 'is-open': openGroups.history }" aria-hidden="true" />
              <span>历史考卷 / 考试报告（{{ historyIds.length }}/{{ materials.history_exams.length }}）</span>
            </button>
            <div class="material-group__quick">
              <button type="button" class="quick-btn" @click="historyIds = materials.history_exams.slice(0, 2).map(idOf)">近2次</button>
              <button type="button" class="quick-btn" @click="historyIds = []">清空</button>
            </div>
          </div>
          <div v-show="openGroups.history" class="material-group__body">
            <p v-if="!materials.history_exams.length" class="material-empty">暂无其他历史考试记录</p>
            <label v-for="row in materials.history_exams" :key="idOf(row)" class="material-item" :class="{ 'is-checked': historyIds.includes(idOf(row)) }">
              <input v-model="historyIds" class="material-item__check" type="checkbox" :value="idOf(row)" />
              <span class="material-item__content">
                <span class="material-item__row">
                  <span class="material-item__title">{{ label(row) }}</span>
                  <span class="material-item__meta tabular-nums">
                    {{ row.created_at?.slice(0, 10) }} · {{ row.got_score ?? row.score ?? '—' }}/{{ row.total_score ?? row.full_score ?? '—' }}
                  </span>
                </span>
              </span>
            </label>
          </div>
        </section>

        <section class="material-group">
          <div class="material-group__head">
            <button type="button" class="material-group__toggle" :aria-expanded="openGroups.plans" @click="openGroups.plans = !openGroups.plans">
              <ChevronDown :size="15" class="material-group__chevron" :class="{ 'is-open': openGroups.plans }" aria-hidden="true" />
              <span>教学计划（已选 {{ planIds.length }} / {{ materials.teaching_plans.length }} 份<span v-if="chosenNodes.length">，另选 {{ chosenNodes.length }} 项课次</span>）</span>
            </button>
          </div>
          <div v-show="openGroups.plans" class="material-group__body">
            <p v-if="!materials.teaching_plans.length" class="material-empty">暂无教学计划</p>
            <div v-for="row in materials.teaching_plans" :key="row.id" class="plan-block">
              <label class="material-item" :class="{ 'is-checked': planIds.includes(row.id) }">
                <input v-model="planIds" class="material-item__check" type="checkbox" :value="row.id" />
                <span class="material-item__content">
                  <span class="material-item__row">
                    <span class="material-item__title">{{ row.title }} · {{ [row.subject, row.teacher_name, row.term].filter(Boolean).join(' · ') }} · 已完成 {{ row.completed_sessions }}/{{ row.total_sessions }} 次</span>
                    <span class="plan-badge" :class="row.plan_status">{{ planStatuses[row.plan_status] }}</span>
                  </span>
                </span>
              </label>
              <details v-if="row.items.length && !planIds.includes(row.id)" class="plan-nodes">
                <summary class="plan-nodes__summary">选择课次</summary>
                <div class="plan-nodes__list">
                  <label v-for="(item, index) in row.items" :key="row.item_ids[index]" class="plan-nodes__item">
                    <input v-model="planNodeIds" type="checkbox" :value="row.item_ids[index]" />
                    <span>{{ item.topic }} · {{ statuses[item.status as keyof typeof statuses] || statuses.pending }}</span>
                  </label>
                </div>
              </details>
            </div>
          </div>
        </section>

        <section class="material-group">
          <div class="material-group__head">
            <button type="button" class="material-group__toggle" :aria-expanded="openGroups.lessons" @click="openGroups.lessons = !openGroups.lessons">
              <ChevronDown :size="15" class="material-group__chevron" :class="{ 'is-open': openGroups.lessons }" aria-hidden="true" />
              <span>课堂总结（{{ lessonIds.length }}/{{ materials.lesson_summaries.length }}）</span>
            </button>
            <div class="material-group__quick">
              <button type="button" class="quick-btn" @click="lessonsWithin(14)">近14天</button>
              <button type="button" class="quick-btn" @click="lessonsWithin(30)">近30天</button>
              <button type="button" class="quick-btn" @click="lessonIds = materials.lesson_summaries.map(idOf)">全选</button>
              <button type="button" class="quick-btn" @click="lessonIds = []">清空</button>
            </div>
          </div>
          <div v-show="openGroups.lessons" class="material-group__body">
            <p v-if="!materials.lesson_summaries.length" class="material-empty">
              {{ materials.exam_date ? `暂无考前（${materials.exam_date} 前）该科课堂总结记录` : '暂无该科课堂总结记录' }}
            </p>
            <label v-for="row in materials.lesson_summaries" :key="idOf(row)" class="material-item" :class="{ 'is-checked': lessonIds.includes(idOf(row)) }">
              <input v-model="lessonIds" class="material-item__check" type="checkbox" :value="idOf(row)" />
              <span class="material-item__content">
                <span class="material-item__row">
                  <span class="material-item__title tabular-nums">{{ lessonDate(row) }}</span>
                </span>
                <span class="material-item__excerpt">{{ summary(row) }}</span>
              </span>
            </label>
          </div>
        </section>
      </div>
    </div>

    <label class="align-card">
      <div class="align-card__head">
        <h3 class="align-card__title">班主任补充说明（选填）</h3>
        <span class="align-card__hint">点击下方标签可快捷追加</span>
      </div>
      <textarea v-model="advisorNote" class="form-textarea align-textarea" rows="3" placeholder="可补充学生近期状态、家长关注点或沟通目标" />
      <span class="tag-list">
        <button v-for="tag in advisorTags" :key="tag" type="button" class="tag-chip" @click="advisorNote += (advisorNote ? '；' : '') + tag">{{ tag }}</button>
      </span>
    </label>

    <p v-if="message" role="status" class="align-notice">{{ message }}</p>

    <div class="alignment-footer">
      <span class="alignment-footer__summary tabular-nums">已选 {{ historyIds.length }} 份历史考卷 · {{ planIds.length }} 份教学计划 · {{ lessonIds.length }} 节课堂总结</span>
      <AppButton size="sm" :variant="current ? 'secondary' : 'primary'" :loading="generating" :disabled="!canGenerate" @click="generate">
        <Sparkles :size="14" aria-hidden="true" />
        {{ current ? '重新生成考情解读' : '生成考情解读' }}
      </AppButton>
    </div>

    <template v-if="current">
      <select v-if="versions.length > 1" v-model="selectedId" class="form-select" aria-label="历次考情解读">
        <option value="">最新解读</option>
        <option v-for="report in versions" :key="report.id" :value="report.id">{{ report.created_at.slice(0, 16).replace('T', ' ') }}</option>
      </select>
      <section class="paper-reports" aria-label="《考情解读报告》">
        <h3 class="paper-reports__heading"><FileText :size="15" aria-hidden="true" />《考情解读报告》</h3>
        <article class="paper-report-row">
          <div class="paper-report-row__info">
            <div class="paper-report-row__title">
              <strong class="paper-report-row__name">{{ exam.title }} · {{ cell.subject }}考情解读</strong>
              <time class="text-caption tabular-nums" :datetime="current.created_at">{{ current.created_at.slice(0, 10) }}</time>
              <AppBadge tone="success">已生成 HTML</AppBadge>
            </div>
            <div class="paper-report-row__summary text-caption">
              <span class="tabular-nums">{{ reportSummary }}</span>
              <span v-if="reportPoints" class="paper-report-row__points" :title="reportPoints">{{ reportPoints }}</span>
            </div>
          </div>
          <div class="paper-report-row__actions">
            <button v-if="currentHtmlUrl" type="button" class="paper-report-link paper-report-link--primary" :disabled="previewLoading" @click="openHtmlPreview"><Eye :size="14" aria-hidden="true" />查看 HTML</button>
            <a v-if="current.pdf_download_url" class="paper-report-link" :href="current.pdf_download_url" download><Download :size="14" aria-hidden="true" />下载 PDF</a>
            <AppButton variant="danger" size="sm" :disabled="generating" :loading="deleting === current.id" @click="deleteAlignment(current)">删除</AppButton>
          </div>
        </article>
      </section>
      <ReportPreviewModal
        :open="previewOpen"
        :title="`${exam.title} · ${cell.subject}考情解读报告`"
        :html-content="previewHtml"
        :open-url="currentHtmlUrl"
        :download-filename="`${exam.title}-${cell.subject}考情解读.html`"
        @close="previewOpen = false"
      />
    </template>
  </section>
</template>

<style src="@/styles/modules/exam-alignment.css" scoped></style>
