<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import FileDropzone from '@/components/ui/FileDropzone.vue'
import { BookOpen, FileText, Plus, Sparkles, Trash2 } from 'lucide-vue-next'
import { api } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { preparePaperImages, splitQuestions, type CoverageItem } from '@/utils/paperCoverage'
import type { DiagnosticReportView, ExamMatrixRow, PaperAnalysis, TimelineEvent } from '@/types/api'
import AppButton from '@/components/ui/AppButton.vue'
import ReportPreviewModal from './ReportPreviewModal.vue'
import AiGenerationProgress from './AiGenerationProgress.vue'
import { useGeneration } from './useGeneration'
import PaperAnalysisResult from './PaperAnalysisResult.vue'


const props = defineProps<{
  studentId: string
  name: string
  exam: ExamMatrixRow
  rows: ExamMatrixRow[]
  timeline: TimelineEvent[]
  diagnostics: DiagnosticReportView[]
  subject: string
  source: PaperAnalysis | null
}>()
const emit = defineEmits<{ saved: [report: PaperAnalysis] }>()
const toast = useToastStore()
const generation = useGeneration()
const exams = computed(() => [...props.rows].sort((a, b) => b.exam_date.localeCompare(a.exam_date)))
const examId = computed(() => props.exam.exam_id)
const subject = computed(() => props.subject)
const exam = computed(() => props.exam)
const cell = computed(() => exam.value.cells[subject.value])
const paper = ref('')
const fileName = ref('')
const images = ref<string[]>([])
const pdfBase64 = ref('')
const imageMessages = ref<string[]>([])
const notes = ref('')
const reading = ref(false)
const busy = ref(false)
const analysis = ref<PaperAnalysis>()
const items = ref<CoverageItem[]>([])
const advice = ref('')
const preview = ref(false)
const locked = computed(() => reading.value || busy.value)
let revision = 0

function releaseFile() {
  images.value = []
  pdfBase64.value = ''
  imageMessages.value = []
  fileName.value = ''
}
onDeactivated(() => { preview.value = false })
onBeforeUnmount(() => { revision++; releaseFile() })

watch(() => props.source, report => {
  if (!report || paper.value || items.value.length || fileName.value || reading.value) return
  analysis.value = report
  paper.value = report.paper_text || ''
  notes.value = report.wrong_notes || ''
}, { immediate: true })

const cutoff = computed(() => exam.value?.exam_date ?? '')
const lessons = computed(() => {
  const records = new Map<string, { date: string; title: string; content: string }>()
  for (const e of props.timeline) {
    const date = e.occurred_at.slice(0, 10)
    const content = e.raw_note || e.summary || e.text
    if (e.kind === 'feedback' && e.subject === subject.value && date < cutoff.value && content && e.attendance !== 'absent') {
      records.set(e.source_id, { date, title: e.topic || subject.value + '课堂', content })
    }
  }
  for (const ev of analysis.value?.historical_comparison?.evidence_refs ?? []) {
    if (ev.subject === subject.value && ev.occurred_on < cutoff.value && !records.has(ev.source_id)
        && !props.timeline.some(e => e.source_id === ev.source_id && e.attendance === 'absent')) {
      records.set(ev.source_id, { date: ev.occurred_on, title: subject.value + '课堂', content: ev.quote })
    }
  }
  return records
})
const diagnostic = computed(() => props.diagnostics.find(d => d.created_at.slice(0, 10) < cutoff.value))
const previous = computed(() => exams.value.filter(row => {
  const result = row.cells[subject.value]
  return row.exam_date < cutoff.value && result && (result.analysis_count || result.score != null)
}))
const materials = computed(() => previous.value.length + Number(!!diagnostic.value))

