<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { BookOpen, RefreshCw } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import CoachAnalysisPanel from '@/components/coach/CoachAnalysisPanel.vue'
import CoachDrillPanel from '@/components/coach/CoachDrillPanel.vue'
import CoachResourceDrawer from '@/components/coach/CoachResourceDrawer.vue'
import CoachSaveFollowupModal from '@/components/coach/CoachSaveFollowupModal.vue'
import CoachSessionSidebar from '@/components/coach/CoachSessionSidebar.vue'
import CoachTargetBar from '@/components/coach/CoachTargetBar.vue'
import { api } from '@/api/client'
import { coachApi } from '@/api/coach'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { StudentListItem } from '@/types/api'
import type {
  CoachCaseData,
  CoachKbRef,
  CoachMeta,
  CoachRecordKind,
  CoachSavedCase,
  CoachSaveTargetType,
  CoachSession,
  CoachStudentContext,
  CoachStyle,
  CoachTargetMode,
} from '@/types/coach'

const sessionStore = useSessionStore()
const toast = useToastStore()

const loading = ref(true)
const error = ref('')
const meta = ref<CoachMeta | null>(null)
const sessions = ref<CoachSession[]>([])
const savedCases = ref<CoachSavedCase[]>([])
const students = ref<StudentListItem[]>([])

const activeSession = ref<CoachSession | null>(null)
const mainTab = ref<'analysis' | 'drill'>('analysis')
const analysisSubMode = ref<'consult' | 'record'>('consult')
const targetMode = ref<CoachTargetMode>('virtual')
const selectedStudentId = ref<string | null>(null)
const studentContext = ref<CoachStudentContext | null>(null)
const contextLoading = ref(false)
const contextError = ref('')
const useKb = ref(true)
const coachStyle = ref<CoachStyle>('guide')

const busy = ref(false)
const streamingText = ref('')
const streamingReasoning = ref('')
const streamingKbRefs = ref<CoachKbRef[]>([])
let abortController: AbortController | null = null

const resourceOpen = ref(false)
const resourceDocId = ref<string | null>(null)

const saveModalOpen = ref(false)
const saveModalContent = ref('')
const savingFollowup = ref(false)

const mainTabs = [
  { key: 'analysis' as const, label: '分析诊断' },
  { key: 'drill' as const, label: '模拟对练' },
]

const canSaveFollowup = computed(
  () => targetMode.value === 'real' && Boolean(selectedStudentId.value && studentContext.value),
)

async function loadStudents() {
  try {
    const all: StudentListItem[] = []
    const pageSize = 100
    let page = 1
    while (true) {
      const res = await api.getStudents({ q: '', grade: '', page, page_size: pageSize })
      all.push(...res.items)
      if (!res.items.length || all.length >= res.total || page >= 20) break
      page += 1
    }
    students.value = all
  } catch (err) {
    students.value = []
    toast.danger(err instanceof Error ? err.message : '读取学生列表失败')
  }
}

async function init() {
  loading.value = true
  error.value = ''
  try {
    const [m, sess, cases] = await Promise.all([
      coachApi.getMeta(),
      coachApi.listSessions(),
      coachApi.listCases(),
      loadStudents(),
    ])
    meta.value = m
    sessions.value = sess
    savedCases.value = cases
    if (sess.length && !activeSession.value) {
      applySessionToView(sess[0])
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载谈单教练失败'
  } finally {
    loading.value = false
  }
}

function applySessionToView(s: CoachSession) {
  activeSession.value = s
  targetMode.value = s.target_mode
  selectedStudentId.value = s.student_id
  useKb.value = s.use_kb
  coachStyle.value = s.style
  if (s.mode === 'train') {
    mainTab.value = 'drill'
  } else {
    mainTab.value = 'analysis'
    analysisSubMode.value = s.mode === 'record' ? 'record' : 'consult'
  }
  if (s.target_mode === 'real' && s.student_id) {
    fetchStudentContext(s.student_id)
  } else {
    studentContext.value = null
    contextError.value = ''
  }
}

function upsertSession(updated: CoachSession) {
  activeSession.value = updated
  const idx = sessions.value.findIndex((s) => s.id === updated.id)
  if (idx >= 0) sessions.value[idx] = updated
  else sessions.value.unshift(updated)
  sessions.value.sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at))
}

async function fetchStudentContext(studentId: string) {
  contextLoading.value = true
  contextError.value = ''
  try {
    studentContext.value = await coachApi.getStudentContext(studentId)
  } catch (err) {
    studentContext.value = null
    contextError.value = err instanceof Error ? err.message : '读取学生档案摘要失败'
  } finally {
    contextLoading.value = false
  }
}

