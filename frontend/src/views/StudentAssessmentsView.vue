<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  Printer,
  RefreshCw,
  Save,
  Sparkles,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  AssessmentData,
  AssessmentsResponse,
  DiagnosticReport,
  DimensionMap,
  JsonValue,
  StudentDetail,
} from '@/types/api'
import { ROLE_LABEL, STUDENT_STATUS_LABEL } from '@/utils/labels'
import { canEditAssessment } from '@/utils/permissions'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const studentId = computed(() => String(route.params.id || ''))
const canSaveDraft = computed(() => canEditAssessment(session.role))
let loadSeq = 0

const loading = ref(true)
const error = ref<string | null>(null)
const detail = ref<StudentDetail | null>(null)
const data = ref<AssessmentsResponse | null>(null)

const savingDraft = ref(false)
const updatingHabits = ref(false)

// Structured editable fields for the 4 dimensions (multi-subject map prevents overwriting)
interface SubjectAbilityEntry {
  level: string
  weakPoints: string
}
const abilityMap = reactive<Record<string, SubjectAbilityEntry>>({})
const activeAbilitySubject = ref('数学')
const newAbilitySubject = ref('')

const form = reactive({
  learningHistory: '',
  schoolSchedule: '',
  questionnaireExtra: {} as DimensionMap,

  abilityExtra: {} as DimensionMap,

  habitObservation: '',
  communicationStyle: '',
  habitsExtra: {} as DimensionMap,

  parentCoreNeed: '',
  parentTargetGoal: '',
  parentTimelineExpectation: '',
  parentExtra: {} as DimensionMap,
})

const abilitySubjects = computed(() => Object.keys(abilityMap))
const currentAbility = computed<SubjectAbilityEntry>(() => {
  const key = activeAbilitySubject.value || '数学'
  if (!abilityMap[key]) {
    abilityMap[key] = { level: '', weakPoints: '' }
  }
  return abilityMap[key]
})

const livingHabitsNote = ref('')
const livingCommunication = ref('')

const baseline = computed(() => data.value?.baseline_snapshot ?? null)
const reportList = computed<{ key: string; report: DiagnosticReport; audience: 'internal' | 'parent' }[]>(() => {
  const src = baseline.value?.reports
  if (!src) return []
  return [
    { key: 'comprehensive_diagnosis', report: src.comprehensive_diagnosis, audience: 'internal' },
    { key: 'weakness_analysis', report: src.weakness_analysis, audience: 'internal' },
    { key: 'teaching_suggestion', report: src.teaching_suggestion, audience: 'internal' },
    { key: 'parent_goals_record', report: src.parent_goals_record, audience: 'parent' },
  ]
})

function strVal(v: JsonValue | undefined): string {
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return ''
}

function hydrateFromDimension(source?: AssessmentData | null) {
  const q = source?.questionnaire ?? {}
  const a = source?.subject_ability ?? {}
  const h = source?.habits_personality ?? {}
  const p = source?.parent_goals ?? {}

  form.learningHistory = strVal(q['学习经历'])
  form.schoolSchedule = strVal(q['校内进度'])
  form.questionnaireExtra = Object.fromEntries(
    Object.entries(q).filter(([k]) => k !== '学习经历' && k !== '校内进度'),
  )

  // 清空并按学科完整回填，切换学科绝不覆盖其他学科数据
  for (const k of Object.keys(abilityMap)) {
    delete abilityMap[k]
  }
  const extra: DimensionMap = {}
  const defaultSubjects = detail.value?.subjects?.length ? detail.value.subjects : ['数学']
  for (const [k, v] of Object.entries(a)) {
    if (k === '初始水平' || k === '薄弱点') continue
    if (typeof v === 'object' && v !== null && !Array.isArray(v)) {
      const subjObj = v as DimensionMap
      abilityMap[k] = {
        level: strVal(subjObj['初始水平']),
        weakPoints: strVal(subjObj['薄弱点']),
      }
    } else {
      extra[k] = v
    }
  }
  if (Object.keys(abilityMap).length === 0) {
    const primary = defaultSubjects[0] || '数学'
    abilityMap[primary] = {
      level: strVal(a['初始水平']),
      weakPoints: strVal(a['薄弱点']),
    }
  }
  activeAbilitySubject.value = Object.keys(abilityMap)[0] || '数学'
  form.abilityExtra = extra

  form.habitObservation = strVal(h['观察']) || strVal(h['学习习惯'])
  form.communicationStyle = strVal(h['沟通偏好'])
  form.habitsExtra = Object.fromEntries(
    Object.entries(h).filter(([k]) => k !== '观察' && k !== '学习习惯' && k !== '沟通偏好'),
  )

  form.parentCoreNeed = strVal(p['核心诉求'])
  form.parentTargetGoal = strVal(p['阶段目标'])
  form.parentTimelineExpectation = strVal(p['期望周期'])
  form.parentExtra = Object.fromEntries(
    Object.entries(p).filter(([k]) => k !== '核心诉求' && k !== '阶段目标' && k !== '期望周期'),
  )
}

