<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, Bell, CalendarDays, Plus, RefreshCw, Save } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import ExamFormModal from '@/components/student/ExamFormModal.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  ExamItem,
  ExamOverview,
  ReminderRule,
  SubmissionStatus,
} from '@/types/api'
import {
  EXAM_TYPE_LABEL,
  ROLE_LABEL,
  SUBMISSION_STATUS_LABEL,
} from '@/utils/labels'
import { canManageExams, canManageReminderRules } from '@/utils/permissions'
import { useAppDataStore } from '@/stores/appData'

const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const activeTab = ref<'calendar' | 'matrix' | 'rules'>('calendar')
const canManage = computed(() => canManageExams(session.role))
const canEditRules = computed(() => canManageReminderRules(session.role))

const loading = ref(true)
const error = ref<string | null>(null)
const overview = ref<ExamOverview | null>(null)
const studentNames = ref<Record<string, string>>({})
const updatingSubmission = ref<Record<string, boolean>>({})

const rulesDraft = ref<ReminderRule[]>([])
const savingRules = ref(false)

const examModalOpen = ref(false)
const editingExam = ref<ExamItem | null>(null)

const examTitleMap = computed(() => {
  const m: Record<string, string> = {}
  for (const e of overview.value?.exams ?? []) m[e.id] = e.title
  return m
})

function statusTone(status: SubmissionStatus): 'danger' | 'warning' | 'primary' | 'success' {
  if (status === 'missing') return 'danger'
  if (status === 'uploaded') return 'warning'
  if (status === 'analyzed') return 'primary'
  return 'success'
}

async function loadAll() {
  loading.value = true
  error.value = null
  try {
    if (!session.me) await session.loadMe()
    const [ov, studs] = await Promise.all([
      api.getExamsOverview(),
      appData.fetchStudents({ q: '', grade: '' }, false).catch(() => []),
    ])
    overview.value = ov
    rulesDraft.value = ov.reminder_rules.map((r) => ({ ...r }))
    const names: Record<string, string> = {}
    for (const s of studs) names[s.id] = s.name
    studentNames.value = names
  } catch (err) {
    overview.value = null
    error.value = err instanceof Error ? err.message : '加载考试数据失败'
  } finally {
    loading.value = false
  }
}

function openCreateExamModal() {
  editingExam.value = null
  examModalOpen.value = true
}

function openEditExamModal(exam: ExamItem) {
  editingExam.value = exam
  examModalOpen.value = true
}

function handleExamSaved() {
  appData.invalidateLists()
  loadAll()
}

function studentLabel(id: string): string {
  return studentNames.value[id] ? `${studentNames.value[id]}（${id}）` : id
}

async function handleSaveRules() {
  if (!canEditRules.value) {
    toast.warning(`当前身份为「${ROLE_LABEL[session.role]}」，无权修改提醒规则`)
    return
  }
  savingRules.value = true
  try {
    await api.updateReminderRules(
      rulesDraft.value.map((r) => ({
        code: r.code,
        offset_days: Number.isFinite(Number(r.offset_days)) ? Number(r.offset_days) : 0,
        enabled: r.enabled,
      })),
    )
    toast.success('已保存考试节点提醒规则')
    await loadAll()
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存提醒规则失败')
  } finally {
    savingRules.value = false
  }
}

async function handleUpdateSubmission(
  examId: string,
  studentId: string,
  subject: string,
  nextStatus: SubmissionStatus,
  selectEl?: HTMLSelectElement,
  prevStatus?: SubmissionStatus,
) {
  const key = `${examId}-${studentId}-${subject}`
  updatingSubmission.value[key] = true
  try {
    await api.updateExamSubmission(examId, studentId, subject, { status: nextStatus })
    appData.invalidateStudent(studentId)
    toast.success(`已更新 ${studentLabel(studentId)} ${subject} 试卷状态为「${SUBMISSION_STATUS_LABEL[nextStatus]}」`)
    await loadAll()
  } catch (err) {
    if (selectEl && prevStatus) selectEl.value = prevStatus
    toast.danger(err instanceof Error ? err.message : '更新试卷状态失败')
  } finally {
    updatingSubmission.value[key] = false
  }
}

function defaultStudentForExam(exam: ExamItem): string | null {
  const row = overview.value?.matrix.find((m) => m.exam_id === exam.id)
  if (row) return row.student_id
  return Object.keys(studentNames.value)[0] || null
}