async function upload(files: File[]) {
  if (!files.length || locked.value) return
  if ((paper.value || items.value.length || fileName.value) && !window.confirm('替换试卷并清空本次核对内容？')) return
  const current = revision
  releaseFile()
  fileName.value = files.map(file => file.name).join('、').slice(0, 255)
  paper.value = advice.value = ''
  analysis.value = undefined
  items.value = []
  reading.value = true
  try {
    const result = await preparePaperImages(files.filter(file => !/\.txt$/i.test(file.name)))
    if (current !== revision) return
    images.value = result.images
    pdfBase64.value = result.pdfBase64 || ''
    imageMessages.value = result.messages
    const texts: string[] = []
    for (const file of files.filter(file => /\.txt$/i.test(file.name))) {
      try { texts.push(await file.text()) }
      catch { imageMessages.value.push(file.name + '：未能读取文字，请补充题目文字') }
    }
    if (current !== revision) return
    const text = texts.join('\n').trim()
    paper.value = text
  } catch {
    if (current === revision) toast.warning('未能读取文字，请粘贴题目或手动添加考点')
  } finally {
    reading.value = false
  }
}
function add() {
  items.value.push({ number: '', topic: '', lesson: '', note: '' })
}
function prepare() {
  if (items.value.length && !window.confirm('重新按题号拆分将覆盖当前核对内容，继续吗？')) return
  const parsed = splitQuestions(paper.value)
  if (parsed.length) items.value = parsed
  else {
    toast.info('未找到行首题号，可手动添加题号和考点')
    if (!items.value.length) add()
  }
}
async function generate() {
  if (locked.value || !cell.value || (!paper.value.trim() && !images.value.length && !pdfBase64.value)) return
  const current = ++revision
  busy.value = true
  try {
    const currentCell = cell.value
    const report = await generation.run(stream => api.createPaperAnalysis(props.studentId, examId.value, {
      subject: subject.value, source_name: fileName.value || exam.value?.title,
      paper_text: paper.value.trim(), wrong_notes: notes.value.trim(),
      score: currentCell.score, full_score: currentCell.full_score,
      stage: 'ongoing', pdf_base64: pdfBase64.value || undefined, images: !pdfBase64.value && images.value.length ? images.value : undefined,
    }, undefined, stream))
    if (!report) return
    if (current !== revision) return
    analysis.value = report
    if (!paper.value.trim() && report.paper_text) paper.value = report.paper_text
    if (!items.value.length && paper.value.trim()) prepare()
    emit('saved', report)
    toast.success('已生成试卷分析草稿，请核对后确认归档')
  } finally {
    busy.value = false
  }
}

async function confirmAnalysis() {
  const report = analysis.value
  if (locked.value || !report?.exam_id || report.status !== 'draft') return
  busy.value = true
  try {
    const result = await api.confirmPaperAnalysis(props.studentId, report.exam_id, report.id)
    analysis.value = result
    emit('saved', result)
    toast.success('已确认归档')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '确认归档失败')
  } finally {
    busy.value = false
  }
}

function status(item: CoverageItem) {
  if (item.lesson === 'untaught') return '教师确认未讲'
  return lessons.value.has(item.lesson) ? '有授课记录' : '材料不足'
}
const valid = computed(() => items.value.length > 0 && items.value.every(item =>
  item.number.trim() && item.topic.trim() && (item.lesson !== 'untaught' || item.note.trim())))
const reportText = computed(() => [
  '# ' + props.name + ' · ' + subject.value + '试卷与课堂对照',
  [exam.value?.title, cutoff.value, cell.value?.score != null ? cell.value.score + (cell.value.full_score ? '/' + cell.value.full_score : '') + ' 分' : ''].filter(Boolean).join('  ·  '),
  '本次核对 ' + items.value.length + ' 项，仅涵盖下列题目。课堂讲授记录不能单独说明掌握程度或失分原因。',
  ...['有授课记录', '教师确认未讲', '材料不足'].flatMap(label => {
    const group = items.value.filter(item => status(item) === label)
    if (!group.length) return []
    return ['## ' + label + '（' + group.length + ' 项）', ...group.map(item => {
      const lesson = lessons.value.get(item.lesson)
      return ['第' + item.number + '题 · ' + item.topic, lesson && lesson.date + ' ' + lesson.title, item.note].filter(Boolean).join('　')
    })]
  }),
  ...(advice.value.trim() ? ['## 下一步学习建议', advice.value.trim()] : []),
].join('\n\n'))
</script>

