<script setup lang="ts">
import AiErrorModal from '@/components/student/AiErrorModal.vue'
import { computed, reactive, ref, watch, shallowRef } from 'vue'
import { Sparkles } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import PaperImageInput from './PaperImageInput.vue'
import AiGenerationProgress from './AiGenerationProgress.vue'
import { useGeneration } from './useGeneration'
import BaselinePaperSummary from './BaselinePaperSummary.vue'
import { useRecordDeletion } from './useRecordDeletion'
import { api } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type {
  DiagnosticReportView,
  LegacyAssessmentCatalog,
  PaperAnalysis,
  StudentDetail,
} from '@/types/api'

const aiFailure = shallowRef<{ message: string; retry: () => unknown } | null>(null)

const props = defineProps<{
  open: boolean
  detail: StudentDetail
}>()

const emit = defineEmits<{
  close: []
  generated: [report: DiagnosticReportView]
  draftSaved: []
}>()

const toast = useToastStore()
const generation = useGeneration()
const activeStep = ref<'questionnaire' | 'subject' | 'personality'>('questionnaire')
const loading = ref(false)
const submitting = ref(false)
const error = ref<string | null>(null)
const catalog = ref<LegacyAssessmentCatalog | null>(null)
const subjectPointsLoading = ref(false)
const selectedSubjectId = ref('')
const paperImages = ref<string[]>([])
const pdfBase64 = ref('')
const readingPaper = ref(false)
const analyzingPaper = ref(false)
const { deleting, remove } = useRecordDeletion(() => props.detail.id)
const paperNotes = ref('')
watch(() => [props.open, props.detail.id], () => { generation.reset(); paperNotes.value = ''; baselinePaper.value = null; baselineHistory.value = []; draftPaperId.value = null })
const baselinePaper = ref<PaperAnalysis | null>(null)
const baselineHistory = ref<PaperAnalysis[]>([])
const draftPaperId = ref<string | null>(null)

const habitAnswers = reactive<Record<string, string>>({})
const personalityAnswers = reactive<Record<string, string>>({})
const masteryAnswers = reactive<Record<string, string>>({})
const sheetCtrl = reactive<Record<string, string | string[]>>({})
const sheetTrain = reactive<Record<string, string | string[]>>({})
const sheetNote = ref('')
const draftSavedAt = ref<string | null>(null)

interface SheetItemDef {
  k: string
  label: string
  multi?: boolean
  opts: string[]
}

const SHEET_CTRL_GROUPS: Array<{ g: string; items: SheetItemDef[] }> = [
  {
    g: '时间控制',
    items: [
      { k: 'done120', label: '120 分钟内卷面完成度', opts: ['能做完', '不能做完', '有时候能做完或不能做完'] },
      { k: 'timeCtrl', label: '时间控制', opts: ['有控制', '无明确控制', '失控'] },
      { k: 'checkTime', label: '检查时间', opts: ['充裕', '很少', '没有'] },
      { k: 'plus20', label: '增加 20 分钟完成度', opts: ['可以做完', '依然不能', '有的题增时也不能完成'] },
    ],
  },
  {
    g: '题型控制',
    items: [
      { k: 'ch_done', label: '选择题 · 完成度', opts: ['全部会做', '会做但会有错', '最后 1、2 题不会做'] },
      { k: 'ch_err', label: '选择题 · 错误率', opts: ['1~2 道', '3~4 道', '4 道以上'] },
      { k: 'bk_done', label: '填空题 · 完成度', opts: ['全部会做', '会做但会有错', '最后 1、2 题不会做'] },
      { k: 'bk_err', label: '填空题 · 错误率', opts: ['1 道', '2 道', '2 道以上'] },
      { k: 'bs_done', label: '基础解答题', opts: ['全部会做', '会做但会有错', '有的不会做'] },
      { k: 'last3', label: '最后 3 大题', opts: ['会做', '不会做', '会做其中 1~2 小问'] },
      { k: 'geog_alg', label: '几何 / 代数 丢分', opts: ['几何题丢分多', '代数题丢分多'] },
    ],
  },
  {
    g: '其他因素',
    items: [
      { k: 'other', label: '其他失分因素', multi: true, opts: ['粗心错误', '掉步骤', '题意无法理解', '卷面涂改', '草稿情况'] },
    ],
  },
]

