<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowUpRight, BookOpenCheck, ChevronDown, ClipboardList,
  LayoutGrid, FileText, RefreshCw, UsersRound,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { STUDENT_STAGES } from '@/utils/studentFilters'
import { STUDENT_STATUS_LABEL } from '@/utils/labels'
import { loadRoster, recentPapers, renewalAlerts, todayItems } from '@/utils/workbench'
import type { ExamOverview, RenewalItem, RenewalMaterialsResponse, StudentListItem, StudentQuickFilter, Task } from '@/types/api'

const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const loading = ref(true)
const error = ref('')
const students = ref<StudentListItem[]>([])
const packages = ref<RenewalItem[]>([])
const tasks = ref<Task[]>([])
const exams = ref<ExamOverview | null>(null)
const showAllToday = ref(false)
const showAllRenewals = ref(false)
const previewSize = 3
const boardPageSize = 12
let requestId = 0

const active = computed(() => students.value.filter(s => s.stage === 'enrolled' || s.stage === 'studying'))
const alerts = computed(() => renewalAlerts(students.value, packages.value))
const today = computed(() => todayItems(students.value, tasks.value, session.today))
const papers = computed(() => exams.value ? recentPapers(students.value, exams.value) : [])
const uploadedCount = computed(() => papers.value.filter(row => row.uploaded).length)
type WorkbenchQueueItem = {
  key: string
  student: StudentListItem
  kind: string
  note: string
  action: string
  lesson?: string
  examId?: string
  subject?: string
  status?: '待分析' | '待收试卷'
}
const paperItems = computed<WorkbenchQueueItem[]>(() => papers.value.map(row => ({
  key: `paper-${row.exam.id}-${row.student.id}-${row.subject}`,
  student: row.student,
  kind: '试卷分析',
  note: `${row.exam.title} · ${row.exam.exam_date} · ${row.subject}`,
  action: row.uploaded ? '开始分析' : '确认试卷',
  examId: row.exam.id,
  subject: row.subject,
  status: row.uploaded ? '待分析' : '待收试卷',
})))
const actionItems = computed<WorkbenchQueueItem[]>(() => [...today.value, ...paperItems.value])
const stages = computed(() => [
  { key: 'all' as const, label: '全部', count: students.value.length },
  ...STUDENT_STAGES.map(stage => ({
    ...stage, count: students.value.filter(s => s.stage === stage.key).length,
  })),
])
const boardStudents = computed(() => {
  const stage = appData.workbenchStage
  return students.value.filter(s => stage === 'all' || s.stage === stage)
})
const boardPages = computed(() => Math.max(1, Math.ceil(boardStudents.value.length / boardPageSize)))
const visibleStudents = computed(() => {
  const start = (appData.workbenchPage - 1) * boardPageSize
  return boardStudents.value.slice(start, start + boardPageSize)
})
const summary = computed(() => [
  { target: 'today', label: '今天要处理', count: actionItems.value.length, unit: '项', icon: ClipboardList },
  { target: 'papers', label: '待分析试卷', count: uploadedCount.value, unit: '份', icon: FileText },
  { target: 'renewals', label: '续费预警', count: alerts.value.length, unit: '人', icon: BookOpenCheck },
  { target: 'board', label: '已成交/在读', count: active.value.length, unit: '人', icon: UsersRound },
])

async function jump(target: string) {
  if (target === 'papers') target = 'today'
  if (target === 'board') selectStage('enrolled')
  await nextTick()
  document.getElementById(target)?.scrollIntoView({ block: 'start' })
}

function openProfile(id: string, hash = '', exam?: string, subject?: string) {
  router.push({ name: 'student-detail', params: { id }, hash, query: { from: 'workbench', exam, subject } })
}

function handle(item: WorkbenchQueueItem) {
  if (item.examId) {
    openProfile(item.student.id, '#exams', item.examId, item.subject)
    return
  }
  if (item.lesson) {
    router.push(`/lessons/${encodeURIComponent(item.lesson)}/feedback/${encodeURIComponent(item.student.id)}`)
  } else {
    openProfile(item.student.id, '#followup')
  }
}

function selectStage(stage: StudentQuickFilter) {
  appData.workbenchStage = stage
  appData.workbenchPage = 1
}

function changeBoardPage(delta: number) {
  appData.workbenchPage += delta
  document.getElementById('board')?.scrollIntoView({ block: 'start' })
}

const adviceStudent = ref<StudentListItem | null>(null)
const advice = ref<RenewalMaterialsResponse | null>(null)
const adviceError = ref('')
let adviceId = 0
function closeAdvice() {
  ++adviceId
  adviceStudent.value = null
  advice.value = null
  adviceError.value = ''
}

async function showAdvice(student: StudentListItem) {
  closeAdvice()
  const id = adviceId
  adviceStudent.value = student
  try {
    const result = await api.getRenewalMaterials(student.id)
    if (id === adviceId) advice.value = result
  } catch (err) {
    if (id === adviceId) adviceError.value = err instanceof Error ? err.message : '获取沟通建议失败'
  }
}

