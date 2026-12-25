<script setup lang="ts">
import { useRecordDeletion } from './useRecordDeletion'
import FileDropzone from '@/components/ui/FileDropzone.vue'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-vue-next'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, api } from '@/api/client'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import { useToastStore } from '@/stores/toast'
import {
  blocks,
  planStatuses,
  statuses,
  relations,
  type PlanDeletionImpact,
  type PlanLifecycle,
  type PlanHistory,
  type PlanVersion,
  type PlanItem,
  type PlanWarning,
  type TeachingPlan,
} from '@/types/teachingPlan'

const props = defineProps<{ studentId: string; subjects: string[]; history: PlanHistory }>()
const emit = defineEmits<{ refresh: []; referencesChanged: [] }>()
const toast = useToastStore()
function friendlyPlanError(err: unknown, fallback: string): string {
  return err instanceof ApiError && [404, 409, 422].includes(err.status) ? err.message : fallback
}
const statusKeys = Object.keys(statuses) as Array<keyof typeof statuses>
function normalizeStatus(status: string): keyof typeof statuses {
  return status === 'in_progress' || status === 'adjusted' || !(status in statuses)
    ? 'pending'
    : status as keyof typeof statuses
}
function total(items: PlanItem[]) {
  return {
    sessions: items.reduce((s, i) => s + i.planned_sessions, 0),
    hours: +items.reduce((s, i) => s + (i.planned_hours || 0), 0).toFixed(4),
  }
}
function sessionsFor(items: PlanItem[], status: keyof typeof statuses) {
  return total(items.filter((item) => normalizeStatus(item.status) === status)).sessions
}

const selected = ref('')
const filters = { all: '全部计划', active: '进行中', ended: '已结课 / 已中止' } as const
const planFilter = ref<keyof typeof filters>('active')
const heads = computed(() => props.history.versions.filter((v) => v.is_active))
if (!heads.value.some((row) => row.plan_status === 'active')) planFilter.value = 'all'
const filteredPlans = computed(() => heads.value.filter((row) => (
  planFilter.value === 'all' || (planFilter.value === 'active') === (row.plan_status === 'active')
)))
const current = computed(() => filteredPlans.value.find((row) => row.plan_id === selected.value)
  ?? filteredPlans.value.find((row) => row.plan_status === 'active') ?? filteredPlans.value[0])
const revisionId = ref('')
const historyOpen = ref(false)
const planCardsScroller = ref<HTMLDivElement | null>(null)
const planCardsOverflow = ref(false)
const canScrollPlansLeft = ref(false)
const canScrollPlansRight = ref(false)
let planCardsResizeObserver: ResizeObserver | undefined
function observePlanScroller() {
  const scroller = planCardsScroller.value
  if (!scroller || typeof ResizeObserver === 'undefined') return
  if (!planCardsResizeObserver) planCardsResizeObserver = new ResizeObserver(updatePlanScrollState)
  planCardsResizeObserver.observe(scroller)
}
function updatePlanScrollState() {
  const scroller = planCardsScroller.value
  if (!scroller) return
  planCardsOverflow.value = scroller.scrollWidth > scroller.clientWidth + 1
  canScrollPlansLeft.value = scroller.scrollLeft > 1
  canScrollPlansRight.value = scroller.scrollLeft + scroller.clientWidth < scroller.scrollWidth - 1
}
function scrollPlans(direction: -1 | 1) {
  const scroller = planCardsScroller.value
  if (!scroller) return
  scroller.scrollBy({ left: direction * scroller.clientWidth * 0.8, behavior: 'smooth' })
}
async function revealSelectedPlan() {
  await nextTick()
  const selectedCard = planCardsScroller.value?.querySelector<HTMLButtonElement>('.plan-card[aria-pressed="true"]')
  selectedCard?.scrollIntoView?.({ block: 'nearest', inline: 'nearest', behavior: 'smooth' })
  updatePlanScrollState()
}
function setPlanFilter(key: keyof typeof filters) {
  planFilter.value = key
  void revealSelectedPlan()
}
function selectPlan(planId: string) {
  selected.value = planId
  revisionId.value = ''
}
watch(() => filteredPlans.value.map((row) => row.plan_id).join('|'), async () => {
  await nextTick()
  observePlanScroller()
  updatePlanScrollState()
})
watch(planFilter, () => {
  void revealSelectedPlan()
}, { flush: 'post' })
watch(() => current.value?.plan_id, () => {
  revisionId.value = ''
  historyOpen.value = false
  void revealSelectedPlan()
}, { flush: 'post' })
onMounted(() => {
  observePlanScroller()
  updatePlanScrollState()
  window.addEventListener('resize', updatePlanScrollState)
})
onBeforeUnmount(() => {
  planCardsResizeObserver?.disconnect()
  window.removeEventListener('resize', updatePlanScrollState)
})
const versions = computed(() => props.history.versions.filter((v) => v.plan_id === current.value?.plan_id))
const view = computed(() => versions.value.find((v) => v.id === revisionId.value) ?? current.value)
const plan = computed(() => view.value?.plan)
const itemKeys = computed(() => new Map(view.value?.plan.items.map((item, index) => [item.seq, view.value!.item_ids[index]])))
const changes = computed(() => props.history.adjustments.filter((a) => a.plan_group_id === current.value?.plan_id))
const statusFilter = ref<'all' | keyof typeof statuses>('all')
function setStatusFilter(key: string) {
  statusFilter.value = key === 'all' ? 'all' : normalizeStatus(key)
}
const visibleItems = computed(() => (plan.value?.items ?? []).filter(
  (item) => statusFilter.value === 'all' || normalizeStatus(item.status) === statusFilter.value,
))
const statusEdits = ref<Record<string, keyof typeof statuses>>({})
const savingStatuses = ref(false)
const statusChanges = computed(() => Object.entries(statusEdits.value).map(([plan_item_id, status]) => ({ plan_item_id, status })))
watch(() => [view.value?.id, view.value?.change_token], () => {
  statusFilter.value = 'all'
  statusEdits.value = {}
})
function editStatus(item: PlanItem, event: Event) {
  const key = itemKeys.value.get(item.seq)
  if (!key) return
  const status = normalizeStatus((event.target as HTMLSelectElement).value)
  if (status === normalizeStatus(item.status)) delete statusEdits.value[key]
  else statusEdits.value[key] = status
}
async function saveStatuses() {
  const version = view.value
  if (!version?.is_active || version.plan_status === 'terminated' || savingStatuses.value || !statusChanges.value.length) return
  savingStatuses.value = true
  try {
    await api.updateTeachingPlanStatuses(props.studentId, version.plan_id, statusChanges.value, version.change_token)
    statusEdits.value = {}
    toast.success('课次状态已保存')
    emit('refresh')
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) {
      toast.warning('教学计划已更新，请在最新版本重新选择状态')
      emit('refresh')
    } else {
      toast.danger('课次状态保存失败，请重试')
    }
  } finally {
    savingStatuses.value = false
  }
}
const all = computed(() => total(plan.value?.items ?? []))
const done = computed(() => total((plan.value?.items ?? []).filter((i) => normalizeStatus(i.status) === 'completed')))
const skipped = computed(() => sessionsFor(plan.value?.items ?? [], 'skipped'))
const statusCounts = computed(() => statusKeys.reduce((result, key) => {
  result[key] = (plan.value?.items ?? []).filter((i) => normalizeStatus(i.status) === key).length
  return result
}, {} as Record<keyof typeof statuses, number>))
const visibleStatusKeys = computed(() => statusKeys.filter((key) => key !== 'skipped' || statusCounts.value.skipped > 0))
function links(seq: number) {
  return props.history.links.filter((l) => l.plan_item_id === itemKeys.value.get(seq) && versions.value.some((v) => v.id === l.plan_id))
}

