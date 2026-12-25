<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft,
  CheckCircle2,
  History,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageShell from '@/components/ui/PageShell.vue'
import { useRecordDeletion } from '@/components/student/useRecordDeletion'
import AppModal from '@/components/ui/AppModal.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { ExtractedPlan, LearningPlan, PlanStage, PlanView, StageProgress, StudentDetail } from '@/types/api'
import { formatDateTime } from '@/utils/feedback'
import { DEFAULT_SUBJECTS, PLAN_STATUS_LABEL, ROLE_LABEL, STAGE_PROGRESS_LABEL } from '@/utils/labels'
import { canWritePlan } from '@/utils/permissions'
import { makeIdempotencyKey } from '@/utils/sourceLinks'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const studentId = computed(() => String(route.params.id || ''))
const canEdit = computed(() => canWritePlan(session.role))

const loading = ref(true)
const error = ref<string | null>(null)
const detail = ref<StudentDetail | null>(null)
const planView = ref<PlanView | null>(null)

const generating = ref(false)
const saving = ref(false)
const confirming = ref(false)
const confirmOpen = ref(false)
const confirmReason = ref('')
const planConfirmKey = ref('')
const lastConfirmDigest = ref('')
const previewVersion = ref<LearningPlan | null>(null)
const { deleting, remove } = useRecordDeletion(() => studentId.value)

const editSubject = ref('数学')
const editTitle = ref('')
const editReason = ref('')
type EditableStage = Omit<PlanStage, 'planned_lessons'> & { planned_lessons: number | null }
const editStages = ref<EditableStage[]>([])
const extractOpen = ref(false)
const extracting = ref(false)
const original = ref('')
const extractSubject = ref('')
const extracted = ref<ExtractedPlan>()
const extractionError = ref('')
function friendlyPlanError(_err: unknown, fallback: string): string {
  return fallback
}
let extractionSeq = 0
const showEditor = ref(false)
let loadSeq = 0

const subjectOptions = computed(() => {
  const set = new Set<string>(DEFAULT_SUBJECTS)
  for (const s of detail.value?.subjects ?? []) set.add(s)
  return Array.from(set)
})

const progressMap = computed<Record<string, StageProgress>>(() => {
  const map: Record<string, StageProgress> = {}
  for (const s of planView.value?.progress?.stages ?? []) {
    map[s.stage_id] = s
  }
  return map
})

function progressTone(status: string): 'success' | 'warning' | 'danger' | 'neutral' {
  if (status === 'passed') return 'success'
  if (status === 'consolidating') return 'warning'
  if (status === 'behind') return 'danger'
  return 'neutral'
}

function loadEditorFrom(source: PlanView) {
  const plan = source.draft || source.current
  if (!plan) {
    editSubject.value = detail.value?.subjects?.[0] || '数学'
    editTitle.value = `${detail.value?.name || '学生'} ${editSubject.value}阶段教学计划`
    editReason.value = ''
    editStages.value = []
    return
  }
  editSubject.value = plan.subject || '数学'
  editTitle.value = plan.title
  editReason.value = plan.adjustment_reason || ''
  editStages.value = plan.stages.map((s) => ({ ...s }))
}