function addAbilitySubject() {
  const name = newAbilitySubject.value.trim()
  if (!name) return
  if (!abilityMap[name]) {
    abilityMap[name] = { level: '', weakPoints: '' }
  }
  activeAbilitySubject.value = name
  newAbilitySubject.value = ''
}

function buildAssessmentPayload(): AssessmentData {
  const questionnaire: DimensionMap = { ...form.questionnaireExtra }
  if (form.learningHistory.trim()) questionnaire['学习经历'] = form.learningHistory.trim()
  if (form.schoolSchedule.trim()) questionnaire['校内进度'] = form.schoolSchedule.trim()

  const subject_ability: DimensionMap = { ...form.abilityExtra }
  for (const [subj, entry] of Object.entries(abilityMap)) {
    const subjMap: DimensionMap = {}
    if (entry.level.trim()) subjMap['初始水平'] = entry.level.trim()
    if (entry.weakPoints.trim()) subjMap['薄弱点'] = entry.weakPoints.trim()
    if (Object.keys(subjMap).length > 0) {
      subject_ability[subj] = subjMap
    }
  }

  const habits_personality: DimensionMap = { ...form.habitsExtra }
  if (form.habitObservation.trim()) habits_personality['观察'] = form.habitObservation.trim()
  if (form.communicationStyle.trim()) habits_personality['沟通偏好'] = form.communicationStyle.trim()

  const parent_goals: DimensionMap = { ...form.parentExtra }
  if (form.parentCoreNeed.trim()) parent_goals['核心诉求'] = form.parentCoreNeed.trim()
  if (form.parentTargetGoal.trim()) parent_goals['阶段目标'] = form.parentTargetGoal.trim()
  if (form.parentTimelineExpectation.trim()) parent_goals['期望周期'] = form.parentTimelineExpectation.trim()

  return { questionnaire, subject_ability, habits_personality, parent_goals }
}

function hydrateLivingHabits(map: DimensionMap) {
  livingHabitsNote.value = strVal(map.note) || strVal(map['观察']) || strVal(map['学习习惯'])
  livingCommunication.value = strVal(map.communication_preference) || strVal(map['沟通偏好'])
}

async function loadAll(force = false) {
  if (!studentId.value) return
  const seq = ++loadSeq
  loading.value = true
  error.value = null
  detail.value = null
  data.value = null
  try {
    if (!session.me) await session.loadMe()
    const [d, a] = await Promise.all([
      appData.fetchStudentDetail(studentId.value, force),
      api.getStudentAssessments(studentId.value),
    ])
    if (seq !== loadSeq) return
    detail.value = d
    data.value = a
    hydrateFromDimension(a.draft || a.baseline_snapshot?.assessment || null)
    hydrateLivingHabits(a.current_habits_personality)
  } catch (err) {
    if (seq !== loadSeq) return
    detail.value = null
    data.value = null
    error.value = err instanceof Error ? err.message : '加载入学测评失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function handleSaveDraft() {
  if (!canSaveDraft.value) {
    toast.warning(`当前身份为「${ROLE_LABEL[session.role]}」，无权保存测评草稿`)
    return
  }
  savingDraft.value = true
  try {
    const saved = await api.saveAssessmentDraft(studentId.value, buildAssessmentPayload())
    if (data.value) {
      data.value = { ...data.value, draft: saved }
    }
    toast.success('已暂存四维测评草稿')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '暂存草稿失败')
  } finally {
    savingDraft.value = false
  }
}