const note = ref('')
async function readSummary(id: string) {
  try { note.value = (await api.planCandidates(props.studentId, id)).raw_note || '无原文' }
  catch (err) { toast.danger(friendlyPlanError(err, '课堂总结加载失败，请稍后重试')) }
}
async function download(version: PlanVersion) {
  try {
    const url = URL.createObjectURL(await api.teachingSource(props.studentId, version.id))
    const a = document.createElement('a'); a.href = url; a.download = version.filename!; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (err) { toast.danger(friendlyPlanError(err, '教学计划原件下载失败，请稍后重试')) }
}

const open = ref(false)
const busy = ref(false)
const error = ref('')
const draft = ref<TeachingPlan>()
const file = ref<File>()
const raw = ref('')
const subject = ref('')
const reason = ref('')
const ack = ref(false)
const mode = ref<'new' | 'edit' | 'replace'>('new')
const target = ref<PlanVersion>()
const checkedRows = ref<number[]>([])
const completedRemovals = ref(false)
const importTitle = ref('')
const importTerm = ref('')
let digest: string | null = null
let prior: (string | null)[] | null = null
let creationId: string | undefined
function start(action: typeof mode.value) {
  mode.value = action
  target.value = action === 'new' ? undefined : current.value
  const version = target.value
  open.value = true
  error.value = raw.value = reason.value = ''
  ack.value = completedRemovals.value = false
  checkedRows.value = []
  file.value = undefined
  digest = null
  creationId = action === 'new'
    ? Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
    : undefined
  subject.value = version?.plan.subject ?? props.subjects[0] ?? ''
  importTitle.value = version?.plan.title ?? ''
  importTerm.value = version?.plan.term ?? ''
  draft.value = action === 'edit' && version ? JSON.parse(JSON.stringify(version.plan)) : undefined
  prior = action === 'edit' && version ? [...version.item_ids] : null
}
function form() { const data = new FormData(); if (file.value) data.append('file', file.value); return data }
async function extract() {
  busy.value = true; error.value = ''
  try {
    const data = form(); data.append('subject', subject.value); if (!file.value) data.append('text', raw.value)
    const result = await api.extractTeachingPlan(props.studentId, data)
    digest = result.source_digest
    draft.value = {
      ...result.plan,
      title: importTitle.value || result.plan.title,
      term: importTerm.value || result.plan.term,
      teacher_name: result.plan.teacher_name || target.value?.plan.teacher_name || null,
    }
  } catch (err) {
    error.value = err instanceof ApiError && err.code === 'INVALID_PLAN_SOURCE' && err.message.startsWith('原文表格有')
      ? err.message
      : friendlyPlanError(err, '教学计划解析失败，请稍后重试')
  }
  finally { busy.value = false }
}
const warningList = computed<PlanWarning[]>(() => {
  if (!draft.value) return []
  const d = draft.value
  const list = (d.actionable_warnings ?? []).filter((w) => mode.value !== 'edit' || w.code !== 'TOTAL_MISMATCH')
  for (const message of d.extraction_warnings ?? []) {
    if (/normalized_chapters|默认\s*pending|planned_hours|planned_sessions|grade_hint/.test(message)) continue
    if (mode.value === 'edit' && /^(课次数不一致|课时总数不一致)/.test(message)) continue
    if (!list.some((w) => w.message === message) && message.trim()) {
      list.push({ code: 'OTHER', level: 'warning', title: '请核对解析提示', message })
    }
  }
  const effective = total(d.items)
  if (mode.value !== 'edit' && d.declared_total_sessions && effective.sessions !== d.declared_total_sessions && !list.some((w) => w.code === 'TOTAL_MISMATCH'))
    list.push({ code: 'TOTAL_MISMATCH', level: 'warning', title: '课次数不一致', message: `有效明细 ${effective.sessions} 次，原文声明 ${d.declared_total_sessions} 次` })
  if (mode.value !== 'edit' && d.declared_total_hours && effective.hours !== d.declared_total_hours && !list.some((w) => w.code === 'TOTAL_MISMATCH'))
    list.push({ code: 'TOTAL_MISMATCH', level: 'warning', title: '课时总数不一致', message: `有效明细 ${effective.hours} 课时，原文声明 ${d.declared_total_hours} 课时` })
  if (d.items.some((i) => !i.planned_hours)) list.push({ code: 'OTHER', level: 'error', title: '缺少课时', message: '有课次未填写计划课时，请补充后发布。' })
  return list.slice(0, 4)
})
const warningMessages = computed(() => warningList.value.map((w) => w.message))
const auditLogs = computed(() => draft.value?.parse_audit_logs ?? [])
const diffLines = computed(() => {
  if (!draft.value) return []
  const old = target.value?.plan
  if (!old) return []
  const lines: string[] = []
  const oldTotal = total(old.items); const newTotal = total(draft.value.items)
  if (oldTotal.sessions !== newTotal.sessions || oldTotal.hours !== newTotal.hours) lines.push(`有效总量 ${oldTotal.sessions} 次 / ${oldTotal.hours} 课时 → ${newTotal.sessions} 次 / ${newTotal.hours} 课时`)
  const former = new Map(target.value?.item_ids.map((id, index) => [id, old.items[index]]))
  const compared = new Set<PlanItem>()
  draft.value.items.forEach((b, i) => {
    const id = prior?.[i]
    const a = prior ? (id ? former.get(id) : undefined) : old.items.find(item => item.topic === b.topic && !compared.has(item))
    if (!a) lines.push(`#${i + 1} 新增：${b.topic}`)
    else {
      compared.add(a)
      const changes: string[] = []
      if (a.phase_name !== b.phase_name) changes.push(`阶段 ${a.phase_name} → ${b.phase_name}`)
      if (normalizeStatus(a.status) !== normalizeStatus(b.status)) changes.push(`状态 ${statuses[normalizeStatus(a.status)]} → ${statuses[normalizeStatus(b.status)]}`)
      if (a.topic !== b.topic) changes.push(`主题 ${a.topic} → ${b.topic}`)
      if (a.key_points.join('\n') !== b.key_points.join('\n')) changes.push('重点内容更新')
      if (changes.length) lines.push(`#${i + 1} ${changes.join('，')}`)
    }
  })
  for (const item of old.items) if (!compared.has(item)) lines.push(`#${item.seq} 删除：${item.topic}`)
  return lines.length ? lines : ['与当前版本相比没有字段变化']
})
watch(() => warningMessages.value.join('\n'), () => { ack.value = false })
function removeRows(indexes: number[]) {
  const items = draft.value!.items
  const removesCompleted = indexes.some((index) => {
    const id = prior?.[index]
    const formerIndex = id && target.value ? target.value.item_ids.indexOf(id) : -1
    const original = formerIndex >= 0 ? target.value?.plan.items[formerIndex] : undefined
    return normalizeStatus(original?.status ?? items[index].status) === 'completed'
  })
  if (removesCompleted && !window.confirm('所选课次中有已完成授课的记录。删除会影响历史进度与考教对照，确定删除吗？')) return
  if (removesCompleted) completedRemovals.value = true
  for (const index of [...indexes].sort((a, b) => b - a)) {
    items.splice(index, 1)
    prior?.splice(index, 1)
  }
  checkedRows.value = []
}
function selectPending() {
  checkedRows.value = (draft.value?.items ?? []).flatMap((item, index) => normalizeStatus(item.status) === 'pending' ? [index] : [])
}
function updateKeyPoints(item: PlanItem, event: Event) {
  const input = event.target as HTMLTextAreaElement
  item.key_points = input.value.split('\n').map((point) => point.trim()).filter(Boolean)
}
function append() {
  const items = draft.value!.items
  const last = items[items.length - 1]
  items.push({
    seq: (last?.seq ?? 0) + 1,
    phase_name: last?.phase_name ?? '课程推进',
    topic: '',
    key_points: [],
    normalized_chapters: [],
    status: 'pending',
    planned_hours: null,
    planned_sessions: 1,
    remark: null,
  })
  prior?.push(null)
}
async function save() {
  const d = draft.value!
  if (!d.title.trim() || !d.subject.trim() || (!d.items.length && !target.value) || d.items.some((i) => !i.topic.trim() || !i.phase_name.trim() || !(Number(i.planned_hours) > 0) || !Number.isInteger(i.planned_sessions) || i.planned_sessions < 1)) {
    error.value = '请检查标题、科目、阶段、主题、次数和课时'; return
  }
  if (mode.value === 'replace') {
    const topics = d.items.map((item) => item.topic)
    const removesCompleted = target.value?.plan.items.reduce((removed, item) => {
      const index = topics.indexOf(item.topic)
      if (index >= 0) topics.splice(index, 1)
      return removed || (index < 0 && normalizeStatus(item.status) === 'completed')
    }, false)
    if (removesCompleted) {
      if (!window.confirm('重传将移除部分已完成课次，可能影响历史进度与考教对照。确定继续吗？')) return
      completedRemovals.value = true
    }
  }
  busy.value = true; error.value = ''
  try {
    const data = form()
    data.append('review', JSON.stringify({
      plan: { ...d, stages: null, extraction_warnings: warningMessages.value, actionable_warnings: warningList.value },
      plan_id: target.value?.plan_id,
      creation_id: creationId,
      base_version: target.value?.version ?? 0,
      change_token: target.value?.change_token,
      reason: reason.value || (mode.value === 'replace' ? '重传更新此计划' : ''),
      source_digest: digest,
      previous_item_ids: prior,
      warnings_acknowledged: ack.value,
      completed_removals_acknowledged: completedRemovals.value,
    }))
    const result = await api.confirmTeachingPlan(props.studentId, data)
    selected.value = result.plan_id
    planFilter.value = 'all'
    revisionId.value = ''
    open.value = false
    toast.success(mode.value === 'new' ? '已新增教学计划' : '教学计划已更新')
    emit('refresh')
  } catch (err) {
    error.value = friendlyPlanError(err, '教学计划保存失败，请稍后重试')
    if (err instanceof ApiError && err.status === 409) emit('refresh')
  }
  finally { busy.value = false }
}
const { deleting, remove } = useRecordDeletion(() => props.studentId)
async function deleteVersion(version: PlanVersion) {
  if (version.is_active) return
  if (await remove(version.id, `「${version.plan.title}」的历史修订 v${version.version}`, (id) => api.deleteTeachingPlanRevision(id, version.plan_id, version.id))) {
    revisionId.value = ''
    emit('refresh')
  }
}

const action = ref<'terminate' | 'delete'>()
const actionPlan = ref<PlanVersion>()
const actionBusy = ref(false)
const actionError = ref('')
const impact = ref<PlanDeletionImpact>()
const acknowledgeDeletion = ref(false)
const terminationReason = ref('')
const removeSkipped = ref(false)
const riskyDeletion = computed(() => Boolean(
  impact.value && (impact.value.completed_items || impact.value.lesson_summaries || impact.value.exam_alignments),
))
const removalCounts = computed(() => {
  const items = actionPlan.value?.plan.items ?? []
  return { completed: sessionsFor(items, 'completed'), pending: sessionsFor(items, 'pending'), skipped: sessionsFor(items, 'skipped') }
})

async function showAction(mode: 'terminate' | 'delete', row = current.value) {
  if (!row || actionBusy.value) return
  action.value = mode
  actionPlan.value = row
  actionError.value = terminationReason.value = ''
  removeSkipped.value = acknowledgeDeletion.value = false
  impact.value = undefined
  if (mode === 'terminate') return
  actionBusy.value = true
  try {
    impact.value = await api.teachingPlanDeletionImpact(props.studentId, row.plan_id)
  } catch (err) {
    actionError.value = friendlyPlanError(err, '暂时无法检查删除影响，请重试')
  } finally {
    actionBusy.value = false
  }
}

async function confirmAction() {
  const row = actionPlan.value
  if (!row || actionBusy.value) return
  const terminating = action.value === 'terminate'
  actionBusy.value = true
  actionError.value = ''
  try {
    if (terminating) {
      await api.terminateTeachingPlan(props.studentId, row.plan_id, {
        change_token: row.change_token, reason: terminationReason.value, remove_skipped: removeSkipped.value,
      })
      if (planFilter.value === 'active') planFilter.value = 'all'
      selected.value = row.plan_id
      revisionId.value = ''
      toast.success('已中止计划并保留已完成记录。可点击「＋ 新增教学计划」录入新老师的课程表。')
    } else {
      if (!impact.value || (riskyDeletion.value && !acknowledgeDeletion.value)) return
      await api.deleteTeachingPlan(props.studentId, row.plan_id, impact.value.change_token, acknowledgeDeletion.value)
      selected.value = revisionId.value = ''
      toast.success('已删除教学计划')
    }
    action.value = undefined
    emit('refresh')
    emit('referencesChanged')
  } catch (err) {
    actionError.value = friendlyPlanError(err, '操作失败，请重试')
    if (err instanceof ApiError && err.status === 409) {
      impact.value = undefined
      emit('refresh')
    }
  } finally {
    actionBusy.value = false
  }
}

async function changeLifecycle(row: PlanVersion, status: Exclude<PlanLifecycle, 'terminated'>) {
  if (actionBusy.value) return
  actionBusy.value = true
  try {
    await api.updateTeachingPlanLifecycle(props.studentId, row.plan_id, status, row.change_token)
    planFilter.value = 'all'
    selected.value = row.plan_id
    toast.success(`计划已标记为${planStatuses[status]}`)
    emit('refresh')
  } catch (err) {
    toast.danger(friendlyPlanError(err, '计划状态更新失败，请重试'))
    if (err instanceof ApiError && err.status === 409) emit('refresh')
  } finally {
    actionBusy.value = false
  }
}
</script>

<template>
  <div class="sheet">
    <div class="plans-toolbar">
      <div class="status-filter" aria-label="计划状态筛选">
        <button v-for="(label, key) in filters" :key="key" type="button"
          :class="{ active: planFilter === key }" :aria-pressed="planFilter === key"
          @click="setPlanFilter(key)">{{ label }}<small v-if="key === 'all'"> {{ heads.length }}</small></button>
      </div>
      <AppButton variant="primary" size="sm" @click="start('new')"><Plus aria-hidden="true" />新增教学计划</AppButton>
    </div>
    <div v-if="filteredPlans.length" class="plan-cards-wrap">
      <button v-if="planCardsOverflow && canScrollPlansLeft" type="button" class="plan-scroll-button plan-scroll-left"
        aria-label="向左滚动教学计划" @click="scrollPlans(-1)"><ChevronLeft aria-hidden="true" /></button>
      <div ref="planCardsScroller" class="plan-cards" aria-label="教学计划" @scroll.passive="updatePlanScrollState">
        <button v-for="row in filteredPlans" :key="row.plan_id" type="button" class="plan-card"
          :aria-pressed="current?.plan_id === row.plan_id" :disabled="savingStatuses"
          @click="selectPlan(row.plan_id)">
          <span class="plan-card-title"><strong :title="row.plan.title">{{ row.plan.title }}</strong><span class="pill" :class="`plan-${row.plan_status}`">{{ planStatuses[row.plan_status] }}</span></span>
          <small>{{ [row.plan.subject, row.plan.teacher_name, row.plan.term].filter(Boolean).join(' · ') }}</small>
          <span>已完成 {{ sessionsFor(row.plan.items, 'completed') }}/{{ total(row.plan.items).sessions }} 次</span>
        </button>
      </div>
      <button v-if="planCardsOverflow && canScrollPlansRight" type="button" class="plan-scroll-button plan-scroll-right"
        aria-label="向右滚动教学计划" @click="scrollPlans(1)"><ChevronRight aria-hidden="true" /></button>
    </div>
    <div v-if="current" class="line plan-actions">
      <AppButton size="sm" :disabled="current.plan_status === 'terminated' || savingStatuses" @click="start('edit')">调整计划</AppButton>
      <AppButton size="sm" :disabled="current.plan_status === 'terminated' || savingStatuses" @click="start('replace')">重传更新此计划</AppButton>
      <details class="more-actions" :key="current.plan_id">
        <summary>更多操作</summary>
        <div class="more-menu">
          <button v-if="current.plan_status === 'active'" type="button" :disabled="actionBusy" @click="changeLifecycle(current, 'completed')">标记为已结课</button>
          <button v-else type="button" :disabled="actionBusy" @click="changeLifecycle(current, 'active')">恢复为进行中</button>
          <button v-if="current.plan_status !== 'terminated'" type="button" :disabled="actionBusy" @click="showAction('terminate')">中止并清理未授课</button>
          <button v-if="current.filename" type="button" @click="download(current)">下载原件</button>
          <button type="button" @click="historyOpen = !historyOpen; revisionId = ''">历史修订</button>
          <button type="button" class="danger-text" :disabled="actionBusy" @click="showAction('delete')">删除此计划</button>
        </div>
      </details>
    </div>
    <div v-if="current && historyOpen" class="line revisions">
      <label>历史修订
        <select v-model="revisionId" class="form-select compact" :disabled="savingStatuses">
          <option value="">当前修订 v{{ current.version }}</option>
          <option v-for="row in versions.filter((v) => !v.is_active)" :key="row.id" :value="row.id">v{{ row.version }}</option>
        </select>
      </label>
      <AppButton v-if="view && !view.is_active && view.filename" size="sm" @click="download(view)">下载此修订原件</AppButton>
      <AppButton v-if="view && !view.is_active" size="sm" variant="danger" :loading="deleting === view.id" @click="deleteVersion(view)">删除此历史修订</AppButton>
    </div>
    <template v-if="view && plan">
      <div class="line"><strong>{{ plan.title }}</strong><span v-if="!view.is_active" class="pill">历史修订 v{{ view.version }}</span><small>{{ plan.grade }}</small></div>
      <p v-if="view.plan_status === 'terminated'" class="termination-note">已中止 {{ view.terminated_at?.slice(0, 10) }}<span v-if="view.terminated_reason"> · {{ view.terminated_reason }}</span></p>
      <div>已完成 {{ done.sessions }} / {{ all.sessions }} 次 · {{ done.hours }} / {{ all.hours }} {{ plan.unit_label }}<span v-if="skipped" class="text-caption">（已跳过 {{ skipped }} 次）</span></div>
      <progress :value="done.sessions" :max="all.sessions || 1" aria-label="已完成课次" />
      <div class="status-filter" aria-label="课次状态筛选">
        <button v-for="key in ['all', ...visibleStatusKeys]" :key="key" type="button" :class="{ active: statusFilter === key }" @click="setStatusFilter(key)">{{ key === 'all' ? '全部' : statuses[key as keyof typeof statuses] }}<small v-if="key !== 'all'"> {{ statusCounts[key as keyof typeof statuses] }}</small></button>
      </div>
      <div v-if="statusChanges.length" class="line status-actions">
        <AppButton variant="primary" size="sm" :loading="savingStatuses" @click="saveStatuses">
          保存状态调整（{{ statusChanges.length }}）
        </AppButton>
        <AppButton size="sm" :disabled="savingStatuses" @click="statusEdits = {}">取消调整</AppButton>
      </div>
      <details v-if="plan.summary_blocks"><summary>基础诊断 / 阶段目标与达标线 / 家校配合建议</summary><template v-for="(label, k) in blocks" :key="k"><p v-if="plan.summary_blocks[k]"><b>{{ label }}</b>　{{ plan.summary_blocks[k] }}</p></template></details>
      <p v-if="!visibleItems.length" class="text-aux">没有符合此状态的课次。</p>
      <div v-else class="review-table-scroll">
        <table class="plan-items-table" aria-label="已发布课次明细">
          <thead>
            <tr>
              <th scope="col">序号</th>
              <th scope="col">授课主题</th>
              <th scope="col">重点内容</th>
              <th scope="col">状态</th>
              <th scope="col">计划课量</th>
              <th scope="col">备注</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in visibleItems" :key="item.seq" :class="{ skipped: normalizeStatus(item.status) === 'skipped' }">
              <th scope="row">{{ item.seq }}</th>
              <td>
                <strong>{{ item.topic }}</strong>
                <div class="line">
                  <button v-for="link in links(item.seq)" :key="link.id" class="pill link" @click="readSummary(link.lesson_summary_id)">
                    {{ link.lesson_date.slice(5) }} {{ relations[link.relation_type] }} {{ link.actual_hours ? link.actual_hours + 'h' : '' }}
                  </button>
                </div>
              </td>
              <td>{{ item.key_points.join('；') }}</td>
              <td>
                <select v-if="view.is_active && view.plan_status !== 'terminated' && itemKeys.get(item.seq)"
                  class="form-select status-select" :class="statusEdits[itemKeys.get(item.seq)!] ?? normalizeStatus(item.status)"
                  :value="statusEdits[itemKeys.get(item.seq)!] ?? normalizeStatus(item.status)"
                  :aria-label="`第 ${item.seq} 次课状态`" :disabled="savingStatuses" @change="editStatus(item, $event)">
                  <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
                </select>
                <span v-else class="pill" :class="normalizeStatus(item.status)">{{ statuses[normalizeStatus(item.status)] }}</span>
              </td>
              <td>{{ item.planned_sessions }} 次 · {{ item.planned_hours }} {{ plan.unit_label }}</td>
              <td>{{ item.remark }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <details><summary>调整记录 · {{ changes.length }}</summary><div v-for="a in changes" :key="a.id" class="change"><small>{{ a.adjusted_at.slice(0, 16).replace('T', ' ') }} · {{ a.operator }}</small><div><b>{{ a.from_version && a.from_version !== a.to_version ? 'v' + a.from_version + ' → ' : '' }}v{{ a.to_version }}</b>　{{ a.reason }}</div><p>{{ a.diff_summary }}</p></div></details>
    </template>
    <p v-else class="text-aux">{{ heads.length ? '暂无符合此状态的教学计划。' : '暂无教学计划。可上传课程表或粘贴原文。' }}</p>
  </div>

  <AppModal :open="!!note" title="课堂总结原文" width="620px" @close="note = ''"><p class="note">{{ note }}</p></AppModal>
  <AppModal :open="open" :title="mode === 'edit' ? '调整计划' : mode === 'replace' ? '重传更新此计划' : '新增教学计划'" width="980px" @close="!busy && (open = false)">
    <fieldset :disabled="busy" class="sheet">
      <template v-if="!draft">
        <div class="fields">
          <label>计划名称<input v-model.trim="importTitle" maxlength="500" placeholder="可使用原文标题" /></label>
          <label>学期 / 阶段<input v-model.trim="importTerm" maxlength="100" placeholder="选填，如 2027春" /></label>
          <label>科目<input v-model.trim="subject" class="form-input" :disabled="mode === 'replace'" /></label>
        </div>
        <FileDropzone accept=".docx,.xlsx,.pdf,.jpg,.jpeg,.png,.webp,.bmp" :disabled="busy" :max-mb="8" title="点击或拖拽上传教学计划" hint="DOCX、XLSX、PDF、JPG、PNG、WebP、BMP，单文件最多 8 MB" @select="file = $event[0]" />
        <div v-if="file">{{ file.name }} <AppButton size="sm" @click="file = undefined">移除文件</AppButton></div>
        <textarea v-model="raw" :disabled="!!file" class="form-input" rows="8" placeholder="或在这里粘贴教学计划原文" />
      </template>
      <template v-else>
        <div class="fields">
          <label>计划名称<input v-model.trim="draft.title" maxlength="500" /></label>
          <label>学期 / 阶段<input v-model.trim="draft.term" maxlength="100" placeholder="选填" /></label>
          <label>科目<input v-model.trim="draft.subject" :disabled="!!target" /></label>
          <label>年级<input v-model.trim="draft.grade" /></label>
          <label>教师<input v-model.trim="draft.teacher_name" /></label>
        </div>
        <div class="review-total">
          <strong>有效明细 {{ total(draft.items).sessions }} 次 · {{ total(draft.items).hours }} {{ draft.unit_label }}</strong>
          <span v-if="sessionsFor(draft.items, 'skipped')">已跳过 {{ sessionsFor(draft.items, 'skipped') }} 次</span>
          <small v-if="mode !== 'edit' && (draft.declared_total_sessions || draft.declared_total_hours)">原文声明 {{ draft.declared_total_sessions ?? '—' }} 次 / {{ draft.declared_total_hours ?? '—' }} {{ draft.unit_label }}，仅作参考</small>
        </div>
        <details v-if="draft.summary_blocks"><summary>复核文字规划</summary><label v-for="(label, k) in blocks" :key="k">{{ label }}<textarea v-model="draft.summary_blocks[k]" rows="3" /></label></details>
        <details v-if="target" open class="diff"><summary>与当前修订 v{{ target.version }} 的差异</summary><ul><li v-for="line in diffLines" :key="line">{{ line }}</li></ul></details>
        <div v-if="warningList.length" class="warn"><div v-for="w in warningList" :key="w.code + w.message"><b>{{ w.title }}</b>　{{ w.message }}</div></div>
        <details v-if="auditLogs.length" class="audit"><summary>解析记录（排查用）</summary><div v-for="log in auditLogs" :key="log">{{ log }}</div></details>
        <div v-if="draft.items.length" class="line">
          <AppButton size="sm" @click="selectPending">勾选全部待授课</AppButton>
          <AppButton size="sm" variant="danger" :disabled="!checkedRows.length" @click="removeRows(checkedRows)">批量删除选中课次<span v-if="checkedRows.length">（{{ checkedRows.length }}）</span></AppButton>
        </div>
        <div v-if="draft.items.length" class="review-table-scroll">
          <table class="review-table" aria-label="课次明细">
            <thead>
              <tr>
                <th scope="col">选择</th>
                <th scope="col">序号</th>
                <th scope="col">授课主题</th>
                <th scope="col">重点内容</th>
                <th scope="col">状态</th>
                <th scope="col">次数</th>
                <th scope="col">{{ draft.unit_label }}</th>
                <th scope="col">备注</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in draft.items" :key="item.seq">
                <td><input v-model="checkedRows" type="checkbox" :value="index" :aria-label="`选择第 ${index + 1} 次课`" /></td>
                <th scope="row">{{ index + 1 }}</th>
                <td>
                  <textarea v-model="item.topic" :aria-label="`第 ${index + 1} 次授课主题`" rows="2"
                    @input="item.normalized_chapters = []" />
                </td>
                <td>
                  <textarea :value="item.key_points.join('\n')" :aria-label="`第 ${index + 1} 次重点内容`"
                    placeholder="每行一项" rows="2" @change="updateKeyPoints(item, $event)" />
                </td>
                <td>
                  <select v-model="item.status" :aria-label="`第 ${index + 1} 次状态`">
                    <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
                  </select>
                </td>
                <td><input v-model.number="item.planned_sessions" :aria-label="`第 ${index + 1} 次的次数`" type="number" min="1" /></td>
                <td><input v-model.number="item.planned_hours" :aria-label="`第 ${index + 1} 次的${draft.unit_label}`" type="number" min="0.01" step="any" /></td>
                <td><textarea v-model="item.remark" :aria-label="`第 ${index + 1} 次备注`" rows="2" /></td>
                <td><AppButton size="sm" :aria-label="`移除第 ${index + 1} 次`" @click="removeRows([index])">移除</AppButton></td>
              </tr>
            </tbody>
          </table>
        </div>
        <AppButton @click="append">添加课次</AppButton><label v-if="target">调整原因<input v-model.trim="reason" maxlength="1000" placeholder="选填" /></label>
      </template>
    </fieldset>
    <template #footer><span v-if="error" role="alert" class="warn">{{ error }}</span><label v-if="warningList.length"><input v-model="ack" type="checkbox" /> 已核对业务提示</label><AppButton :disabled="busy" @click="open = false">取消</AppButton><AppButton v-if="!draft" variant="primary" :loading="busy" :disabled="!file && !raw.trim()" @click="extract">提取草稿</AppButton><AppButton v-else variant="primary" :loading="busy" :disabled="!!warningList.length && !ack" @click="save">{{ target ? '保存并发布修订' : '确认新增计划' }}</AppButton></template>
  </AppModal>
  <AppModal :open="!!action" :title="action === 'terminate' ? '中止并清理未授课' : '删除此计划'" width="540px" @close="!actionBusy && (action = undefined)">
    <div v-if="actionPlan" class="sheet">
      <strong>{{ actionPlan.plan.title }}</strong>
      <template v-if="action === 'terminate'">
        <ul class="impact-list">
          <li>即将保留 {{ removalCounts.completed }} 节已完成课次及其课堂关联</li>
          <li>即将删除 {{ removalCounts.pending }} 节待授课课次</li>
        </ul>
        <label v-if="removalCounts.skipped"><input v-model="removeSkipped" type="checkbox" /> 同时删除 {{ removalCounts.skipped }} 节已跳过课次</label>
        <label>中止原因<textarea v-model.trim="terminationReason" class="form-input" maxlength="1000" rows="3" placeholder="选填" /></label>
        <div class="line">
          <AppButton v-for="reasonOption in ['原老师离职/更换', '课程调整中止', '学生转班/停课']" :key="reasonOption" size="sm" @click="terminationReason = reasonOption">{{ reasonOption }}</AppButton>
        </div>
      </template>
      <template v-else-if="impact">
        <p>将永久删除整份计划及其 {{ impact.revisions }} 个修订。</p>
        <div v-if="riskyDeletion" class="warn">
          <ul class="impact-list">
            <li>包含 {{ impact.completed_items }} 项已完成课次（含历史修订）</li>
            <li>将解除 {{ impact.lesson_summaries }} 条课堂总结和 {{ impact.exam_alignments }} 份考情解读的计划引用，原总结与报告仍可查看</li>
          </ul>
          <p v-if="actionPlan.plan_status !== 'terminated'">如需保留已授课历史，建议使用「中止并清理未授课」。</p>
        </div>
        <label v-if="riskyDeletion"><input v-model="acknowledgeDeletion" type="checkbox" /> 我已确认上述影响，仍要删除整份计划</label>
        <AppButton v-if="riskyDeletion && actionPlan.plan_status !== 'terminated'" size="sm" @click="showAction('terminate', actionPlan)">改为中止计划</AppButton>
      </template>
      <p v-else-if="actionBusy">正在检查删除影响…</p>
      <p v-if="actionError" role="alert" class="warn">{{ actionError }}</p>
    </div>
    <template #footer>
      <AppButton :disabled="actionBusy" @click="action = undefined">取消</AppButton>
      <AppButton variant="danger" :loading="actionBusy" :disabled="action === 'delete' && (!impact || (riskyDeletion && !acknowledgeDeletion))" @click="confirmAction">{{ action === 'terminate' ? '确认中止并清理' : '确认删除计划' }}</AppButton>
    </template>
  </AppModal>
</template>

<style scoped>
.sheet { display: grid; gap: 12px; min-width: 0; font-size: 14px; line-height: 1.65; border: 0; padding: 0; margin: 0; }
.sheet > * { min-width: 0; }
.line, .fields { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.plans-toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px; }
.plan-cards-wrap { position: relative; min-width: 0; max-width: 100%; }
.plan-cards { display: flex; width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; gap: 10px; overflow-x: auto; padding: 1px 2px 8px; overscroll-behavior-inline: contain; scroll-snap-type: x proximity; scrollbar-width: thin; }
.plan-card { flex: 0 0 240px; min-width: 220px; height: 112px; box-sizing: border-box; display: grid; align-content: start; gap: 7px; padding: 12px 14px; border: 1px solid var(--color-border); border-radius: 9px; background: var(--color-surface); text-align: left; color: inherit; font: inherit; cursor: pointer; scroll-snap-align: start; }
.plan-card:hover { border-color: var(--color-primary, #2563eb); background: #f5f9ff; }
.plan-card[aria-pressed="true"] { border-color: var(--color-primary, #2563eb); background: #eff6ff; box-shadow: inset 0 0 0 1px var(--color-primary, #2563eb); }
.plan-card:focus-visible { outline: 2px solid var(--color-primary, #2563eb); outline-offset: 2px; }
.plan-card-title { display: flex; align-items: center; justify-content: space-between; min-width: 0; gap: 8px; }
.plan-card-title strong, .plan-card > small { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.plan-card .pill { flex-shrink: 0; }
.plan-scroll-button { position: absolute; z-index: 1; top: 50%; display: grid; width: 32px; height: 32px; place-items: center; transform: translateY(-65%); border: 1px solid var(--color-border); border-radius: 50%; background: var(--color-surface); color: var(--color-primary, #2563eb); box-shadow: 0 2px 8px #1d27341c; cursor: pointer; }
.plan-scroll-left { left: 5px; }
.plan-scroll-right { right: 5px; }
.plan-card small, .plan-card > span:last-child { color: var(--color-text-secondary, #596273); font-size: 13px; }
.plan-active { color: #086649; background: #dcf8eb; }
.plan-completed { color: #596273; background: #eef1f5; }
.plan-terminated, .termination-note { color: #874119; background: #fff0df; }
.termination-note { padding: 8px 12px; border-radius: 6px; margin: 0; overflow-wrap: anywhere; }
.more-actions { position: relative; border: 0; padding: 0; }
.more-actions summary { padding: 4px 9px; border: 1px solid var(--color-border); border-radius: 6px; }
.more-menu { position: absolute; z-index: 2; top: calc(100% + 4px); inset-inline-end: 0; min-width: max-content; display: grid; padding: 4px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface); box-shadow: 0 4px 15px #1d27341c; }
.more-menu button { border: 0; background: transparent; color: inherit; padding: 6px 10px; text-align: left; cursor: pointer; font: inherit; }
.more-menu button:hover, .more-menu button:focus-visible { background: var(--color-border-subtle); }
.more-menu .danger-text { color: #a62e24; }
.revisions { border-block: 1px solid var(--color-border-subtle); padding: 8px 0; }
.impact-list { margin: 0; padding-inline-start: 22px; }
.compact { width: auto; }
.fields label { flex: 1 1 90px; }
.fields label:nth-child(2) { flex-grow: 2; }
fieldset input:not([type="checkbox"]), fieldset textarea, fieldset select { display: block; width: 100%; padding: 7px; border: 1px solid var(--color-border); border-radius: 7px; background: var(--color-surface); color: inherit; font: inherit; }
progress { width: 100%; height: 9px; accent-color: var(--color-primary, #2563eb); }
summary, .link { cursor: pointer; }
summary { font-weight: 600; padding: 6px 0; }
details { border-top: 1px solid var(--color-border-subtle); padding: 6px 0; }
.pill { font-size: 12px; border-radius: 6px; padding: 2px 7px; background: #eff4fb; color: #365078; border: none; }
.pending { color: #596273; background: #eef1f5; }
.completed { color: #086649; background: #dcf8eb; }
.skipped { color: #7b8492; opacity: .68; }
.skipped strong { text-decoration: line-through; }
.link { color: #164fa8; background: #deedff; }
.change { border-left: 2px solid #abc6ef; padding: 6px 14px; margin-left: 6px; }
.warn { background: #fff3cd; color: #814900; padding: 10px; border-radius: 8px; }
.note, .change p { white-space: pre-wrap; overflow-wrap: anywhere; }
.status-filter { display: flex; gap: 6px; flex-wrap: wrap; }
.status-filter button { border: 1px solid var(--color-border); background: var(--color-surface); color: inherit; border-radius: 999px; padding: 4px 10px; cursor: pointer; }
.status-filter button.active { border-color: var(--color-primary, #2563eb); color: var(--color-primary, #2563eb); }
.review-total { display: grid; gap: 3px; background: #f7f9fc; border-radius: 8px; padding: 10px; }
.review-total small { color: #6d7582; }
.diff ul { margin: 4px 0; padding-left: 20px; }
.audit { color: #6d7582; font-size: 12px; }
.review-table-scroll { overflow-x: auto; }
.review-table, .plan-items-table { width: 100%; border-collapse: collapse; }
.review-table { min-width: 820px; }
.plan-items-table { min-width: 620px; }
.review-table :is(th, td), .plan-items-table :is(th, td) { padding: 6px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--color-border-subtle); }
.review-table thead, .plan-items-table thead { background: var(--color-border-subtle); white-space: nowrap; }
.review-table tbody th, .plan-items-table tbody th { text-align: center; font-variant-numeric: tabular-nums; }
.plan-items-table td:nth-child(4), .plan-items-table td:nth-child(5) { white-space: nowrap; }
.status-select { min-width: 88px; font-size: 13px; }
.status-actions { position: sticky; top: 0; z-index: 1; padding: 6px 0; background: var(--color-surface); }
.review-table td:nth-child(3) { width: 22%; }
.review-table td:nth-child(4) { width: 30%; }
.review-table td:nth-child(5) { min-width: 94px; }
.review-table td:nth-child(6), .review-table td:nth-child(7) { width: 72px; }
.review-table textarea { resize: vertical; }
</style>