const SHEET_TRAIN_ITEMS: SheetItemDef[] = [
  { k: 'review', label: '常规复习', multi: true, opts: ['基础知识', '各类公式', '几何 A 级概念（证明）', '几何 B 级概念（解答）'] },
  { k: 'round', label: '总复习进度', opts: ['未开始', '第一轮', '第二轮', '第三轮', '第四轮', '临门一脚'] },
  { k: 'special', label: '专项训练', multi: true, opts: ['辅助线专题', '函数专题', '解三角形专题', '直线与圆专题', '轴对称图形专题'] },
  { k: 'calc', label: '综合计算能力训练', multi: true, opts: ['公式选择', '公式变换', '复杂计算', '三角函数计算', '解复杂方程'] },
  { k: 'skill', label: '解题技巧训练', multi: true, opts: ['选择题排除判断', '数形结合训练', '化归思想的运用', '运用方程'] },
  { k: 'amount', label: '训练量', opts: ['每周 4~5 份', '每周 2~3 份', '每周 1 份', '无'] },
]

const form = reactive({
  consultationContext: '',
  familyContext: '',
  parentCoreNeeds: '',
  recentScore: '' as string | number,
  recentTotal: '' as string | number,
  usualScore: '' as string | number,
  expectedScore: '' as string | number,
  classRank: '',
  trend: '稳定',
  entrancePaperName: '',
  entrancePaperText: '',
  personalityNote: '',
  communicationPreference: '',
})

const MASTERY_OPTIONS = ['掌握较好', '掌握一般', '掌握不理想', '未学到'] as const

const selectedSubjectMeta = computed(() =>
  catalog.value?.subjects.find((s) => s.subjectId === selectedSubjectId.value) ?? null,
)
const showSheetTags = computed(() => {
  const id = selectedSubjectId.value
  const name = selectedSubjectMeta.value?.subjectName || ''
  return id === 'junior-math' || id === 'senior-math' || name.includes('数学')
})

function draftKey() {
  return `assessment_draft:${props.detail.id}`
}

function toggleSheetTag(store: Record<string, string | string[]>, key: string, option: string, multi?: boolean) {
  if (multi) {
    const list = Array.isArray(store[key]) ? [...(store[key] as string[])] : []
    const idx = list.indexOf(option)
    if (idx >= 0) list.splice(idx, 1)
    else list.push(option)
    store[key] = list
  } else {
    store[key] = store[key] === option ? '' : option
  }
}

function isSheetTagOn(store: Record<string, string | string[]>, key: string, option: string, multi?: boolean) {
  if (multi) return Array.isArray(store[key]) && (store[key] as string[]).includes(option)
  return store[key] === option
}

async function saveDraft() {
  try {
    const now = new Date().toISOString()
    localStorage.setItem(draftKey(), JSON.stringify({
      savedAt: now,
      activeStep: activeStep.value,
      selectedSubjectId: selectedSubjectId.value,
      form: { ...form },
      habitAnswers: { ...habitAnswers },
      personalityAnswers: { ...personalityAnswers },
      masteryAnswers: { ...masteryAnswers },
      sheetCtrl: JSON.parse(JSON.stringify(sheetCtrl)),
      sheetTrain: JSON.parse(JSON.stringify(sheetTrain)),
      sheetNote: sheetNote.value,
      baselinePaperId: baselinePaper.value?.id || null,
    }))
    draftSavedAt.value = now
    await api.saveAssessmentDraft(props.detail.id, buildPayload(), true)
    emit('draftSaved')
    toast.success('已暂存草稿，下次打开可继续填写')
  } catch (err) {
    toast.warning(err instanceof Error ? err.message : '草稿保存失败，请检查浏览器存储权限')
  }
}