function goExamReview(exam: ExamItem | string, studentId: string, subject?: string) {
  const examId = typeof exam === 'string' ? exam : exam.id
  const qs = subject ? `?subject=${encodeURIComponent(subject)}` : ''
  router.push(`/students/${encodeURIComponent(studentId)}/exams/${encodeURIComponent(examId)}${qs}`)
}

watch(() => session.roleVersion, loadAll)
onMounted(loadAll)
</script>

<template>
  <div class="exams-page">
    <section class="page-header">
      <div>
        <h1 class="page-title">考试日历与试卷分析</h1>
        <p class="text-aux">学年默认 4 次核心考试 · 节点自动提醒与交卷分析矩阵</p>
      </div>
      <div class="header-actions">
        <AppButton variant="secondary" size="sm" @click="loadAll">
          <RefreshCw :size="14" aria-hidden="true" />
          刷新
        </AppButton>
        <AppButton v-if="canManage" variant="primary" size="sm" @click="openCreateExamModal">
          <Plus :size="14" aria-hidden="true" />
          新增考试
        </AppButton>
      </div>
    </section>

    <div v-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载考试日历…" />
    </div>
    <div v-else-if="error" class="surface-card">
      <StatePanel mode="error" title="加载失败" :description="error" @retry="loadAll" />
    </div>

    <template v-else-if="overview">
      <!-- 激活提醒横幅 -->
      <section v-if="overview.active_reminders.length > 0" class="reminder-banner surface-card">
        <div class="reminder-banner__head">
          <AlertTriangle :size="17" class="warn-icon" aria-hidden="true" />
          <strong>当前激活 {{ overview.active_reminders.length }} 条考试节点提醒（基准日 {{ overview.today }}）</strong>
        </div>
        <div class="reminder-list">
          <article
            v-for="r in overview.active_reminders"
            :key="`${r.exam_id}-${r.rule_code}`"
            class="reminder-item"
          >
            <div class="reminder-item__top">
              <AppBadge tone="danger">{{ r.label }}</AppBadge>
              <strong>{{ r.exam_title }}</strong>
              <span class="text-caption tabular-nums">考试 {{ r.exam_date }} · 节点 {{ r.due_on }}</span>
            </div>
            <div v-if="r.missing_students.length > 0" class="missing-chips">
              <span class="text-caption">未收齐试卷：</span>
              <button
                v-for="ms in r.missing_students"
                :key="ms.student_id"
                type="button"
                class="missing-link"
                @click="router.push(`/students/${encodeURIComponent(ms.student_id)}`)"
              >
                {{ studentLabel(ms.student_id) }}（{{ ms.subjects.join('、') }}）
              </button>
            </div>
          </article>
        </div>
      </section>

      <!-- 分区 Tab -->
      <div class="capsule-tabs" role="tablist" aria-label="考试视图切换">
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'calendar'"
          class="capsule-tab"
          :class="{ 'is-active': activeTab === 'calendar' }"
          @click="activeTab = 'calendar'"
        >
          <CalendarDays :size="15" aria-hidden="true" />
          考试日历（{{ overview.exams.length }}）
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'matrix'"
          class="capsule-tab"
          :class="{ 'is-active': activeTab === 'matrix' }"
          @click="activeTab = 'matrix'"
        >
          交卷与分析矩阵（{{ overview.matrix.length }}）
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'rules'"
          class="capsule-tab"
          :class="{ 'is-active': activeTab === 'rules' }"
          @click="activeTab = 'rules'"
        >
          <Bell :size="15" aria-hidden="true" />
          提醒规则（{{ overview.reminder_rules.length }}）
        </button>
      </div>

      <!-- 考试日历 -->
      <section v-if="activeTab === 'calendar'" class="exam-grid">
        <article v-for="exam in overview.exams" :key="exam.id" class="surface-card exam-card">
          <div class="exam-card__top">
            <AppBadge tone="primary">{{ EXAM_TYPE_LABEL[exam.exam_type] || exam.exam_type }}</AppBadge>
            <AppBadge :tone="exam.status === 'completed' ? 'success' : 'neutral'">
              {{ exam.status === 'completed' ? '已考完' : exam.status === 'ongoing' ? '进行中' : '未开考' }}
            </AppBadge>
          </div>
          <h2 class="section-title">{{ exam.title }}</h2>
          <p class="text-aux tabular-nums">考试日期：{{ exam.exam_date }} · {{ exam.academic_year }}</p>
          <p class="text-caption">
            {{ exam.grade }} · {{ exam.region || '默认地区' }} · {{ exam.school || '全校通用' }}
          </p>
          <div class="exam-subjects">
            <AppBadge v-for="s in exam.subjects" :key="s" tone="neutral">{{ s }}</AppBadge>
          </div>
          <div class="exam-card__foot">
            <span class="text-caption tabular-nums">{{ exam.id }}</span>
            <div class="header-actions">
              <AppButton v-if="canManage" variant="ghost" size="sm" @click="openEditExamModal(exam)">
                调整
              </AppButton>
              <AppButton
                v-if="defaultStudentForExam(exam)"
                variant="secondary"
                size="sm"
                @click="goExamReview(exam, defaultStudentForExam(exam)!, exam.subjects[0])"
              >
                进入考后复盘
              </AppButton>
            </div>
          </div>
        </article>
      </section>

      <!-- 交卷与分析矩阵 -->
      <section v-else-if="activeTab === 'matrix'" class="surface-card panel-card">
        <div class="panel-head">
          <h2 class="section-title">试卷收齐、分析与沟通矩阵</h2>
          <span class="text-caption">状态流转：未交卷 → 已上传待分析 → 已分析待沟通 → 已沟通</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>考试</th>
                <th>学生</th>
                <th>学科</th>
                <th>当前状态</th>
                <th>快速更新</th>
                <th class="col-action">复盘</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in overview.matrix"
                :key="`${row.exam_id}-${row.student_id}-${row.subject}`"
              >
                <td>{{ examTitleMap[row.exam_id] || row.exam_id }}</td>
                <td>
                  <RouterLink :to="`/students/${encodeURIComponent(row.student_id)}`" class="tabular-nums">
                    {{ studentLabel(row.student_id) }}
                  </RouterLink>
                </td>
                <td>{{ row.subject }}</td>
                <td>
                  <AppBadge :tone="statusTone(row.status)">
                    {{ SUBMISSION_STATUS_LABEL[row.status] }}
                  </AppBadge>
                </td>
                <td>
                  <select
                    class="form-select status-select"
                    :aria-label="`更新 ${studentLabel(row.student_id)} ${row.subject} 状态`"
                    :value="row.status"
                    :disabled="!canManage || updatingSubmission[`${row.exam_id}-${row.student_id}-${row.subject}`]"
                    @change="handleUpdateSubmission(row.exam_id, row.student_id, row.subject, ($event.target as HTMLSelectElement).value as SubmissionStatus, $event.target as HTMLSelectElement, row.status)"
                  >
                    <option value="missing">未交卷</option>
                    <option value="uploaded">已上传待分析</option>
                    <option value="analyzed">已分析待沟通</option>
                    <option value="communicated">已沟通</option>
                  </select>
                </td>
                <td class="col-action">
                  <AppButton variant="secondary" size="sm" @click="goExamReview(row.exam_id, row.student_id, row.subject)">
                    试卷分析
                  </AppButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 可配置提醒规则 -->
      <section v-else-if="activeTab === 'rules'" class="surface-card panel-card">
        <div class="panel-head">
          <div>
            <h2 class="section-title">考试节点提醒规则</h2>
            <p class="text-caption">负数表示考前天数，0 为考试当天，正数表示考后天数。</p>
          </div>
          <AppButton variant="primary" size="sm" :loading="savingRules" :disabled="!canEditRules" @click="handleSaveRules">
            <Save :size="14" aria-hidden="true" />
            保存规则
          </AppButton>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>规则名称</th>
                <th>编码</th>
                <th>偏移天数（相对考试日）</th>
                <th>启用状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rule in rulesDraft" :key="rule.code">
                <td>{{ rule.label }}</td>
                <td class="text-caption tabular-nums">{{ rule.code }}</td>
                <td>
                  <input
                    v-model.number="rule.offset_days"
                    type="number"
                    class="form-input offset-input"
                    :aria-label="`${rule.label} 偏移天数`"
                    :disabled="!canEditRules"
                  />
                </td>
                <td>
                  <label class="inline-check">
                    <input v-model="rule.enabled" type="checkbox" :disabled="!canEditRules" />
                    <span>{{ rule.enabled ? '已启用' : '已停用' }}</span>
                  </label>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

    </template>

    <!-- 新增 / 调整考试弹窗 -->
    <ExamFormModal
      :open="examModalOpen"
      :today="overview?.today || session.today"
      :exam="editingExam"
      @close="examModalOpen = false"
      @saved="handleExamSaved"
    />

  </div>
</template>

<style src="@/styles/modules/exams.css" scoped></style>