async function loadAll(force = false) {
  if (!studentId.value) return
  const seq = ++loadSeq
  extractionSeq++
  extracting.value = extractOpen.value = false
  extracted.value = undefined
  original.value = extractionError.value = ''
  loading.value = true
  error.value = null
  detail.value = null
  planView.value = null
  previewVersion.value = null
  try {
    if (!session.me) await session.loadMe()
    const [d, p] = await Promise.all([
      appData.fetchStudentDetail(studentId.value, force),
      api.getStudentPlan(studentId.value),
    ])
    if (seq !== loadSeq) return
    detail.value = d
    planView.value = p
    loadEditorFrom(p)
    showEditor.value = Boolean(p.draft)
    if (route.query.extract === '1' && canEdit.value) {
      openExtraction()
      const query = { ...route.query }
      delete query.extract
      await router.replace({ query })
    }
  } catch (err) {
    if (seq !== loadSeq) return
    detail.value = null
    planView.value = null
    error.value = friendlyPlanError(err, '教学计划加载失败，请稍后重试')
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function openExtraction() {
  extractSubject.value = editSubject.value
  extractOpen.value = true
}

watch([original, extractSubject], () => {
  extracted.value = undefined
  extractionError.value = ''
})

async function extract() {
  if (extracting.value || !original.value.trim() || !canEdit.value) return
  const seq = ++extractionSeq
  extracting.value = true
  extractionError.value = ''
  try {
    const result = await api.extractPlan(studentId.value, extractSubject.value, original.value.trim())
    if (seq === extractionSeq) extracted.value = result
  } catch (err) {
    if (seq === extractionSeq) extractionError.value = err instanceof Error ? err.message : '未能提取计划，请重试'
  } finally {
    if (seq === extractionSeq) extracting.value = false
  }
}

function applyExtraction() {
  const plan = extracted.value
  if (!plan || extracting.value || !canEdit.value) return
  const prior = editSubject.value === extractSubject.value ? [...editStages.value] : []
  editStages.value = plan.stages.map(stage => {
    const match = prior.findIndex(s => s.name.trim() === stage.name.trim() && stage.name.trim())
    return { ...stage, id: match >= 0 ? prior.splice(match, 1)[0]!.id : makeIdempotencyKey('stage') }
  })
  editSubject.value = extractSubject.value
  editTitle.value = plan.title || `${detail.value?.name || ''} ${editSubject.value}教学计划`
  editReason.value = plan.adjustment_reason
  extractOpen.value = false
  showEditor.value = true
  toast.info('已填入编辑器，核对并补全后再保存或发布')
}

async function handleGenerateDraft() {
  if (!canEdit.value) {
    toast.warning(`当前身份为「${ROLE_LABEL[session.role]}」，对教学计划为只读`)
    return
  }
  if ((planView.value?.draft || showEditor.value) && !window.confirm('按测评重新生成会替换当前草稿和未保存的编辑，继续吗？')) return
  generating.value = true
  try {
    await api.generatePlanDraft(studentId.value, editSubject.value)
    await loadAll(false)
    showEditor.value = true
    toast.success('已生成教学计划初稿，请复核后发布')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '生成初稿失败')
  } finally {
    generating.value = false
  }
}

function addStage() {
  const nextNum = editStages.value.length + 1
  editStages.value.push({
    id: `STG-${Date.now().toString(36)}-${nextNum}`,
    name: `阶段 ${nextNum}`,
    goal: '完成阶段目标讲练与独立检测',
    planned_lessons: 2,
    acceptance_method: '随堂独立小测',
    note: '',
  })
}

function normalizedStages(): PlanStage[] {
  return editStages.value.map(s => ({
    ...s, name: s.name.trim(), goal: s.goal.trim(), acceptance_method: s.acceptance_method.trim(),
    planned_lessons: Number(s.planned_lessons),
  }))
}

function validateStages() {
  if (!editStages.value.length) {
    toast.warning('请至少添加一个教学阶段')
    return false
  }
  const missing = normalizedStages().findIndex(s => !s.name || !s.goal || !s.acceptance_method ||
    !Number.isInteger(s.planned_lessons) || s.planned_lessons < 1)
  if (missing >= 0) {
    toast.warning(`请补全阶段 ${missing + 1} 的名称、目标、验收方式和正整数课次`)
    return false
  }
  return true
}

async function handleSaveDraft() {
  if (!canEdit.value || !validateStages()) return
  saving.value = true
  try {
    await api.savePlanDraft(studentId.value, {
      subject: editSubject.value,
      title: editTitle.value.trim() || `${editSubject.value}个性化教学计划`,
      stages: normalizedStages(),
      adjustment_reason: editReason.value.trim(),
    })
    toast.success('已保存计划草稿')
    await loadAll(false)
    showEditor.value = true
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存草稿失败')
  } finally {
    saving.value = false
  }
}

function openConfirm() {
  if (!validateStages()) return
  confirmReason.value = editReason.value.trim() || '教师确认新版本教学计划'
  const digest = JSON.stringify({
    subject: editSubject.value,
    title: editTitle.value,
    stages: normalizedStages(),
    reason: confirmReason.value,
  })
  if (digest !== lastConfirmDigest.value || !planConfirmKey.value) {
    lastConfirmDigest.value = digest
    planConfirmKey.value = makeIdempotencyKey(`plan-${studentId.value}`)
  }
  confirmOpen.value = true
}

async function deletePlanVersion(version: LearningPlan) {
  if (await remove(version.id, '教学计划 v' + version.version, id => api.deleteStudentRecord(id, 'plan/versions', version.id))) {
    if (previewVersion.value?.id === version.id) previewVersion.value = null
    await loadAll(false)
  }
}

async function handleConfirmPlan() {
  confirming.value = true
  try {
    if (showEditor.value && editStages.value.length > 0) {
      await api.savePlanDraft(studentId.value, {
        subject: editSubject.value,
        title: editTitle.value.trim() || `${editSubject.value}个性化教学计划`,
        stages: normalizedStages(),
        adjustment_reason: confirmReason.value.trim(),
      })
    }
    const confirmed = await api.confirmPlan(studentId.value, planConfirmKey.value, confirmReason.value.trim())
    confirmOpen.value = false
    showEditor.value = false
    planConfirmKey.value = ''
    appData.invalidateStudent(studentId.value)
    toast.success(`已发布生效版本 v${confirmed.version}，原版本已保留在历史记录中`)
    await loadAll(false)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '确认发布失败')
  } finally {
    confirming.value = false
  }
}