<template>
  <section class="surface-card coverage">
    <p v-if="!cell" class="text-aux">请先添加本次考试和科目。</p>
    <template v-else>
      <div class="columns">
        <div class="stack">
          <FileDropzone multiple accept=".txt,.pdf,.jpg,.jpeg,.png,.webp" :disabled="locked"
            :title="reading ? '正在读取…' : fileName || undefined" @select="upload"
            hint="PDF、JPG、PNG、WebP 或 TXT，建议单文件不超过 10 MB" />
          <p v-for="message in imageMessages" :key="message" class="text-caption">{{ message }}</p>
          <div v-if="images.length" class="thumbnails">
            <img v-for="(src, i) in images" :key="i" :src="src" :alt="'试卷第 ' + (i + 1) + ' 张'" />
          </div>
          <textarea v-model="paper" rows="5" class="form-textarea" aria-label="试卷文字"
            :disabled="locked" placeholder="或直接粘贴试卷，每题另起一行，例如&#10;1. 一次函数的图像与性质&#10;2. 相似三角形的判定" @input="analysis = undefined" />
          <textarea v-model="notes" class="form-textarea compact" aria-label="补充材料"
            :disabled="locked" placeholder="如 110/150，错题 8、18、19，无需逐题扣分" @input="analysis = undefined" />
        </div>
        <aside class="stack">
          <div class="row">
            <strong>考前参考材料</strong>
            <span v-if="cell.score != null" class="text-aux">本次 {{ cell.score }}<template v-if="cell.full_score"> / {{ cell.full_score }}</template> 分</span>
          </div>
          <details>
            <summary><BookOpen :size="16" />{{ subject }}课堂总结 · {{ lessons.size }} 条</summary>
            <p v-for="[id, l] of lessons" :key="id">{{ l.date }} · {{ l.title }}<br />{{ l.content }}</p>
            <p v-if="!lessons.size">近期档案中未找到考前同科课堂总结。</p>
          </details>
          <details>
            <summary><FileText :size="16" />历史测评与考试 · {{ materials }} 项</summary>
            <p v-if="diagnostic">{{ diagnostic.created_at.slice(0, 10) }} · 学情诊断<br />{{ diagnostic.summary_excerpt }}</p>
            <p v-for="row in previous" :key="row.exam_id">
              {{ row.exam_date }} · {{ row.title }} · {{ row.cells[subject]?.score ?? '未登记分数' }}
              · {{ row.cells[subject]?.analysis_count }} 份分析
            </p>
            <p v-if="!materials">暂无考前测评或同科考试记录。</p>
          </details>
          <p class="text-caption">考前课堂总结、历史试卷报告与最近一次考前诊断可作为逐题核对依据。</p>
        </aside>
      </div>
      <div class="row">
        <p class="text-caption">AI 分析生成草稿，复核后确认归档。逐题核对保留在当前页面。</p>
        <div class="row">
          <AppButton variant="secondary" :disabled="locked || !paper.trim()" @click="prepare">按题号拆分</AppButton>
          <AppButton variant="primary" :loading="busy" :disabled="locked || (!paper.trim() && !images.length && !pdfBase64)" @click="generate"><Sparkles :size="15" />生成试卷分析草稿</AppButton>
        </div>
      </div>
      <AiGenerationProgress :state="generation.state" @stop="generation.stop" @retry="generate" />
      <PaperAnalysisResult v-if="analysis && (analysis.id !== source?.id || busy)" :report="analysis" :busy="busy" @confirm="confirmAnalysis" />
      <div class="row divider">
        <h3 class="section-title">逐题核对</h3>
        <AppButton size="sm" variant="secondary" :disabled="locked" @click="add"><Plus :size="14" />添加题目</AppButton>
      </div>
      <p v-if="!items.length" class="text-aux">拆分试卷或添加题目后，选择对应课堂，核对哪些考点讲过、哪些还没讲。</p>
      <template v-else>
        <div v-for="(item, i) in items" :key="i" class="item">
          <input v-model="item.number" class="form-input" @input="item.lesson = ''" placeholder="题号" aria-label="题号" />
          <input v-model="item.topic" class="form-input" placeholder="考点或题目" aria-label="考点" @input="item.lesson = ''" />
          <select v-model="item.lesson" class="form-select" aria-label="授课依据">
            <option value="">材料不足</option>
            <option value="untaught">教师确认未讲</option>
            <optgroup label="有授课记录">
              <option v-for="[id, l] of lessons" :key="id" :value="id">{{ l.date }} · {{ l.title }}</option>
            </optgroup>
          </select>
          <input v-model="item.note" class="form-input" :placeholder="item.lesson === 'untaught' ? '请说明未讲范围' : '给家长的说明（选填）'" aria-label="给家长的说明" />
          <button type="button" aria-label="删除题目" @click="items.splice(i, 1)"><Trash2 :size="15" /></button>
          <p v-if="lessons.has(item.lesson)" class="text-caption">课堂原文 · {{ lessons.get(item.lesson)?.content }}</p>
        </div>
        <textarea v-model="advice" class="form-textarea compact" placeholder="下一步学习建议（选填）" aria-label="下一步学习建议" />
        <div class="row">
          <p class="text-caption">请核实题号、考点和授课依据。缺少记录的题目会单列为「材料不足」。</p>
          <AppButton variant="primary" :disabled="!valid" @click="preview = true">预览家长版报告</AppButton>
        </div>
      </template>
    </template>
    <ReportPreviewModal :open="preview" title="家长版 · 试卷与课堂对照" :markdown-content="reportText" @close="preview = false" />
  </section>