async function load() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  try {
    if (!session.me) await session.loadMe()
    const [roster, taskList, renewals, overview] = await Promise.all([
      loadRoster(), api.getTasks(), api.getRenewals(), api.getExamsOverview(),
    ])
    if (id !== requestId) return
    students.value = roster
    appData.workbenchPage = Math.min(appData.workbenchPage, boardPages.value)
    tasks.value = taskList.items
    packages.value = renewals.items
    exams.value = overview
  } catch (err) {
    if (id === requestId) error.value = err instanceof Error ? err.message : '请稍后重试'
  } finally {
    if (id === requestId) loading.value = false
  }
}

watch(() => session.roleVersion, () => {
  closeAdvice()
  showAllToday.value = showAllRenewals.value = false
  selectStage('all')
  students.value = []
  exams.value = null
  load()
})
onMounted(async () => {
  await load()
  await nextTick()
  if (appData.workbenchScrollY) window.scrollTo(0, appData.workbenchScrollY)
})
onBeforeUnmount(() => {
  ++requestId
  ++adviceId
  appData.workbenchScrollY = window.scrollY
})
</script>

<template>
  <PageShell class="workbench">
    <PageHeader
      title="待办工作台"
      :badge="!loading && exams ? `${actionItems.length} 项待办` : undefined"
      :badge-tone="actionItems.length ? 'primary' : 'neutral'"
      subtitle="汇总今日待处理事项、待分析试卷、续费预警与在读学员看板。"
    >
      <template #actions>
        <AppButton variant="secondary" size="md" :loading="loading" @click="load">
          <RefreshCw :size="15" aria-hidden="true" />
          刷新待办
        </AppButton>
      </template>
    </PageHeader>
    <StatePanel v-if="error" mode="error" title="工作台加载失败" :description="error" @retry="load" />
    <StatePanel v-else-if="loading && !exams" mode="loading" title="正在汇总待办…" />
    <template v-else>
      <section class="surface-card" aria-label="待办汇总">
        <div class="metrics">
          <button v-for="metric in summary" :key="metric.target" type="button" :class="metric.target" @click="jump(metric.target)">
            <span class="metric-icon"><component :is="metric.icon" :size="20" aria-hidden="true" /></span>
            <span class="text-aux">{{ metric.label }}<strong class="tabular-nums">{{ metric.count }}<small>{{ metric.unit }}</small></strong></span>
          </button>
        </div>
      </section>

      <section id="board" class="surface-card panel">
        <header class="panel-head">
          <LayoutGrid :size="18" /><h2 class="section-title">学员看板</h2>
          <button type="button" class="all-students" @click="router.push('/students')">学生档案 <ArrowUpRight :size="14" /></button>
        </header>
        <div class="stage-filters" role="group" aria-label="学员阶段">
          <button v-for="stage in stages" :key="stage.key" type="button"
            :aria-pressed="appData.workbenchStage === stage.key" @click="selectStage(stage.key)">
            {{ stage.label }} <span class="tabular-nums">{{ stage.count }}</span>
          </button>
        </div>
        <p v-if="!visibleStudents.length" class="empty" role="status">暂无学员</p>
        <div v-else class="student-grid">
          <button v-for="student in visibleStudents" :key="student.id" type="button" class="student-card" @click="openProfile(student.id)">
            <span class="line">
              <b>{{ student.name }}</b>
              <AppBadge :tone="student.stage === 'enrolled' || student.stage === 'studying' ? 'success' : student.stage === 'lost' ? 'neutral' : 'primary'">
                {{ student.stage ? STUDENT_STATUS_LABEL[student.stage] : '待确认' }}
              </AppBadge>
            </span>
            <span class="text-aux" :title="student.school">{{ student.grade }} · {{ student.school }}</span>
            <span class="line text-caption"><span :title="student.subjects?.join('、')">{{ student.subjects?.join('、') || '未选科' }}</span><span>{{ student.owner }}</span></span>
          </button>
        </div>
        <nav v-if="boardPages > 1" class="board-pages" aria-label="看板分页">
          <AppButton size="sm" :disabled="appData.workbenchPage === 1" @click="changeBoardPage(-1)">上一页</AppButton>
          <span class="text-aux">{{ appData.workbenchPage }} / {{ boardPages }}</span>
          <AppButton size="sm" :disabled="appData.workbenchPage === boardPages" @click="changeBoardPage(1)">下一页</AppButton>
        </nav>
      </section>

      <div class="queues">
        <section id="today" class="surface-card panel">
          <header class="panel-head">
            <ClipboardList :size="18" /><h2 class="section-title">今天要处理</h2>
            <span class="text-caption">{{ actionItems.length }} 项</span>
          </header>
          <p v-if="!actionItems.length" class="empty">今天暂无待处理事项</p>
          <div v-for="item in actionItems.slice(0, showAllToday ? undefined : previewSize)" :key="item.key" class="line entry">
            <div class="entry-info">
              <div class="identity">
                <button class="student-link" type="button" @click="openProfile(item.student.id)">{{ item.student.name }}</button>
                <AppBadge :tone="item.lesson ? 'primary' : 'neutral'">{{ item.kind }}</AppBadge>
                <AppBadge v-if="item.status" tone="warning">{{ item.status }}</AppBadge>
              </div>
              <p class="text-aux">{{ item.note }}</p>
            </div>
            <AppButton size="sm" @click="handle(item)">{{ item.action }}</AppButton>
          </div>
          <button v-if="actionItems.length > previewSize" class="more" type="button" :aria-expanded="showAllToday" @click="showAllToday = !showAllToday">
            {{ showAllToday ? '收起' : `展开其余 ${actionItems.length - previewSize} 项` }}<ChevronDown :size="14" :class="{ flipped: showAllToday }" />
          </button>
        </section>

        <section id="renewals" class="surface-card panel">
          <header class="panel-head">
            <BookOpenCheck :size="18" /><h2 class="section-title">续费预警</h2>
            <span class="text-caption">剩余 ≤ 12 课时 · {{ alerts.length }} 人</span>
          </header>
          <p v-if="!alerts.length" class="empty">暂无达到预警线的在读学员</p>
          <div v-for="{ student, pkg, count, percent } in alerts.slice(0, showAllRenewals ? undefined : previewSize)" :key="student.id" class="line entry" :class="{ urgent: pkg.remaining_lessons <= 0 }">
            <div class="entry-info">
              <div class="identity">
                <button class="student-link" type="button" @click="openProfile(student.id, '#renewal')">{{ student.name }}</button>
                <AppBadge :tone="pkg.remaining_lessons <= 0 ? 'danger' : pkg.remaining_weeks <= 2 ? 'warning' : 'neutral'">{{ pkg.stage_label }}</AppBadge>
                <span v-if="count > 1" class="text-caption">{{ count }} 个课包</span>
              </div>
              <div class="usage text-aux">
                <span>{{ pkg.subjects.join('、') }} · 剩 <b :class="{ danger: pkg.remaining_lessons <= 0 }">{{ pkg.remaining_lessons }} {{ pkg.unit }}</b></span>
                <span v-if="pkg.remaining_lessons <= 0" class="text-caption danger">确认结课或续课安排</span>
                <span v-else class="text-caption">约 {{ pkg.remaining_weeks }} 周</span>
                <span v-if="percent !== null" class="text-caption">已用 {{ percent }}%</span>
              </div>
              <div v-if="pkg.remaining_lessons > 0" class="balance-track" :class="{ low: pkg.remaining_weeks <= 2 }" :title="`预警线 12 课时，剩余 ${pkg.remaining_lessons} ${pkg.unit}`">
                <div :style="{ width: Math.max(0, pkg.remaining_lessons / 12 * 100) + '%' }"></div>
              </div>
            </div>
            <div class="renewal-actions">
              <AppButton size="sm" variant="ghost" @click="showAdvice(student)">谈单思路</AppButton>
              <AppButton size="sm" :variant="pkg.remaining_lessons <= 0 ? 'primary' : 'secondary'" @click="openProfile(student.id, '#renewal')">续课管理</AppButton>
            </div>
          </div>
          <button v-if="alerts.length > previewSize" class="more" type="button" :aria-expanded="showAllRenewals" @click="showAllRenewals = !showAllRenewals">
            {{ showAllRenewals ? '收起' : `展开其余 ${alerts.length - previewSize} 人` }}<ChevronDown :size="14" :class="{ flipped: showAllRenewals }" />
          </button>
        </section>
      </div>

    </template>

    <AppModal :open="!!adviceStudent" :title="`${adviceStudent?.name} · 谈单思路`" @close="closeAdvice">
      <StatePanel v-if="adviceError" mode="error" title="获取谈单思路失败" :description="adviceError" @retry="adviceStudent && showAdvice(adviceStudent)" />
      <StatePanel v-else-if="!advice" mode="loading" title="正在整理学习记录…" />
      <div v-else class="advice">
        <h3>阶段成果</h3>
        <p>{{ advice.outcome_comparison.baseline_comparison }}</p>
        <h3>沟通要点</h3>
        <p v-for="point in advice.homeroom_reference.talking_points" :key="point">{{ point }}</p>
        <p v-if="!advice.homeroom_reference.talking_points.length">{{ advice.current_weaknesses.note }}</p>
        <h3>下一步</h3>
        <p>{{ advice.homeroom_reference.options.join(' · ') }}</p>
        <p class="text-caption">仅供班主任参考，沟通前请核对学生实际情况。</p>
      </div>
      <template #footer>
        <AppButton @click="closeAdvice">关闭</AppButton>
        <AppButton variant="primary" @click="adviceStudent && openProfile(adviceStudent.id, '#renewal')">打开续课管理</AppButton>
      </template>
    </AppModal>
  </PageShell>
</template>

<style src="@/styles/modules/workbench.css" scoped></style>