watch(studentId, () => loadAll(true))
watch(() => session.roleVersion, () => loadAll(true))
onMounted(() => loadAll(true))
</script>

<template>
  <PageShell class="plan-page">
    <div class="back-row">
      <button type="button" class="back-link" @click="router.push(`/students/${encodeURIComponent(studentId)}#learning`)">
        <ArrowLeft :size="15" aria-hidden="true" />
        返回学生档案（学习过程）
      </button>
      <div class="back-row__right">
        <AppButton variant="secondary" size="sm" @click="router.push(`/students/${encodeURIComponent(studentId)}/consultation`)">
          顾问谈单视图
        </AppButton>
        <AppButton variant="ghost" size="sm" @click="loadAll(true)">
          <RefreshCw :size="14" aria-hidden="true" />
          刷新
        </AppButton>
      </div>
    </div>

    <div v-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载教学计划…" />
    </div>
    <div v-else-if="error" class="surface-card">
      <StatePanel mode="error" title="无法加载教学计划" :description="error" @retry="loadAll(true)" />
    </div>

    <template v-else-if="detail && planView">
      <section class="surface-card identity-bar">
        <div>
          <div class="title-row">
            <h1 class="page-title">{{ detail.name }} · 个性化教学计划</h1>
            <AppBadge tone="neutral">{{ detail.id }}</AppBadge>
            <AppBadge v-if="planView.current" tone="success">
              当前 v{{ planView.current.version }}
            </AppBadge>
            <AppBadge v-if="planView.draft" tone="warning">含待确认草稿</AppBadge>
          </div>
          <p class="text-aux">
            按阶段安排学习目标与课次，结合课堂反馈自动核算实际进度偏差。
          </p>
        </div>

        <div v-if="canEdit" class="header-actions">
          <AppButton variant="primary" :disabled="generating || saving" @click="openExtraction">
            <Sparkles :size="15" />提取阶段规划
          </AppButton>
          <AppButton variant="secondary" :loading="generating" @click="handleGenerateDraft">
            <Sparkles :size="15" aria-hidden="true" />
            按测评生成初稿
          </AppButton>
          <AppButton v-if="!showEditor" variant="secondary" @click="showEditor = true">
            手动编辑计划
          </AppButton>
        </div>
      </section>

      <!-- 进度总览 KPI -->
      <section v-if="planView.progress" class="kpi-row">
        <div class="surface-card kpi-card">
          <span class="text-caption">计划总课次</span>
          <strong class="kpi-val tabular-nums">{{ planView.progress.total_planned }} 节</strong>
        </div>
        <div class="surface-card kpi-card">
          <span class="text-caption">实际已授课次</span>
          <strong class="kpi-val tabular-nums">{{ planView.progress.total_actual }} 节</strong>
        </div>
        <div class="surface-card kpi-card">
          <span class="text-caption">整体进度偏差</span>
          <strong
            class="kpi-val tabular-nums"
            :class="planView.progress.overall_deviation < 0 ? 'val-muted' : 'val-primary'"
          >
            {{ planView.progress.overall_deviation > 0 ? `+${planView.progress.overall_deviation}` : planView.progress.overall_deviation }} 节
          </strong>
        </div>
      </section>

      <div class="plan-grid">
        <!-- 左栏：当前生效计划 & 进度对照 或 编辑器 -->
        <div class="plan-main">
          <section v-if="showEditor && canEdit" class="surface-card panel-card">
            <div class="panel-head">
              <div class="title-row">
                <h2 class="section-title">编辑教学计划草稿</h2>
              </div>
              <div class="header-actions">
                <AppButton variant="ghost" size="sm" @click="showEditor = false">收起编辑</AppButton>
                <AppButton variant="secondary" size="sm" :loading="saving" @click="handleSaveDraft">
                  <Save :size="14" aria-hidden="true" />
                  暂存草稿
                </AppButton>
                <AppButton variant="primary" size="sm" @click="openConfirm">
                  <CheckCircle2 :size="14" aria-hidden="true" />
                  确认发布新版本
                </AppButton>
              </div>
            </div>

            <div class="form-row-2">
              <label class="field">
                <span class="field__label">计划学科</span>
                <select v-model="editSubject" class="form-select">
                  <option v-for="subj in subjectOptions" :key="subj" :value="subj">{{ subj }}</option>
                </select>
              </label>
              <label class="field">
                <span class="field__label">计划标题</span>
                <input v-model="editTitle" type="text" class="form-input" />
              </label>
            </div>
            <label class="field">
              <span class="field__label">调整原因</span>
              <input v-model="editReason" type="text" class="form-input" placeholder="如：依据入学测评强化应用题专项" />
            </label>

            <div class="stage-editor-list">
              <article v-for="(stage, idx) in editStages" :key="stage.id" class="stage-editor">
                <div class="stage-editor__head">
                  <strong>阶段 {{ idx + 1 }}</strong>
                  <button
                    v-if="editStages.length > 1"
                    type="button"
                    class="icon-btn"
                    :aria-label="`删除阶段 ${idx + 1}`"
                    @click="editStages.splice(idx, 1)"
                  >
                    <Trash2 :size="14" aria-hidden="true" />
                  </button>
                </div>
                <div class="form-row-2">
                  <label class="field">
                    <span class="field__label">阶段名称</span>
                    <input v-model="stage.name" maxlength="500" placeholder="待补充" type="text" class="form-input" />
                  </label>
                  <label class="field">
                    <span class="field__label">计划课次</span>
                    <input v-model.number="stage.planned_lessons" placeholder="待补充" type="number" min="1" class="form-input" />
                  </label>
                </div>
                <label class="field">
                  <span class="field__label">阶段目标</span>
                  <input v-model="stage.goal" maxlength="500" placeholder="待补充" type="text" class="form-input" />
                </label>
                <label class="field">
                  <span class="field__label">验收方式</span>
                  <input v-model="stage.acceptance_method" maxlength="500" placeholder="待补充" type="text" class="form-input" />
                </label>
                <label class="field">
                  <span class="field__label">教学备注（选填）</span>
                  <textarea v-model="stage.note" class="form-textarea short-ta" maxlength="2000" />
                </label>
              </article>
            </div>

            <AppButton v-if="editStages.length < 30" variant="secondary" size="sm" @click="addStage">
              <Plus :size="14" aria-hidden="true" />
              新增阶段
            </AppButton>
          </section>

          <section v-if="planView.current" class="surface-card panel-card">
            <div class="panel-head">
              <div>
                <h2 class="section-title">{{ planView.current.title }}</h2>
                <p class="text-caption tabular-nums">
                  生效版本 v{{ planView.current.version }} · 确认于 {{ formatDateTime(planView.current.confirmed_at || planView.current.created_at) }}
                  <span v-if="planView.current.adjustment_reason"> · 调整说明：{{ planView.current.adjustment_reason }}</span>
                </p>
              </div>
              <AppBadge tone="success">当前生效</AppBadge>
            </div>

            <div class="table-scroll">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>阶段与目标</th>
                    <th>计划 / 实际课次</th>
                    <th>进度状态</th>
                    <th>证据摘要</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="stage in planView.current.stages" :key="stage.id">
                    <td>
                      <div class="stage-name">{{ stage.name }}</div>
                      <div class="text-caption">{{ stage.goal }} · 验收：{{ stage.acceptance_method }}</div>
                    </td>
                    <td class="tabular-nums">
                      {{ stage.planned_lessons }} / {{ progressMap[stage.id]?.actual_lessons ?? 0 }} 节
                    </td>
                    <td>
                      <AppBadge :tone="progressTone(progressMap[stage.id]?.status || 'not_started')">
                        {{ STAGE_PROGRESS_LABEL[progressMap[stage.id]?.status || 'not_started'] }}
                      </AppBadge>
                    </td>
                    <td class="text-caption">{{ progressMap[stage.id]?.evidence_summary || '暂无授课记录' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-else-if="!showEditor" class="surface-card">
            <StatePanel
              mode="empty"
              title="暂无生效教学计划"
              :description="canEdit ? '可粘贴教师原文提取阶段计划，也可以从测评生成或手动编辑。' : '当前角色为只读，等待班主任或教务负责人确认发布教学计划。'"
            />
          </section>
        </div>

        <!-- 右栏：版本历史 -->
        <aside class="surface-card panel-card">
          <div class="panel-head">
            <div class="title-row">
              <History :size="16" aria-hidden="true" />
              <h2 class="section-title">版本历史</h2>
            </div>
            <AppBadge tone="neutral">{{ planView.versions.length }}</AppBadge>
          </div>
          <div v-if="planView.versions.length === 0" class="text-aux">暂无历史版本</div>
          <div v-else class="version-list">
            <article v-for="ver in planView.versions" :key="ver.id" class="version-item">
              <div class="version-item__top">
                <strong>v{{ ver.version }} · {{ ver.title }}</strong>
                <AppBadge :tone="ver.status === 'confirmed' ? 'success' : ver.status === 'draft' ? 'warning' : 'neutral'">
                  {{ PLAN_STATUS_LABEL[ver.status] }}
                </AppBadge>
              </div>
              <div class="text-caption tabular-nums">
                {{ formatDateTime(ver.confirmed_at || ver.created_at) }} · {{ ver.created_by }}
              </div>
              <p v-if="ver.adjustment_reason" class="text-caption">原因：{{ ver.adjustment_reason }}</p>
              <div class="version-item__actions">
                <AppButton variant="ghost" size="sm" @click="previewVersion = ver">
                  查看该版本阶段
                </AppButton>
                <AppButton variant="danger" size="sm" :disabled="saving || confirming" :loading="deleting === ver.id" @click="deletePlanVersion(ver)">
                  删除
                </AppButton>
              </div>
            </article>
          </div>
        </aside>
      </div>
    </template>

    <AppModal :open="extractOpen" title="从教师原文提取教学计划" width="680px" @close="extractOpen = false">
      <div class="stage-editor-list">
        <label class="field">
          <span class="field__label">计划学科</span>
          <select v-model="extractSubject" class="form-select" :disabled="extracting">
            <option v-for="s in subjectOptions" :key="s">{{ s }}</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">教师原文</span>
          <textarea v-model="original" class="form-textarea" maxlength="16000" :disabled="extracting" rows="7"
            placeholder="按自己的习惯写或粘贴计划。例如，先用 3 节课练习一次函数的图像，能独立画图并通过随堂小测后，再用 2 节课做应用题……" />
        </label>
        <p v-if="extractionError" role="alert">{{ extractionError }}</p>
        <template v-if="extracted">
          <strong>{{ extracted.title || '阶段预览' }}</strong>
          <p v-if="extracted.adjustment_reason" class="text-aux">{{ extracted.adjustment_reason }}</p>
          <article v-for="(stage, i) in extracted.stages" :key="i" class="version-item">
            <strong>{{ i + 1 }}. {{ stage.name || '名称待补充' }} · {{ stage.planned_lessons ? stage.planned_lessons + ' 节' : '课次待补充' }}</strong>
            <p class="text-aux">目标 · {{ stage.goal || '待补充' }}</p>
            <p class="text-aux">验收 · {{ stage.acceptance_method || '待补充' }}</p>
            <p v-if="stage.note" class="text-caption">{{ stage.note }}</p>
          </article>
          <p class="text-aux">填入后将替换编辑器现有内容。已保存的计划在你保存草稿或发布前保持不变。</p>
        </template>
        <p v-else class="text-caption">AI 只整理原文中的阶段、目标、课次和验收方式，缺项由老师补充。</p>
      </div>
      <template #footer>
        <AppButton variant="ghost" @click="extractOpen = false">取消</AppButton>
        <AppButton :variant="extracted ? 'secondary' : 'primary'" :loading="extracting" :disabled="!original.trim()" @click="extract">
          {{ extracted ? '重新提取' : 'AI 提取计划' }}
        </AppButton>
        <AppButton v-if="extracted" variant="primary" :disabled="extracting" @click="applyExtraction">填入编辑器</AppButton>
      </template>
    </AppModal>

    <AppModal :open="Boolean(previewVersion)" :title="previewVersion ? `v${previewVersion.version} · ${previewVersion.title}` : '历史版本详情'" width="560px" @close="previewVersion = null">
      <div v-if="previewVersion" class="stage-editor-list">
        <p class="text-caption">
          学科：{{ previewVersion.subject }} · 状态：{{ PLAN_STATUS_LABEL[previewVersion.status] }}
          <span v-if="previewVersion.adjustment_reason"> · 调整原因：{{ previewVersion.adjustment_reason }}</span>
        </p>
        <div v-for="(s, idx) in previewVersion.stages" :key="s.id" class="version-item">
          <strong>阶段 {{ idx + 1 }}：{{ s.name }}（{{ s.planned_lessons }} 节）</strong>
          <p class="text-caption">目标：{{ s.goal }} · 验收：{{ s.acceptance_method }}</p>
          <p v-if="s.note" class="text-caption">{{ s.note }}</p>
        </div>
      </div>
      <template #footer>
        <AppButton variant="secondary" @click="previewVersion = null">关闭</AppButton>
      </template>
    </AppModal>

    <div v-if="detail && planView && canEdit && showEditor" class="mobile-sticky-bar no-print">
      <AppButton variant="secondary" :loading="saving" @click="handleSaveDraft">暂存草稿</AppButton>
      <AppButton variant="primary" @click="openConfirm">发布新版本</AppButton>
    </div>

    <AppModal :open="confirmOpen" title="确认发布教学计划新版本" @close="confirmOpen = false">
      <p class="text-aux">发布后原生效版本将自动归档为「历史版本」，不会被覆盖删除。</p>
      <label class="field modal-field">
        <span class="field__label">本次调整原因</span>
        <textarea v-model="confirmReason" class="form-textarea short-ta" placeholder="说明本次阶段划分或课次调整依据…" />
      </label>
      <template #footer>
        <AppButton variant="secondary" @click="confirmOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="confirming" @click="handleConfirmPlan">确认发布</AppButton>
      </template>
    </AppModal>
  </PageShell>
</template>

<style src="@/styles/modules/student-plan.css" scoped></style>