function restoreDraft() {
  try {
    const raw = localStorage.getItem(draftKey())
    if (!raw) return false
    const data = JSON.parse(raw)
    if (data.activeStep) activeStep.value = data.activeStep
    if (data.selectedSubjectId) selectedSubjectId.value = data.selectedSubjectId
    if (data.form) Object.assign(form, data.form)
    if (data.habitAnswers) Object.assign(habitAnswers, data.habitAnswers)
    if (data.personalityAnswers) Object.assign(personalityAnswers, data.personalityAnswers)
    if (data.masteryAnswers) Object.assign(masteryAnswers, data.masteryAnswers)
    if (data.sheetCtrl) Object.assign(sheetCtrl, data.sheetCtrl)
    if (data.sheetTrain) Object.assign(sheetTrain, data.sheetTrain)
    if (typeof data.sheetNote === 'string') sheetNote.value = data.sheetNote
    draftPaperId.value = typeof data.baselinePaperId === 'string' ? data.baselinePaperId : null
    draftSavedAt.value = data.savedAt || null
    return true
  } catch {
    return false
  }
}

async function clearDraft(silent = false) {
  try {
    if (!silent) await api.deleteAssessmentDraft(props.detail.id)
    localStorage.removeItem(draftKey())
    draftSavedAt.value = null
    if (!silent) { emit('draftSaved'); toast.info('已清除暂存草稿') }
  } catch {
    if (!silent) toast.warning('清除草稿失败，请重试')
  }
}

async function restoreServerDraft() {
  const id = props.detail.id
  try {
    const data = await api.getStudentAssessments(id)
    if (!props.open || id !== props.detail.id || !data.draft) return
    const draft = data.draft
    const questionnaire = draft.questionnaire as Record<string, unknown>
    const personality = draft.habits_personality as Record<string, unknown>
    const subject = (draft.subject_ability.subjects as Array<Record<string, unknown>> | undefined)?.[0]
    form.consultationContext = String(questionnaire.consultation_context || '')
    form.familyContext = String(questionnaire.family_context || '')
    form.parentCoreNeeds = String(draft.parent_goals.core_needs ?? questionnaire.parent_core_needs ?? props.detail.core_needs ?? '')
    form.personalityNote = String(personality.note || '')
    form.communicationPreference = String(personality.communication_preference || '')
    Object.assign(habitAnswers, questionnaire.habits || personality.habits || {})
    Object.assign(personalityAnswers, personality.answers || {})
    if (subject) {
      selectedSubjectId.value = String(subject.subject_id || selectedSubjectId.value)
      form.recentScore = String(subject.baseline_score ?? subject.recent_score ?? '')
      form.recentTotal = String(subject.max_score ?? '')
      form.usualScore = String(subject.usual_score ?? '')
      form.expectedScore = String(subject.target_score ?? '')
      form.classRank = String(subject.class_rank ?? '')
      form.trend = String(subject.trend || '稳定')
      for (const point of (subject.mastery_points as Array<{id: string; status: string}> || [])) masteryAnswers[point.id] = point.status
      Object.assign(sheetCtrl, subject.sheet_ctrl || {})
      Object.assign(sheetTrain, subject.sheet_train || {})
      sheetNote.value = String(subject.sheet_note || '')
    }
    draftSavedAt.value = draft.updated_at
    draftPaperId.value = (draft.subject_ability.entrance_papers as Array<{ analysis_id?: string }> | undefined)?.[0]?.analysis_id || null
    restoreSelectedPaper()
  } catch {
    // The locally saved form remains available if the server cannot be reached.
  }
}

function compactedSheet(store: Record<string, string | string[]>) {
  const out: Record<string, string | string[]> = {}
  for (const [k, v] of Object.entries(store)) {
    if (Array.isArray(v) && v.length) out[k] = v
    else if (typeof v === 'string' && v.trim()) out[k] = v.trim()
  }
  return out
}
const paperSubject = computed(() => {
  const label = selectedSubjectMeta.value?.subjectName
  return props.detail.subjects?.find(subject => label?.includes(subject)) || label || props.detail.subjects?.[0] || '综合'
})
watch(() => [selectedSubjectId.value, form.entrancePaperName, form.entrancePaperText, paperNotes.value, paperImages.value, pdfBase64.value], () => { baselinePaper.value = null; draftPaperId.value = null }, { flush: 'sync' })