</template>

<style scoped>
.coverage, .stack { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.coverage { padding: 20px; font-size: var(--font-size-aux); overflow-wrap: anywhere; container-type: inline-size; }
.row, summary { display: flex; align-items: center; gap: 10px; }
.row { justify-content: space-between; flex-wrap: wrap; }
.selectors { max-width: 100%; }
.selectors select { width: auto; max-width: 100%; }
.columns { display: grid; grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr); gap: 20px; }
aside, .comparison { border-radius: 10px; padding: 18px; background: var(--color-surface-subtle); }
summary { cursor: pointer; padding: 10px 0; color: var(--color-primary); }
summary::after { content: '+'; margin-left: auto; }
details[open] > summary::after { content: '−'; }
details p, .comparison p { white-space: pre-wrap; line-height: 1.7; margin: 8px 0; }
aside details { border-bottom: 1px solid var(--color-border); max-height: 250px; overflow: auto; }
.thumbnails { display: flex; flex-wrap: wrap; gap: 8px; }
.thumbnails img { width: 90px; height: 110px; object-fit: contain; border: 1px solid var(--color-border); }
.compact { min-height: 60px; }
.divider { padding-top: 16px; border-top: 1px solid var(--color-border); }
.item { display: grid; grid-template-columns: 72px 1fr 1fr 1fr 30px; align-items: center; gap: 8px; }
.item > * { min-width: 0; }
.item p { grid-column: 1 / -1; }
.item button { background: none; border: 0; color: var(--color-text-secondary); padding: 6px; }
@container (max-width: 730px) {
  .columns { grid-template-columns: 1fr; }
  .item { grid-template-columns: 72px 1fr 30px; }
  .item select, .item input:last-of-type { grid-column: 1 / -1; }
  .item button { grid-row: 1; grid-column: 3; }
}
</style>