async function ensureSession(desiredMode: CoachSession['mode']): Promise<CoachSession> {
  if (activeSession.value) {
    if (
      activeSession.value.mode !== desiredMode ||
      activeSession.value.target_mode !== targetMode.value ||
      activeSession.value.student_id !== (targetMode.value === 'real' ? selectedStudentId.value : null)
    ) {
      const updated = await coachApi.patchSession(activeSession.value.id, {
        mode: desiredMode,
        style: coachStyle.value,
        target_mode: targetMode.value,
        student_id: targetMode.value === 'real' ? selectedStudentId.value : null,
        use_kb: useKb.value,
      })
      upsertSession(updated)
      return updated
    }
    return activeSession.value
  }
  const created = await coachApi.createSession({
    mode: desiredMode,
    style: coachStyle.value,
    target_mode: targetMode.value,
    student_id: targetMode.value === 'real' ? selectedStudentId.value : null,
    use_kb: useKb.value,
  })
  upsertSession(created)
  return created
}

async function createNewSession() {
  const mode = mainTab.value === 'drill' ? 'train' : analysisSubMode.value
  try {
    const created = await coachApi.createSession({
      mode,
      style: coachStyle.value,
      target_mode: targetMode.value,
      student_id: targetMode.value === 'real' ? selectedStudentId.value : null,
      use_kb: useKb.value,
    })
    upsertSession(created)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '创建会话失败')
  }
}

async function selectSession(id: string) {
  const local = sessions.value.find((s) => s.id === id)
  if (local) applySessionToView(local)
  try {
    const fresh = await coachApi.getSession(id)
    upsertSession(fresh)
    applySessionToView(fresh)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '读取会话失败')
  }
}

async function togglePin(s: CoachSession) {
  try {
    const updated = await coachApi.patchSession(s.id, { pinned: !s.pinned })
    upsertSession(updated)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '操作失败')
  }
}

async function renameSession(s: CoachSession, title: string) {
  try {
    const updated = await coachApi.patchSession(s.id, { title })
    upsertSession(updated)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '改名失败')
  }
}

async function deleteSession(s: CoachSession) {
  try {
    await coachApi.deleteSession(s.id)
    sessions.value = sessions.value.filter((item) => item.id !== s.id)
    if (activeSession.value?.id === s.id) {
      activeSession.value = null
      if (sessions.value.length) applySessionToView(sessions.value[0])
    }
    toast.success('已删除会话')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '删除失败')
  }
}

async function handleTargetModeChange(mode: CoachTargetMode) {
  targetMode.value = mode
  if (mode === 'virtual') {
    studentContext.value = null
    contextError.value = ''
  } else if (selectedStudentId.value) {
    await fetchStudentContext(selectedStudentId.value)
  }
  if (activeSession.value) {
    const updated = await coachApi.patchSession(activeSession.value.id, {
      target_mode: mode,
      student_id: mode === 'real' ? selectedStudentId.value : null,
    })
    upsertSession(updated)
  }
}

async function handleSelectStudent(studentId: string) {
  selectedStudentId.value = studentId
  await fetchStudentContext(studentId)
  if (activeSession.value) {
    const updated = await coachApi.patchSession(activeSession.value.id, {
      target_mode: 'real',
      student_id: studentId,
    })
    upsertSession(updated)
  }
}

async function handleUseKbChange(val: boolean) {
  useKb.value = val
  if (activeSession.value) {
    const updated = await coachApi.patchSession(activeSession.value.id, { use_kb: val })
    upsertSession(updated)
  }
}

async function handleStyleChange(val: CoachStyle) {
  coachStyle.value = val
  if (activeSession.value) {
    const updated = await coachApi.patchSession(activeSession.value.id, { style: val })
    upsertSession(updated)
  }
}

async function handleApplyRealToDrill() {
  if (!studentContext.value) return
  mainTab.value = 'drill'
  const sess = await ensureSession('train')
  const updated = await coachApi.patchSession(sess.id, {
    mode: 'train',
    target_mode: 'real',
    student_id: studentContext.value.student.id,
    case: studentContext.value.suggested_case,
  })
  upsertSession(updated)
  toast.success(`已带入「${studentContext.value.student.name}」档案至陪练案例，可补全家长职业与预算后开练`)
}

function stopStream() {
  abortController?.abort()
  abortController = null
  busy.value = false
}

async function runStream(fn: (signal: AbortSignal) => Promise<{ session: CoachSession }>) {
  stopStream()
  busy.value = true
  streamingText.value = ''
  streamingReasoning.value = ''
  streamingKbRefs.value = []
  abortController = new AbortController()
  try {
    const done = await fn(abortController.signal)
    upsertSession(done.session)
  } catch (err) {
    if ((err as Error)?.name !== 'AbortError') {
      toast.danger(err instanceof Error ? err.message : '调用失败，请检查模型配置后重试')
    }
  } finally {
    busy.value = false
    streamingText.value = ''
    streamingReasoning.value = ''
    streamingKbRefs.value = []
    abortController = null
  }
}