async function loadBaselineHistory() {
  const id = props.detail.id
  try {
    const result = await api.getBaselinePaperAnalyses(id)
    if (props.detail.id === id) {
      baselineHistory.value = [...result.items].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
      restoreSelectedPaper()
    }
  } catch {
    toast.warning('未能读取历史入学试卷')
  }
}

function selectBaselinePaper(report: PaperAnalysis) {
  paperNotes.value = report.wrong_notes || ''
  form.entrancePaperName = report.source_name || ''
  form.entrancePaperText = report.paper_text || ''
  paperImages.value = []
  pdfBase64.value = ''
  baselinePaper.value = report
  draftPaperId.value = report.id
}

function restoreSelectedPaper() {
  const saved = baselineHistory.value.find(item => item.id === draftPaperId.value)
  if (saved) selectBaselinePaper(saved)
}

async function parseBaselinePaper() {
  if (analyzingPaper.value || readingPaper.value || submitting.value || (!paperImages.value.length && !pdfBase64.value && !form.entrancePaperText.trim())) return
  analyzingPaper.value = true
  try {
    const report = await generation.run(stream => api.extractBaselinePaper(props.detail.id, {
      subject: paperSubject.value,
      stage: 'baseline',
      wrong_notes: paperNotes.value.trim(),
      source_name: form.entrancePaperName.trim() || paperSubject.value + '入学试卷',
      paper_text: form.entrancePaperText.trim(),
      pdf_base64: pdfBase64.value || undefined, images: !pdfBase64.value && paperImages.value.length ? paperImages.value : undefined,
    }, stream))
    if (!report) return
    baselinePaper.value = report
    draftPaperId.value = report.id
    baselineHistory.value = [baselinePaper.value, ...baselineHistory.value.filter(report => report.id !== baselinePaper.value?.id)]
    emit('draftSaved')
    toast.success('入学试卷已解析')
  } finally {
    analyzingPaper.value = false
  }
}

async function deleteBaselinePaper(report: PaperAnalysis) {
  if (!await remove(report.id, '这份入学试卷记录', id => api.deleteBaselinePaperAnalysis(id, report.id))) return
  baselineHistory.value = baselineHistory.value.filter(item => item.id !== report.id)
  if (baselinePaper.value?.id === report.id) { baselinePaper.value = null; draftPaperId.value = null }
  emit('draftSaved')
}

const gradeGroups = computed(() => catalog.value?.subject?.gradeGroups ?? [])

async function loadCatalog(subjectId?: string) {
  if (!subjectId) loading.value = true
  else subjectPointsLoading.value = true
  error.value = null
  try {
    const res = await api.getLegacyAssessmentCatalog(subjectId)
    catalog.value = res
    if (!selectedSubjectId.value && res.subjects.length > 0) {
      const preferred = res.subjects.find((s) =>
        props.detail.subjects?.some((sub) => s.subjectName.includes(sub)),
      )
      selectedSubjectId.value = preferred?.subjectId || res.subjects[0].subjectId
      if (!subjectId) {
        await loadCatalog(selectedSubjectId.value)
      }
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载测评题库失败'
  } finally {
    loading.value = false
    subjectPointsLoading.value = false
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      const restored = restoreDraft()
      if (!restored) {
        const observation = props.detail.current_habits_personality
        if (observation) {
          form.personalityNote = String(observation.note ?? '')
          form.communicationPreference = String(observation.communication_preference ?? '')
          Object.assign(habitAnswers, observation.habits || {})
          Object.assign(personalityAnswers, observation.answers || {})
        }
        if (props.detail.assessment_status === 'draft') void restoreServerDraft()
      }
      if (!form.parentCoreNeeds && props.detail.core_needs) {
        form.parentCoreNeeds = props.detail.core_needs
      }
      if (!catalog.value) loadCatalog(restored ? selectedSubjectId.value || undefined : undefined)
      loadBaselineHistory()
    }
  }, { immediate: true },
)

watch(selectedSubjectId, (nextId, prevId) => {
  if (props.open && nextId && nextId !== prevId && catalog.value?.subject?.subjectId !== nextId) {
    loadCatalog(nextId)
  }
})