function openCurrentAssessment() {
  router.push({ name: 'student-detail', params: { id: studentId.value }, hash: '#enrollment' })
}

async function handleUpdateHabits() {
  updatingHabits.value = true
  try {
    const payload: DimensionMap = {}
    if (livingHabitsNote.value.trim()) payload['观察'] = livingHabitsNote.value.trim()
    if (livingCommunication.value.trim()) payload['沟通偏好'] = livingCommunication.value.trim()
    const res = await api.updateStudentHabits(studentId.value, payload)
    if (data.value) {
      data.value = { ...data.value, current_habits_personality: res.habits_personality }
    }
    toast.success('已更新动态习惯观察')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '更新失败')
  } finally {
    updatingHabits.value = false
  }
}

function printReports() {
  window.print()
}

watch(studentId, () => loadAll(true))
watch(() => session.roleVersion, () => loadAll(true))
onMounted(() => loadAll(true))
</script>

<template>
  <PageShell class="assess-page">
    <div class="back-row no-print">
      <button type="button" class="back-link" @click="router.push(`/students/${encodeURIComponent(studentId)}`)">
        <ArrowLeft :size="15" aria-hidden="true" />
        返回学生档案
      </button>
      <div class="back-row__right">
        <AppButton
          v-if="reportList.length > 0"
          variant="primary"
          size="sm"
          @click="router.push(`/students/${encodeURIComponent(studentId)}#enrollment`)"
        >
          查看完整测评报告 / PDF
        </AppButton>
        <AppButton v-if="reportList.length > 0" variant="secondary" size="sm" @click="printReports">
          <Printer :size="14" aria-hidden="true" />
          打印诊断报告
        </AppButton>
        <AppButton variant="ghost" size="sm" @click="loadAll(true)">
          <RefreshCw :size="14" aria-hidden="true" />
          刷新
        </AppButton>
      </div>
    </div>

    <div v-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载四维入学测评…" />
    </div>
    <div v-else-if="error" class="surface-card">
      <StatePanel mode="error" title="无法加载测评数据" :description="error" @retry="loadAll(true)" />
    </div>

    <template v-else-if="detail && data">
      <!-- 顶部身份栏 -->
      <section class="surface-card identity-bar no-print">
        <div class="identity-bar__info">
          <div class="identity-bar__title-row">
            <h1 class="page-title">{{ detail.name }} · 四维入学测评</h1>
            <AppBadge tone="neutral">{{ detail.id }}</AppBadge>
            <AppBadge :tone="data.status === 'enrolled' || data.status === 'studying' ? 'success' : 'warning'">
              {{ STUDENT_STATUS_LABEL[data.status] }}
            </AppBadge>
          </div>
          <p class="text-aux">
            {{ detail.campus }} · {{ detail.school }} {{ detail.grade }} · 负责人：{{ detail.owner }}
            <span v-if="detail.subjects?.length"> · 科目：{{ detail.subjects.join('、') }}</span>
          </p>
        </div>

        <div class="identity-bar__actions">
          <AppButton variant="secondary" @click="openCurrentAssessment">
            <Sparkles :size="15" aria-hidden="true" />
            前往三步入学测评
          </AppButton>
          <AppButton v-if="!baseline" variant="secondary" :loading="savingDraft" :disabled="!canSaveDraft" @click="handleSaveDraft">
            <Save :size="15" aria-hidden="true" />
            暂存草稿
          </AppButton>
        </div>
      </section>

      <div class="assess-grid">
        <!-- 左栏：四维采集表 -->
        <section class="surface-card form-card no-print">
          <div class="form-card__head">
            <h2 class="section-title">四维入学信息采集</h2>
            <AppBadge v-if="baseline" tone="neutral">已有测评</AppBadge>
            <AppBadge v-else-if="data.draft" tone="warning">草稿已保存</AppBadge>
          </div>

          <fieldset class="dim-block" :disabled="Boolean(baseline) || !canSaveDraft">
            <legend class="dim-legend">1. 入学问卷（学习经历与校内进度）</legend>
            <label class="field">
              <span class="field__label">过往学习经历</span>
              <textarea v-model="form.learningHistory" class="form-textarea short-ta" placeholder="如：近期开始学习一次函数 / 有理数运算…" />
            </label>
            <label class="field">
              <span class="field__label">校内教学进度</span>
              <input v-model="form.schoolSchedule" type="text" class="form-input" placeholder="如：已讲至第三章" />
            </label>
          </fieldset>

          <fieldset class="dim-block" :disabled="Boolean(baseline) || !canSaveDraft">
            <legend class="dim-legend">2. 学科初始能力与薄弱点（支持多学科切换不覆盖）</legend>
            <div class="subj-tab-row">
              <button
                v-for="subj in abilitySubjects"
                :key="subj"
                type="button"
                class="subj-tab"
                :class="{ 'is-active': activeAbilitySubject === subj }"
                @click="activeAbilitySubject = subj"
              >
                {{ subj }}
              </button>
              <div v-if="!baseline && canSaveDraft" class="subj-add-inline">
                <input
                  v-model="newAbilitySubject"
                  type="text"
                  class="form-input subj-add-input"
                  placeholder="新增学科…"
                  aria-label="新增测评学科"
                  @keyup.enter.prevent="addAbilitySubject"
                />
                <AppButton variant="secondary" size="sm" @click="addAbilitySubject">添加</AppButton>
              </div>
            </div>
            <label class="field">
              <span class="field__label">{{ activeAbilitySubject }} · 初始水平（客观描述）</span>
              <textarea v-model="currentAbility.level" class="form-textarea short-ta" placeholder="如：基础题可独立完成，综合应用需提示" />
            </label>
            <label class="field">
              <span class="field__label">{{ activeAbilitySubject }} · 候选薄弱点</span>
              <input v-model="currentAbility.weakPoints" type="text" class="form-input" placeholder="如：负数符号运算、审题漏读条件" />
            </label>
          </fieldset>

          <fieldset class="dim-block" :disabled="Boolean(baseline) || !canSaveDraft">
            <legend class="dim-legend">3. 学习习惯与性格倾向</legend>
            <div class="notice-strip">
              <AlertTriangle :size="14" aria-hidden="true" />
              <span>性格与学习习惯仅辅助教学沟通，不贴固定标签，后续可在下方独立卡片中随表现动态更新。</span>
            </div>
            <label class="field">
              <span class="field__label">课堂与作业习惯观察</span>
              <textarea v-model="form.habitObservation" class="form-textarea short-ta" placeholder="如：尝试独立完成例题后再提问" />
            </label>
            <label class="field">
              <span class="field__label">沟通偏好</span>
              <input v-model="form.communicationStyle" type="text" class="form-input" placeholder="如：鼓励后更愿表达思路" />
            </label>
          </fieldset>

          <fieldset class="dim-block" :disabled="Boolean(baseline) || !canSaveDraft">
            <legend class="dim-legend">4. 家长核心诉求与期望目标</legend>
            <label class="field">
              <span class="field__label">家长核心诉求</span>
              <textarea v-model="form.parentCoreNeed" class="form-textarea short-ta" placeholder="如：先巩固基础计算与课堂专注度" />
            </label>
            <div class="form-row-2">
              <label class="field">
                <span class="field__label">阶段期望目标</span>
                <input v-model="form.parentTargetGoal" type="text" class="form-input" placeholder="如：期中基础题不失分" />
              </label>
              <label class="field">
                <span class="field__label">期望周期</span>
                <input v-model="form.parentTimelineExpectation" type="text" class="form-input" placeholder="如：本学期末前" />
              </label>
            </div>
          </fieldset>

          <p v-if="!baseline && !canSaveDraft" class="text-caption">
            提示：当前为「{{ ROLE_LABEL[session.role] }}」身份，仅支持预览诊断报告；保存草稿请切换至授权角色。
          </p>
        </section>

        <!-- 右栏：四份诊断材料 + 动态习惯更新 -->
        <div class="assess-side">
          <section class="surface-card reports-card printable-area">
            <div class="print-header">
              <h1>{{ detail.name }}（{{ detail.id }}）· 入学四维诊断报告</h1>
              <p>{{ detail.campus }} · {{ detail.school }} {{ detail.grade }} · 基准日期 {{ session.today || '—' }}</p>
            </div>
            <div class="reports-card__head">
              <div>
                <h2 class="section-title">四份初始诊断材料</h2>
                <p class="text-caption">
                  <template v-if="baseline">已有保存的历史测评记录，可在学生详情中继续新增测评</template>
                  <template v-else>在三步入学测评中生成完整高定版报告</template>
                </p>
              </div>
              <AppBadge v-if="baseline" tone="neutral">已有测评</AppBadge>
            </div>

            <div v-if="reportList.length === 0" class="empty-reports">
              <StatePanel
                mode="empty"
                title="尚未生成诊断报告"
                description="在学生详情的三步入学测评中生成完整报告，支持 HTML 预览及打印。"
              />
            </div>

            <div v-else class="report-list">
              <article
                v-for="item in reportList"
                :key="item.key"
                :class="item.audience === 'parent' ? 'parent-surface report-item' : 'internal-surface report-item'"
              >
                <div class="report-item__head">
                  <h3>{{ item.report.title }}</h3>
                  <AppBadge :tone="item.audience === 'parent' ? 'parent' : 'internal'">
                    {{ item.audience === 'parent' ? '家长确认对照' : '内部诊断' }}
                  </AppBadge>
                </div>
                <p class="report-item__summary prose-measure">{{ item.report.summary }}</p>
                <ul class="report-item__points">
                  <li v-for="(pt, idx) in item.report.key_points" :key="idx">{{ pt }}</li>
                </ul>
                <p v-if="item.report.disclaimer" class="report-item__disclaimer text-caption">
                  提示：{{ item.report.disclaimer }}
                </p>
              </article>
            </div>
          </section>

          <!-- 动态学习习惯卡片（验证不修改基线快照） -->
          <section class="surface-card habits-card no-print">
            <div class="habits-card__head">
              <h2 class="section-title">当前学习习惯观察（动态可更新）</h2>
            </div>
            <p class="text-caption">
              随着学生状态变化可随时更新此处的沟通参考；若已冻结入学基线，更新仅写入当前档案。
            </p>
            <label class="field">
              <span class="field__label">最新习惯观察</span>
              <textarea v-model="livingHabitsNote" class="form-textarea short-ta" placeholder="记录近期课堂与作业习惯变化…" />
            </label>
            <label class="field">
              <span class="field__label">当前沟通偏好</span>
              <input v-model="livingCommunication" type="text" class="form-input" placeholder="如：喜欢用图表梳理思路" />
            </label>
            <div class="habits-card__actions">
              <AppButton variant="secondary" size="sm" :loading="updatingHabits" @click="handleUpdateHabits">
                更新动态习惯观察
              </AppButton>
            </div>
          </section>
        </div>
      </div>
    </template>

    <!-- 手机端吸底操作栏 -->
    <div v-if="detail && data && !baseline && canSaveDraft" class="mobile-sticky-bar no-print">
      <AppButton variant="secondary" :loading="savingDraft" :disabled="!canSaveDraft" @click="handleSaveDraft">
        暂存草稿
      </AppButton>
    </div>
  </PageShell>
</template>

<style src="@/styles/modules/student-assessments.css" scoped></style>