async function handleSendConsult(content: string) {
  const sess = await ensureSession('consult')
  await runStream((signal) =>
    coachApi.chatStream(
      sess.id,
      { content, action: 'chat', use_kb: useKb.value },
      {
        signal,
        onMeta: (p) => { streamingKbRefs.value = p.kb_refs },
        onDelta: (d) => {
          if (d.text) streamingText.value += d.text
          if (d.reasoning) streamingReasoning.value += d.reasoning
        },
      },
    ),
  )
}

async function handleSendRecord(payload: { transcript: string; kind: CoachRecordKind }) {
  const sess = await ensureSession('record')
  await runStream((signal) =>
    coachApi.recordStream(
      sess.id,
      { ...payload, use_kb: useKb.value },
      {
        signal,
        onMeta: (p) => { streamingKbRefs.value = p.kb_refs },
        onDelta: (d) => {
          if (d.text) streamingText.value += d.text
          if (d.reasoning) streamingReasoning.value += d.reasoning
        },
      },
    ),
  )
}

async function handleApplyDrillCase(caseData: CoachCaseData, autoStart: boolean) {
  const sess = await ensureSession('train')
  const updated = await coachApi.patchSession(sess.id, {
    mode: 'train',
    case: caseData,
    view_state: 'train',
    title: `陪练 · ${caseData.cs_stuName}（${caseData.cs_grade}）${caseData.cs_role}`,
  })
  upsertSession(updated)
  if (autoStart) {
    await handleDrillChat('（进入陪练）')
  }
}

async function handleSaveCase(name: string, caseData: CoachCaseData) {
  try {
    const row = await coachApi.createCase(name, caseData)
    savedCases.value.unshift(row)
    toast.success(`已保存案例：${row.name}`)
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存案例失败')
  }
}

async function handleDeleteCase(caseId: string) {
  try {
    await coachApi.deleteCase(caseId)
    savedCases.value = savedCases.value.filter((c) => c.id !== caseId)
    toast.success('已删除案例')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '删除案例失败')
  }
}

async function handleDrillChat(content: string) {
  const sess = await ensureSession('train')
  await runStream((signal) =>
    coachApi.chatStream(
      sess.id,
      { content, action: 'chat', use_kb: useKb.value },
      {
        signal,
        onMeta: (p) => { streamingKbRefs.value = p.kb_refs },
        onDelta: (d) => { if (d.text) streamingText.value += d.text },
      },
    ),
  )
}

async function handleSummon() {
  const sess = await ensureSession('train')
  await runStream((signal) =>
    coachApi.chatStream(
      sess.id,
      { content: '接下来我该怎么做？', action: 'summon', use_kb: useKb.value },
      {
        signal,
        onMeta: (p) => { streamingKbRefs.value = p.kb_refs },
        onDelta: (d) => { if (d.text) streamingText.value += d.text },
      },
    ),
  )
}

async function handleResume() {
  const sess = await ensureSession('train')
  await runStream((signal) =>
    coachApi.chatStream(
      sess.id,
      { content: '', action: 'resume', use_kb: false },
      { signal, onDelta: () => undefined },
    ),
  )
}

async function handleReview() {
  const sess = await ensureSession('train')
  await runStream((signal) =>
    coachApi.reviewStream(
      sess.id,
      { use_kb: useKb.value },
      {
        signal,
        onMeta: (p) => { streamingKbRefs.value = p.kb_refs },
        onDelta: (d) => { if (d.text) streamingText.value += d.text },
      },
    ),
  )
}

function openKbDoc(docId: string) {
  resourceDocId.value = docId
  resourceOpen.value = true
}

function openSaveModal(content: string) {
  saveModalContent.value = content
  saveModalOpen.value = true
}

async function submitSaveFollowup(payload: {
  target_type: CoachSaveTargetType
  content: string
  channel: string
  stage: string
  outcome: string
  next_followup_date?: string
}) {
  if (!activeSession.value) return
  savingFollowup.value = true
  try {
    await coachApi.saveFollowup(activeSession.value.id, payload)
    saveModalOpen.value = false
    toast.success(payload.target_type === 'renewal' ? '已写入学生「续课管理」记录' : '已写入学生「谈单与入学」跟进时间线')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存失败')
  } finally {
    savingFollowup.value = false
  }
}

watch(() => sessionStore.roleVersion, () => {
  activeSession.value = null
  studentContext.value = null
  selectedStudentId.value = null
  init()
})

onMounted(init)
</script>