function numericScore(value: string | number) {
  return value === '' ? null : Number(value)
}

function buildPayload() {
    const subjectName = selectedSubjectMeta.value?.subjectName || props.detail.subjects?.[0] || '综合'
    const masteryList = Object.entries(masteryAnswers)
      .filter(([, v]) => Boolean(v))
      .map(([id, status]) => ({ id, status }))

    const ctrlPayload = compactedSheet(sheetCtrl)
    const trainPayload = compactedSheet(sheetTrain)
    const notePayload = sheetNote.value.trim()

    return {
      questionnaire: {
        consultation_context: form.consultationContext.trim(),
        family_context: form.familyContext.trim(),
        parent_core_needs: form.parentCoreNeeds.trim(),
        habits: { ...habitAnswers },
      },
      subject_ability: {
        subjects: [
          {
            subject_id: selectedSubjectId.value || 'custom',
            subject_name: subjectName,
            baseline_score: numericScore(form.recentScore),
            recent_score: numericScore(form.recentScore),
            recent_total: numericScore(form.recentTotal),
            max_score: numericScore(form.recentTotal),
            usual_score: numericScore(form.usualScore),
            expected_score: numericScore(form.expectedScore),
            target_score: numericScore(form.expectedScore),
            class_rank: form.classRank.trim() || null,
            rank: form.classRank.trim() || null,
            trend: form.trend,
            mastery_points: masteryList,
            knowledge_self_assessment: masteryList,
            ...(Object.keys(ctrlPayload).length ? { sheet_ctrl: ctrlPayload } : {}),
            ...(Object.keys(trainPayload).length ? { sheet_train: trainPayload } : {}),
            ...(notePayload ? { sheet_note: notePayload } : {}),
          },
        ],
        entrance_papers:
          baselinePaper.value
            ? [{
                analysis_id: baselinePaper.value.id,
              }]
            : form.entrancePaperName.trim() || form.entrancePaperText.trim()
            ? [
                {
                  source_name: form.entrancePaperName.trim() || `${subjectName}入学试卷`,
                  paper_text: form.entrancePaperText.trim(),
                },
              ]
            : [],
      },
      habits_personality: {
        habits: { ...habitAnswers },
        personality_answers: { ...personalityAnswers },
        answers: { ...personalityAnswers },
        note: form.personalityNote.trim(),
        communication_preference: form.communicationPreference.trim(),
      },
      parent_goals: {
        core_needs: form.parentCoreNeeds.trim(),
      },
    }

}

async function handleGenerate() {
  if (submitting.value || readingPaper.value || analyzingPaper.value) return
  const fullScore = numericScore(form.recentTotal)
  const scores = [form.recentScore, form.usualScore, form.expectedScore].map(numericScore)
  if (scores.some(score => score !== null && (!Number.isFinite(score) || score < 0 || !fullScore || score > fullScore))
      || (fullScore !== null && (!Number.isFinite(fullScore) || fullScore <= 0))) {
    toast.warning('请输入有效分数，入学基线分和目标分须在满分以内')
    return
  }
  if (catalog.value?.personality.some(question => !personalityAnswers[String(question.id)])) {
    activeStep.value = 'personality'
    toast.warning('请完成 8 道四色性格题')
    return
  }
  if ((paperImages.value.length || pdfBase64.value || form.entrancePaperText.trim()) && !baselinePaper.value) {
    await parseBaselinePaper()
    if (!baselinePaper.value) return
  }
  submitting.value = true
  try {
    const payload = buildPayload()
    const report = await api.generateDiagnosticReport(props.detail.id, payload)
    await clearDraft(true)
    form.entrancePaperName = ''
    form.entrancePaperText = ''
    paperNotes.value = ''
    paperImages.value = []
    pdfBase64.value = ''
    toast.success('入学测评报告和学情摘要已生成')
    emit('generated', report)
    emit('close')
  } catch (err) {
    aiFailure.value = { message: err instanceof Error ? err.message : '生成《学情诊断报告》失败', retry: handleGenerate }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AiErrorModal :failure="aiFailure" @close="aiFailure = null" />
  <AppDrawer
    :open="open"
    :title="`${detail.name} · 入学测评`"
    width="680px"
    @close="emit('close')"
  >
    <div v-if="loading" class="drawer-state">
      <StatePanel mode="loading" title="正在加载测评题库…" />
    </div>
    <div v-else-if="error" class="drawer-state">
      <StatePanel mode="error" title="无法加载题库" :description="error" @retry="loadCatalog()" />
    </div>

    <div v-else-if="catalog" class="legacy-assess">
      <div class="step-row" role="tablist" aria-label="入学测评三个模块">
        <button
          type="button"
          class="step-btn"
          :class="{ 'is-active': activeStep === 'questionnaire' }"
          @click="activeStep = 'questionnaire'"
        >
          1. 问卷调查（含诉求）
        </button>
        <button
          type="button"
          class="step-btn"
          :class="{ 'is-active': activeStep === 'subject' }"
          @click="activeStep = 'subject'"
        >
          2. 学科分析
        </button>
        <button
          type="button"
          class="step-btn"
          :class="{ 'is-active': activeStep === 'personality' }"
          @click="activeStep = 'personality'"
        >
          3. 性格分析（8题四色）
        </button>
      </div>

      <!-- 模块 1：问卷调查（家长核心诉求合并在此） -->
      <div v-if="activeStep === 'questionnaire'" class="module-pane">
        <p class="text-caption">
          由顾问或班主任在与家长沟通时同步记录，避免要求家长重复填表。
        </p>

        <label class="field">
          <span class="field__label">家长核心诉求与期望</span>
          <textarea
            v-model="form.parentCoreNeeds"
            class="form-textarea"
            rows="3"
            placeholder="例如：希望初三上期中后稳住数学 105+，重点改掉拖延和不订正错题的习惯…"
          />
        </label>

        <div class="two-col">
          <label class="field">
            <span class="field__label">咨询背景 / 顾虑</span>
            <textarea
              v-model="form.consultationContext"
              class="form-textarea"
              rows="2"
              placeholder="如：对比大班课，更关注纠错与课后跟进"
            />
          </label>
          <label class="field">
            <span class="field__label">家庭情况与作息说明</span>
            <textarea
              v-model="form.familyContext"
              class="form-textarea"
              rows="2"
              placeholder="如：父母工作忙，晚间主要自主完成作业"
            />
          </label>
        </div>

        <div class="sub-box">
          <strong class="field__label">学习习惯（6 项）</strong>
          <div class="habit-grid">
            <label v-for="h in catalog.habits" :key="h.key" class="field">
              <span class="text-caption">{{ h.label }}</span>
              <select v-model="habitAnswers[h.key]" class="form-select">
                <option value="">暂未了解</option>
                <option v-for="opt in h.options" :key="opt" :value="opt">{{ opt }}</option>
              </select>
            </label>
          </div>
        </div>
      </div>

      <!-- 模块 2：学科分析 -->
      <div v-else-if="activeStep === 'subject'" class="module-pane">
        <label class="field">
          <span class="field__label">选择测评学段科目（共 {{ catalog.subjects.length }} 套）</span>
          <select v-model="selectedSubjectId" class="form-select" :disabled="analyzingPaper || readingPaper || submitting">
            <option v-for="sub in catalog.subjects" :key="sub.subjectId" :value="sub.subjectId">
              {{ sub.subjectName }}
            </option>
          </select>
        </label>

        <div class="score-grid">
          <label class="field">
            <span class="text-caption">入学基线分</span>
            <input v-model="form.recentScore" type="number" min="0" step="any" class="form-input tabular-nums" placeholder="如 82" />
          </label>
          <label class="field">
            <span class="text-caption">满分</span>
            <input v-model="form.recentTotal" type="number" min="0" step="any" class="form-input tabular-nums" placeholder="如 120" />
          </label>
          <label class="field">
            <span class="text-caption">平时成绩</span>
            <input v-model="form.usualScore" type="number" min="0" step="any" class="form-input tabular-nums" placeholder="如 85" />
          </label>
          <label class="field">
            <span class="text-caption">目标分</span>
            <input v-model="form.expectedScore" type="number" min="0" step="any" class="form-input tabular-nums" placeholder="如 108" />
          </label>
          <label class="field">
            <span class="text-caption">班级排名</span>
            <input v-model="form.classRank" class="form-input" placeholder="如 24/48" />
          </label>
          <label class="field">
            <span class="text-caption">近期趋势</span>
            <select v-model="form.trend" class="form-select">
              <option value="上升">上升</option>
              <option value="稳定">稳定</option>
              <option value="波动">波动</option>
              <option value="下滑">下滑</option>
            </select>
          </label>
        </div>

        <div class="sub-box">
          <div class="box-head">
            <strong class="field__label">知识点自评</strong>
            <AppBadge tone="neutral">{{ selectedSubjectMeta?.subjectName }}</AppBadge>
          </div>
          <p v-if="subjectPointsLoading" class="text-caption">正在切换科目知识点…</p>
          <div v-else class="kp-groups">
            <div v-for="group in gradeGroups.slice(0, 3)" :key="group.grade" class="kp-group">
              <div class="text-caption kp-group__title">{{ group.grade }}</div>
              <div v-for="pt in group.points.slice(0, 12)" :key="pt.id" class="kp-row">
                <span class="kp-row__name text-aux">{{ pt.name }}</span>
                <select v-model="masteryAnswers[pt.id]" class="form-select kp-row__select">
                  <option value="">未勾选</option>
                  <option v-for="opt in MASTERY_OPTIONS" :key="opt" :value="opt">{{ opt }}</option>
                </select>
              </div>
            </div>
          </div>
        </div>

        <div v-if="showSheetTags" class="sub-box">
          <div class="box-head">
            <strong class="field__label">卷面控制 / 训练情况（按实际表现点选，选填）</strong>
            <AppBadge tone="neutral">数学快捷标签</AppBadge>
          </div>
          <div class="sheet-section">
            <div class="sheet-title">卷面控制</div>
            <div v-for="group in SHEET_CTRL_GROUPS" :key="group.g" class="sheet-group">
              <div v-for="item in group.items" :key="item.k" class="sheet-row">
                <span class="sheet-label text-caption">{{ item.label }}</span>
                <div class="sheet-opts">
                  <button
                    v-for="opt in item.opts"
                    :key="opt"
                    type="button"
                    class="sheet-btn"
                    :class="{ 'is-picked': isSheetTagOn(sheetCtrl, item.k, opt, item.multi) }"
                    @click="toggleSheetTag(sheetCtrl, item.k, opt, item.multi)"
                  >
                    {{ opt }}
                  </button>
                </div>
              </div>
            </div>
          </div>
          <div class="sheet-section">
            <div class="sheet-title">训练情况</div>
            <div v-for="item in SHEET_TRAIN_ITEMS" :key="item.k" class="sheet-row">
              <span class="sheet-label text-caption">{{ item.label }}</span>
              <div class="sheet-opts">
                <button
                  v-for="opt in item.opts"
                  :key="opt"
                  type="button"
                  class="sheet-btn"
                  :class="{ 'is-picked': isSheetTagOn(sheetTrain, item.k, opt, item.multi) }"
                  @click="toggleSheetTag(sheetTrain, item.k, opt, item.multi)"
                >
                  {{ opt }}
                </button>
              </div>
            </div>
          </div>
          <label class="field">
            <span class="text-caption">卷面控制 / 训练备注（选填）</span>
            <input v-model="sheetNote" class="form-input" placeholder="其他需要补充的考场或训练情况" />
          </label>
        </div>

        <div class="sub-box">
          <strong class="field__label">可选：入学历史试卷（不解析试卷也可直接生成诊断报告）</strong>
          <input
            v-model="form.entrancePaperName"
            :disabled="analyzingPaper || readingPaper || submitting" maxlength="255"
            class="form-input"
            placeholder="试卷名称（如：九上期中数学卷）"
          />
          <textarea
            v-model="form.entrancePaperText"
            :disabled="analyzingPaper || readingPaper || submitting"
            class="form-textarea"
            rows="3"
            placeholder="可粘贴试卷错题描述、题目文字或题型分值分布；无试卷可留空"
          />
          <PaperImageInput v-model:images="paperImages" v-model:pdf-base64="pdfBase64" :disabled="analyzingPaper || submitting" @reading="readingPaper = $event" @selected="form.entrancePaperName = $event" />
          <label class="field">
            <span class="text-caption">补充说明（选填，只需总成绩和错题号）</span>
            <textarea v-model="paperNotes" :disabled="analyzingPaper || submitting" class="form-textarea" rows="2" placeholder="如 110/150，错题 8、18、19" />
          </label>
          <AppButton :loading="analyzingPaper" :disabled="readingPaper || submitting || (!paperImages.length && !pdfBase64 && !form.entrancePaperText.trim())" @click="parseBaselinePaper">解析入学试卷</AppButton>
          <AiGenerationProgress :state="generation.state" @stop="generation.stop" @retry="parseBaselinePaper" />
          <BaselinePaperSummary v-if="baselinePaper" :report="baselinePaper" />
          <details v-if="baselineHistory.length">
            <summary>历史入学试卷（{{ baselineHistory.length }}）</summary>
            <div v-for="report in baselineHistory" :key="report.id">
              <AppButton size="sm" :disabled="analyzingPaper || submitting || readingPaper || report.subject !== paperSubject" @click="selectBaselinePaper(report)">{{ report.subject }} · {{ report.source_name || report.created_at.slice(0, 10) }} · {{ baselinePaper?.id === report.id ? '本次已选' : '已解析' }}</AppButton>
              <AppButton size="sm" variant="danger" :loading="deleting === report.id" :disabled="analyzingPaper || submitting || readingPaper" @click="deleteBaselinePaper(report)">删除</AppButton>
            </div>
          </details>
        </div>
      </div>

      <!-- 模块 3：性格分析 -->
      <div v-else class="module-pane">
        <p class="text-caption">
          完成 8 道性格题，了解性格特点与学习习惯的关系。
        </p>
        <div v-for="q in catalog.personality" :key="q.id" class="pers-card">
          <div class="pers-card__title">{{ q.id }}. {{ q.title }}</div>
          <div class="pers-options">
            <label
              v-for="ch in q.choices"
              :key="ch.label"
              class="pers-opt"
              :class="{ 'is-picked': personalityAnswers[String(q.id)] === ch.label }"
            >
              <input
                v-model="personalityAnswers[String(q.id)]"
                type="radio"
                :name="`pers-${q.id}`"
                :value="ch.label"
              />
              <span class="text-aux"><strong>{{ ch.label }}.</strong> {{ ch.text }}</span>
            </label>
          </div>
        </div>
        <label class="field">
          <span class="field__label">沟通偏好</span>
          <textarea v-model="form.communicationPreference" class="form-textarea" rows="2" />
        </label>
        <label class="field">
          <span class="field__label">观察补充（可随时更新）</span>
          <textarea
            v-model="form.personalityNote"
            class="form-textarea"
            rows="2"
            placeholder="例如：课堂主动性强，但遇到长题干容易急躁跳步"
          />
        </label>
      </div>

      <div v-if="draftSavedAt" class="draft-banner">
        <span class="text-caption">已恢复上次暂存草稿（{{ draftSavedAt.slice(0, 16).replace('T', ' ') }}）</span>
        <button type="button" class="draft-clear" @click="clearDraft()">清除草稿</button>
      </div>

      <footer class="drawer-footer">
        <AppButton variant="secondary" @click="emit('close')">取消</AppButton>
        <AppButton variant="secondary" :disabled="submitting" @click="saveDraft">暂存草稿（下次接着填）</AppButton>
        <AppButton variant="primary" :loading="submitting" :disabled="readingPaper || analyzingPaper || submitting" @click="handleGenerate">
          <Sparkles :size="15" aria-hidden="true" />
          {{ submitting ? '正在生成报告…' : '生成入学测评报告' }}
        </AppButton>
      </footer>
    </div>
  </AppDrawer>
</template>

<style src="@/styles/modules/assessment-legacy-drawer.css" scoped></style>