<template>
  <PageShell class="coach-shell">
    <PageHeader
      title="AI 谈单教练 Jonny"
      :badge="meta ? `${meta.assets.kb_sections} 篇知识库` : undefined"
      badge-tone="primary"
    >
      <template #meta>
        <AppBadge v-if="meta" :tone="meta.llm_status.configured ? 'success' : 'warning'">
          {{ meta.llm_status.configured ? meta.llm_status.model : '未配置 API Key' }}
        </AppBadge>
      </template>
      <template #actions>
        <AppTabs v-model="mainTab" :items="mainTabs" variant="segmented" aria-label="谈单教练双模块" />
        <AppButton variant="secondary" size="sm" @click="resourceDocId = null; resourceOpen = true">
          <BookOpen :size="14" aria-hidden="true" />
          知识库 / 学习中心
        </AppButton>
        <AppButton variant="secondary" size="sm" icon-only title="刷新" aria-label="刷新" :loading="loading" @click="init">
          <RefreshCw :size="14" aria-hidden="true" />
        </AppButton>
      </template>
    </PageHeader>

    <StatePanel v-if="error" mode="error" title="无法加载谈单教练" :description="error" @retry="init" />
    <StatePanel v-else-if="loading && !meta" mode="loading" title="正在加载谈单教练与知识库…" />

    <template v-else-if="meta">
      <CoachTargetBar
        :target-mode="targetMode"
        :students="students"
        :selected-student-id="selectedStudentId"
        :student-context="studentContext"
        :context-loading="contextLoading"
        :context-error="contextError"
        :use-kb="useKb"
        @update:target-mode="handleTargetModeChange"
        @select-student="handleSelectStudent"
        @update:use-kb="handleUseKbChange"
        @apply-to-drill="handleApplyRealToDrill"
      />

      <div class="coach-grid">
        <CoachSessionSidebar
          :sessions="sessions"
          :active-id="activeSession?.id ?? null"
          :loading="loading"
          @create="createNewSession"
          @select="selectSession"
          @pin="togglePin"
          @rename="renameSession"
          @remove="deleteSession"
        />

        <CoachAnalysisPanel
          v-if="mainTab === 'analysis'"
          v-model:sub-mode="analysisSubMode"
          :style="coachStyle"
          :styles="meta.styles"
          :hints="meta.hints"
          :messages="activeSession?.mode === 'train' ? [] : (activeSession?.messages ?? [])"
          :streaming-text="streamingText"
          :streaming-reasoning="streamingReasoning"
          :streaming-kb-refs="streamingKbRefs"
          :busy="busy"
          :target-mode="targetMode"
          :can-save-followup="canSaveFollowup"
          @update:style="handleStyleChange"
          @send-consult="handleSendConsult"
          @send-record="handleSendRecord"
          @stop="stopStream"
          @open-kb-doc="openKbDoc"
          @save-followup="openSaveModal"
        />

        <CoachDrillPanel
          v-else
          :presets="meta.virtual_presets"
          :saved-cases="savedCases"
          :case-data="activeSession?.case ?? {}"
          :view-state="activeSession?.view_state ?? 'train'"
          :messages="activeSession?.mode === 'train' ? activeSession.messages : []"
          :streaming-text="streamingText"
          :streaming-kb-refs="streamingKbRefs"
          :busy="busy"
          :can-save-followup="canSaveFollowup"
          :has-real-student="Boolean(studentContext)"
          @apply-case="handleApplyDrillCase"
          @save-case="handleSaveCase"
          @delete-case="handleDeleteCase"
          @use-real-student="handleApplyRealToDrill"
          @send="handleDrillChat"
          @summon="handleSummon"
          @resume="handleResume"
          @review="handleReview"
          @stop="stopStream"
          @open-kb-doc="openKbDoc"
          @save-followup="openSaveModal"
        />
      </div>
    </template>

    <CoachResourceDrawer
      :open="resourceOpen"
      :initial-doc-id="resourceDocId"
      @close="resourceOpen = false"
    />

    <CoachSaveFollowupModal
      :open="saveModalOpen"
      :initial-content="saveModalContent"
      :student-context="studentContext"
      :saving="savingFollowup"
      @close="saveModalOpen = false"
      @submit="submitSaveFollowup"
    />
  </PageShell>
</template>

<style scoped>
.coach-shell {
  height: calc(100vh - var(--topbar-height));
  padding: 14px var(--page-gutter-wide) 16px;
  gap: 12px;
  overflow: hidden;
}

.coach-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  gap: 12px;
  align-items: stretch;
  overflow: hidden;
}

@media (max-width: 1023px) {
  .coach-shell {
    height: auto;
    min-height: calc(100vh - var(--topbar-height));
    overflow: visible;
    padding: 12px;
  }
  .coach-grid {
    grid-template-columns: minmax(0, 1fr);
    overflow: visible;
  }
}
</style>
