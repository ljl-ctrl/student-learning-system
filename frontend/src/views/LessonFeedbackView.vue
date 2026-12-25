<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Edit3,
  FileText,
  MessageSquareText,
  Mic,
  RefreshCw,
  Sparkles,
  UserX,
  X,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { ApiError, api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type {
  InternalEvidence,
  Lesson,
  Receipt,
  RosterPerson,
} from '@/types/api'
import {
  copyTextSafely,
  createEmptyEvidence,
  formatDateTime,
  generateIdempotencyKey,
  validateDualFeedback,
} from '@/utils/feedback'
import {
  ATTENDANCE_LABEL,
  FEEDBACK_STATUS_LABEL,
} from '@/utils/labels'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const lessonId = computed(() => String(route.params.lessonId || ''))
const studentId = computed(() => String(route.params.studentId || ''))

const lesson = ref<Lesson | null>(null)
const loading = ref(true)
const loadError = ref<string | null>(null)
const permissionDenied = ref(false)

// 保留公共讲授内容折叠状态与补充内容，方便同课次连续切换学员
const publicContentExpanded = ref(false)
const publicContentNote = ref('')

// 当前编辑态（绝不写入 localStorage/sessionStorage）
const rawNote = ref('')
const evidence = ref<InternalEvidence>(createEmptyEvidence())
const parentWechatFinal = ref('')
const step2Visible = ref(false)
const manualMode = ref(false)
const parseMode = ref<'llm' | 'mock_fallback' | null>(null)
const parsing = ref(false)
const parseError = ref<string | null>(null)
const submitting = ref(false)
const submitError = ref<string | null>(null)
const conflictStale = ref(false)
const idempotencyKey = ref('')
const submittedReceipt = ref<Receipt | null>(null)
const copiedReceipt = ref(false)
const dirty = ref(false)
const lastSubmittedPayloadFingerprint = ref<string | null>(null)

const newRiskFlag = ref('')

// 未保存离开确认 Modal（严禁 window.confirm）
const leaveModalOpen = ref(false)
const pendingLeaveAction = ref<(() => void) | null>(null)
const allowNextLeave = ref(false)

const currentPerson = computed<RosterPerson | null>(() => {
  if (!lesson.value) return null
  return lesson.value.roster.find((p) => p.student_id === studentId.value) ?? null
})

const presentRoster = computed(() =>
  lesson.value ? lesson.value.roster.filter((p) => p.attendance === 'present') : [],
)

const submittedCount = computed(
  () => presentRoster.value.filter((p) => p.feedback_status === 'submitted').length,
)

const totalPresentCount = computed(() => presentRoster.value.length)

const nextPendingPerson = computed<RosterPerson | null>(() => {
  if (!lesson.value) return null
  const currentIdx = lesson.value.roster.findIndex((p) => p.student_id === studentId.value)
  const ordered = [
    ...lesson.value.roster.slice(Math.max(0, currentIdx + 1)),
    ...lesson.value.roster.slice(0, Math.max(0, currentIdx)),
  ]
  return ordered.find((p) => p.attendance === 'present' && p.feedback_status === 'pending') ?? null
})

const activeReceipt = computed<Receipt | null>(() => {
  if (submittedReceipt.value) return submittedReceipt.value
  return currentPerson.value?.receipt ?? null
})

const isAbsent = computed(() => currentPerson.value?.attendance === 'absent')
const isSubmitted = computed(() => activeReceipt.value !== null)
const hasPendingNext = computed(() => nextPendingPerson.value !== null)

const progressText = computed(() => {
  if (!totalPresentCount.value) return ''
  const afterSave = Math.min(
    totalPresentCount.value,
    submittedCount.value + (isSubmitted.value ? 0 : 1),
  )
  return `${afterSave}/${totalPresentCount.value}`
})

const primarySubmitLabel = computed(() => {
  if (hasPendingNext.value) {
    return `保存并切到下一位（${progressText.value}）`
  }
  return '确认提交并查看回执'
})

function resetEditorForCurrentStudent() {
  rawNote.value = ''
  evidence.value = createEmptyEvidence()
  parentWechatFinal.value = ''
  step2Visible.value = false
  manualMode.value = false
  parseMode.value = null
  parseError.value = null
  submitError.value = null
  conflictStale.value = false
  submittedReceipt.value = null
  copiedReceipt.value = false
  dirty.value = false
  newRiskFlag.value = ''
  lastSubmittedPayloadFingerprint.value = null
  idempotencyKey.value = generateIdempotencyKey(lessonId.value, studentId.value)
}

function clearSensitiveContent() {
  rawNote.value = ''
  evidence.value = createEmptyEvidence()
  parentWechatFinal.value = ''
  submittedReceipt.value = null
  dirty.value = false
}

async function loadLesson(forceLesson = true) {
  loading.value = true
  loadError.value = null
  permissionDenied.value = false
  try {
    if (!session.me) {
      await session.loadMe()
    }
    if (!session.canCreateFeedback) {
      permissionDenied.value = true
      clearSensitiveContent()
      return
    }
    const prevLessonId = lesson.value?.id
    const fetched = await appData.fetchLesson(lessonId.value, forceLesson)
    lesson.value = fetched
    if (prevLessonId !== fetched.id || !publicContentNote.value) {
      publicContentNote.value = fetched.topic
    }
    resetEditorForCurrentStudent()
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      permissionDenied.value = true
      clearSensitiveContent()
    } else {
      loadError.value = err instanceof Error ? err.message : '加载课次信息失败'
    }
  } finally {
    loading.value = false
  }
}

function markDirty() {
  if (!isSubmitted.value) {
    dirty.value = true
  }
}

function handleVoiceSlot() {
  toast.info('语音输入将在后续版本接入，当前请直接输入文字或粘贴课堂速记。', 3200)
}

async function handleAiParse() {
  if (parsing.value || isAbsent.value || isSubmitted.value) return
  if (!rawNote.value.trim()) {
    toast.warning('请先输入本节课的课堂记录')
    return
  }
  if (!lesson.value) return

  parsing.value = true
  parseError.value = null
  try {
    const res = await api.parseFeedback({
      lesson_id: lesson.value.id,
      student_id: studentId.value,
      subject: lesson.value.subject,
      raw_note: rawNote.value,
      public_content: publicContentNote.value.trim() || lesson.value.topic,
    })
    evidence.value = {
      classroom_performance: res.internal_evidence.classroom_performance,
      homework_assigned: res.internal_evidence.homework_assigned,
      next_lesson_todo: res.internal_evidence.next_lesson_todo,
      risk_flags: [...res.internal_evidence.risk_flags],
    }
    parentWechatFinal.value = res.parent_wechat_draft
    parseMode.value = res.mode
    manualMode.value = false
    step2Visible.value = true
    dirty.value = true

    toast.success('已生成草稿，请核对课堂记录与家长文案。', 2800)

    window.requestAnimationFrame(() => {
      document.getElementById('feedback-step-2')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      permissionDenied.value = true
      clearSensitiveContent()
      return
    }
    parseError.value = err instanceof Error ? err.message : '自动整理服务暂不可用'
    toast.danger('自动整理失败，可重试或一键切换纯手填模式')
  } finally {
    parsing.value = false
  }
}

function switchToManualMode() {
  manualMode.value = true
  parseError.value = null
  step2Visible.value = true
  dirty.value = true
  if (!parentWechatFinal.value.trim() && lesson.value) {
    parentWechatFinal.value = `家长您好！本节课学习了「${lesson.value.topic}」。请结合课后作业继续巩固，如有疑问欢迎随时沟通。`
  }
  toast.info('已切换为纯手填模式，可编辑课堂表现、作业与家长文案。')
  window.requestAnimationFrame(() => {
    document.getElementById('feedback-step-2')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

function addRiskFlag() {
  const text = newRiskFlag.value.trim()
  if (!text) return
  if (!evidence.value.risk_flags.includes(text)) {
    evidence.value.risk_flags.push(text)
    markDirty()
  }
  newRiskFlag.value = ''
}

function removeRiskFlag(idx: number) {
  evidence.value.risk_flags.splice(idx, 1)
  markDirty()
}

async function refreshLessonOnConflict() {
  conflictStale.value = false
  try {
    const fresh = await appData.fetchLesson(lessonId.value, true)
    lesson.value = fresh
    toast.success('已刷新最新课次信息，您的输入已保留。')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '刷新课次失败')
  }
}

async function handleSubmit() {
  if (submitting.value || isAbsent.value || isSubmitted.value || !lesson.value) return

  const validationMsg = validateDualFeedback(rawNote.value, parentWechatFinal.value)
  if (validationMsg) {
    submitError.value = validationMsg
    toast.warning(validationMsg)
    return
  }

  const nextToSwitch = nextPendingPerson.value
  const payload = {
    lesson_version: lesson.value.version,
    raw_note: rawNote.value,
    internal_evidence: {
      classroom_performance: evidence.value.classroom_performance.trim(),
      homework_assigned: evidence.value.homework_assigned.trim(),
      next_lesson_todo: evidence.value.next_lesson_todo.trim(),
      risk_flags: evidence.value.risk_flags.map((f) => f.trim()).filter(Boolean),
    },
    parent_wechat_final: parentWechatFinal.value.trim(),
  }

  // 若用户在失败后修改了内容，为避免后端报 KEY_REUSED（同一幂等键对应不同请求），仅在内容变更且曾被拒绝冲突时更新；否则严格复用同一幂等键。
  const fingerprint = JSON.stringify(payload)
  if (
    lastSubmittedPayloadFingerprint.value &&
    lastSubmittedPayloadFingerprint.value !== fingerprint
  ) {
    idempotencyKey.value = generateIdempotencyKey(lessonId.value, studentId.value)
  }
  lastSubmittedPayloadFingerprint.value = fingerprint

  submitting.value = true
  submitError.value = null
  conflictStale.value = false

  try {
    const receipt = await api.submitFeedback(
      lesson.value.id,
      studentId.value,
      idempotencyKey.value,
      payload,
    )
    dirty.value = false
    submittedReceipt.value = receipt
    appData.invalidateAfterFeedback(lesson.value.id, studentId.value)
    lesson.value = await appData.fetchLesson(lesson.value.id, true)
    toast.success(`已归档「${currentPerson.value?.name || studentId.value}」的课堂反馈`)

    if (nextToSwitch) {
      allowNextLeave.value = true
      await router.replace(
        `/lessons/${encodeURIComponent(lesson.value.id)}/feedback/${encodeURIComponent(nextToSwitch.student_id)}`,
      )
      toast.info(`已自动切至下一位待提交学员：${nextToSwitch.name}`, 2800)
    } else {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 403) {
        permissionDenied.value = true
        clearSensitiveContent()
        return
      }
      if (err.code === 'STALE' || err.status === 409) {
        conflictStale.value = true
        submitError.value = `${err.message}（当前输入已保留，请先刷新课次核对最新状态）`
        return
      }
      submitError.value = err.message
    } else {
      submitError.value = err instanceof Error ? err.message : '提交反馈失败'
    }
    toast.danger(submitError.value || '提交反馈失败')
  } finally {
    submitting.value = false
  }
}

async function copyParentOnly(text: string | null | undefined) {
  const cleaned = text?.trim()
  if (!cleaned) return
  const ok = await copyTextSafely(cleaned)
  if (ok) {
    copiedReceipt.value = true
    toast.success('已复制家长版文案（绝不包含内部留痕与风险标记）')
    window.setTimeout(() => {
      copiedReceipt.value = false
    }, 2200)
  } else {
    toast.warning('浏览器限制自动复制，请在家长版文案框内手动复制')
  }
}

function goToStudent(targetId: string) {
  if (targetId === studentId.value) return
  router.push(`/lessons/${encodeURIComponent(lessonId.value)}/feedback/${encodeURIComponent(targetId)}`)
}

function confirmLeaveModal() {
  leaveModalOpen.value = false
  const action = pendingLeaveAction.value
  pendingLeaveAction.value = null
  if (action) {
    allowNextLeave.value = true
    dirty.value = false
    action()
  }
}

function cancelLeaveModal() {
  leaveModalOpen.value = false
  pendingLeaveAction.value = null
}

function handleBeforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value && !isSubmitted.value && !isAbsent.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

function guardUnsavedNavigation(toFullPath: string): boolean {
  if (allowNextLeave.value) {
    allowNextLeave.value = false
    return true
  }
  if (dirty.value && !isSubmitted.value && !isAbsent.value && !permissionDenied.value) {
    pendingLeaveAction.value = () => {
      router.push(toFullPath)
    }
    leaveModalOpen.value = true
    return false
  }
  return true
}

onBeforeRouteLeave((to) => guardUnsavedNavigation(to.fullPath))
onBeforeRouteUpdate((to, from) => {
  if (to.fullPath === from.fullPath) return true
  return guardUnsavedNavigation(to.fullPath)
})

watch(
  () => `${lessonId.value}|${studentId.value}`,
  (nextKey, prevKey) => {
    if (nextKey === prevKey) return
    if (lesson.value && lesson.value.id === lessonId.value) {
      resetEditorForCurrentStudent()
    } else {
      loadLesson(true)
    }
  },
)

watch(
  () => session.roleVersion,
  () => {
    if (!session.canCreateFeedback) {
      permissionDenied.value = true
      leaveModalOpen.value = false
      pendingLeaveAction.value = null
      clearSensitiveContent()
      return
    }
    loadLesson(true)
  },
)

onMounted(() => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  loadLesson(true)
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
})
</script>

<template>
  <PageShell class="feedback-page" :class="{ 'has-sticky-bar': !isAbsent && !isSubmitted && !permissionDenied && lesson }">
    <!-- 顶部返回 -->
    <div class="top-nav-row">
      <button type="button" class="back-link" @click="router.push('/workbench')">
        <ArrowLeft :size="15" aria-hidden="true" />
        返回待办工作台
      </button>
      <div class="top-nav-right">
        <AppButton
          v-if="currentPerson"
          variant="ghost"
          size="sm"
          @click="router.push(`/students/${encodeURIComponent(currentPerson.student_id)}`)"
        >
          查看该生档案
        </AppButton>
        <AppButton v-if="lesson" variant="ghost" size="sm" @click="loadLesson(true)">
          <RefreshCw :size="14" aria-hidden="true" />
          刷新课次
        </AppButton>
      </div>
    </div>

    <!-- 无权限状态 -->
    <div v-if="permissionDenied" class="surface-card">
      <StatePanel
        mode="error"
        title="无权生成或提交课堂反馈"
        description="只有授课教师可以对到课学生生成 课堂总结草稿并提交课堂反馈。当前敏感内容已清空。"
        retry-label="返回待办工作台"
        @retry="router.push('/workbench')"
      />
    </div>

    <div v-else-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在加载课次与学员名单…" />
    </div>

    <div v-else-if="loadError" class="surface-card">
      <StatePanel
        mode="error"
        title="无法加载课次信息"
        :description="loadError"
        @retry="loadLesson(true)"
      />
    </div>

    <template v-else-if="lesson && currentPerson">
      <!-- 顶部课次信息 + 同课次学员切换条 -->
      <section class="surface-card lesson-header">
        <div class="lesson-header__main">
          <div class="lesson-header__title-row">
            <h1 class="page-title">{{ currentPerson.name }} · 课堂反馈</h1>
            <AppBadge tone="primary">{{ lesson.subject }}</AppBadge>
            <AppBadge :tone="currentPerson.attendance === 'present' ? 'success' : 'absent'">
              {{ ATTENDANCE_LABEL[currentPerson.attendance] }}
            </AppBadge>
            <AppBadge
              :tone="
                currentPerson.feedback_status === 'submitted'
                  ? 'success'
                  : currentPerson.feedback_status === 'not_required'
                    ? 'absent'
                    : 'warning'
              "
            >
              {{ FEEDBACK_STATUS_LABEL[currentPerson.feedback_status] }}
            </AppBadge>
          </div>

          <p class="text-aux lesson-header__meta">
            <span>课次：{{ lesson.id }}</span>
            <span>·</span>
            <span>授课老师：{{ lesson.teacher }}</span>
            <span>·</span>
            <span class="tabular-nums">{{ formatDateTime(lesson.occurred_at) }}</span>
            <span>·</span>
            <span class="tabular-nums">v{{ lesson.version }}</span>
          </p>
        </div>

        <!-- 同课次学员切换条 -->
        <div class="roster-bar" aria-label="同课次学员切换条">
          <span class="roster-bar__label text-caption">
            同课次学员（{{ submittedCount }}/{{ totalPresentCount }} 已提交）：
          </span>
          <div class="roster-pills">
            <button
              v-for="person in lesson.roster"
              :key="person.student_id"
              type="button"
              class="roster-pill"
              :class="{ 'is-active': person.student_id === studentId }"
              @click="goToStudent(person.student_id)"
            >
              <span
                class="status-dot"
                :class="`status-dot--${person.feedback_status}`"
                aria-hidden="true"
              />
              <span>{{ person.name }}</span>
              <span class="roster-pill__status">
                {{
                  person.attendance === 'absent'
                    ? '缺勤'
                    : person.feedback_status === 'submitted'
                      ? '已提交'
                      : '待提交'
                }}
              </span>
            </button>
          </div>
        </div>

        <!-- 可折叠公共讲授内容 -->
        <div class="public-box">
          <button
            type="button"
            class="public-box__toggle"
            :aria-expanded="publicContentExpanded"
            @click="publicContentExpanded = !publicContentExpanded"
          >
            <span class="public-box__title">
              <FileText :size="15" aria-hidden="true" />
              公共讲授内容：<strong>{{ lesson.topic }}</strong>
            </span>
            <span class="public-box__chevron">
              {{ publicContentExpanded ? '收起' : '展开详情' }}
              <ChevronUp v-if="publicContentExpanded" :size="15" aria-hidden="true" />
              <ChevronDown v-else :size="15" aria-hidden="true" />
            </span>
          </button>

          <div v-if="publicContentExpanded" class="public-box__body">
            <p class="text-caption">
              小班课切换学员时保留此公共内容，但不会复制任何学生的自评、教师观察或检测成绩。
            </p>
            <textarea
              v-model="publicContentNote"
              class="form-textarea public-textarea"
              placeholder="可补充本节公共讲授范围（将随 自动整理一并提交）"
            />
          </div>
        </div>
      </section>

      <!-- 缺勤拦截 -->
      <section v-if="isAbsent" class="surface-card absent-panel">
        <UserX :size="36" class="absent-icon" aria-hidden="true" />
        <h2 class="section-title">{{ currentPerson.name }} 本节课缺勤 / 请假</h2>
        <p class="text-aux prose-measure">
          根据学情记录规则，缺勤学生不可生成个人已学记录或发起 自动整理。请直接切换至其他已到课学员继续录入。
        </p>
        <div class="absent-actions">
          <AppButton
            v-if="nextPendingPerson"
            variant="primary"
            @click="goToStudent(nextPendingPerson.student_id)"
          >
            切换至 {{ nextPendingPerson.name }}（待提交）
            <ArrowRight :size="16" aria-hidden="true" />
          </AppButton>
          <AppButton variant="secondary" @click="router.push('/workbench')">
            返回待办工作台
          </AppButton>
        </div>
      </section>

      <!-- 状态：已提交回执（只读） -->
      <section v-else-if="isSubmitted && activeReceipt" class="receipt-view">
        <div class="surface-card receipt-banner">
          <div class="receipt-banner__left">
            <CheckCircle2 :size="24" class="receipt-ok-icon" aria-hidden="true" />
            <div>
              <h2 class="section-title">反馈已归档（只读回执）</h2>
              <p class="text-caption tabular-nums">
                回执编号：{{ activeReceipt.id }} · 提交时间：{{ formatDateTime(activeReceipt.created_at) }} · 版本 v{{ activeReceipt.revision }}
              </p>
            </div>
          </div>

          <div class="receipt-banner__actions">
            <AppButton
              v-if="nextPendingPerson"
              variant="primary"
              @click="goToStudent(nextPendingPerson.student_id)"
            >
              继续录入：{{ nextPendingPerson.name }}
              <ArrowRight :size="16" aria-hidden="true" />
            </AppButton>
            <AppButton v-else variant="primary" @click="router.push('/workbench')">
              全部完成，返回工作台
            </AppButton>
          </div>
        </div>

        <div class="dual-grid">
          <!-- 左：对内留痕只读 -->
          <section class="internal-surface dual-panel">
            <div class="dual-panel__head">
              <div class="dual-panel__title">
                <h3 class="section-title">老师原始记录与结构化证据</h3>
              </div>
            </div>

            <div class="receipt-block">
              <span class="text-caption">raw_note 原文</span>
              <p class="receipt-text prose-measure">{{ activeReceipt.raw_note || activeReceipt.raw }}</p>
            </div>

            <template v-if="activeReceipt.internal_evidence">
              <div
                v-if="activeReceipt.internal_evidence.risk_flags.length > 0"
                class="receipt-risks"
              >
                <span class="text-caption">风险标记</span>
                <div
                  v-for="(flag, idx) in activeReceipt.internal_evidence.risk_flags"
                  :key="idx"
                  class="risk-chip"
                >
                  <AlertTriangle :size="13" aria-hidden="true" />
                  <span>{{ flag }}</span>
                </div>
              </div>

              <dl class="receipt-kv">
                <dt>课堂表现</dt>
                <dd>{{ activeReceipt.internal_evidence.classroom_performance || '—' }}</dd>
                <dt>课后作业</dt>
                <dd>{{ activeReceipt.internal_evidence.homework_assigned || '—' }}</dd>
                <dt>下节待办</dt>
                <dd>{{ activeReceipt.internal_evidence.next_lesson_todo || '—' }}</dd>
              </dl>
            </template>
          </section>

          <!-- 右：对外家长微信版只读 + 一键复制 -->
          <section class="parent-surface dual-panel">
            <div class="dual-panel__head">
              <div class="dual-panel__title">
                <MessageSquareText :size="15" aria-hidden="true" />
                <h3 class="section-title">家长微信版文案</h3>
              </div>
              <AppBadge tone="parent">发给家长</AppBadge>
            </div>

            <div class="parent-message-box prose-measure">
              {{ activeReceipt.parent_wechat_final || '（旧格式提交，暂无独立家长版文案）' }}
            </div>

            <div class="parent-actions">
              <AppButton
                v-if="activeReceipt.parent_wechat_final"
                variant="primary"
                size="lg"
                @click="copyParentOnly(activeReceipt.parent_wechat_final)"
              >
                <Check v-if="copiedReceipt" :size="16" aria-hidden="true" />
                <Copy v-else :size="16" aria-hidden="true" />
                {{ copiedReceipt ? '已复制家长版' : '一键复制家长版' }}
              </AppButton>
              <span class="text-caption">仅复制确认后的家长版内容，严禁带出内部备注与风险标记。</span>
            </div>
          </section>
        </div>
      </section>

      <!-- 待提交：三步闭环 -->
      <template v-else>
        <!-- ① 自由输入区 -->
        <section class="surface-card step-card">
          <div class="step-card__head">
            <div class="step-title-wrap">
              <span class="step-num">1</span>
              <h2 class="section-title">自由输入课堂总结</h2>
            </div>
            <AppButton variant="ghost" size="sm" @click="switchToManualMode">
              <Edit3 :size="14" aria-hidden="true" />
              手动填写
            </AppButton>
          </div>

          <div class="raw-input-wrap">
            <textarea
              v-model="rawNote"
              class="form-textarea raw-textarea"
              placeholder="例如：今天练习一次函数应用题。课堂表现：能独立列式，审题时偶尔漏看条件。作业：完成两道应用题。下次课复习审题方法。"
              aria-label="老师课堂原始总结"
              maxlength="4000"
              @input="markDirty"
            />
            <div class="raw-input-toolbar">
              <button
                type="button"
                class="voice-btn"
                title="语音输入（后续版本接入）"
                aria-label="语音输入（预留入口）"
                @click="handleVoiceSlot"
              >
                <Mic :size="16" aria-hidden="true" />
                <span>语音输入</span>
              </button>
              <span class="text-caption tabular-nums">{{ rawNote.length }} / 4000</span>
            </div>
          </div>

          <div class="step-1-actions">
            <AppButton
              variant="primary"
              size="lg"
              :loading="parsing"
              @click="handleAiParse"
            >
              <Sparkles :size="16" aria-hidden="true" />
              {{ parsing ? '正在整理课堂记录…' : '生成课堂总结与家长文案' }}
            </AppButton>
            <span class="text-caption">
              解析仅生成待确认草稿，不会自动写入学生档案或发送给家长。
            </span>
          </div>

          <!-- 解析报错：重试 + 一键切手填 -->
          <div v-if="parseError" class="inline-alert inline-alert--danger" role="alert">
            <AlertTriangle :size="16" aria-hidden="true" />
            <div class="inline-alert__content">
              <strong>自动整理未成功：</strong>{{ parseError }}
            </div>
            <div class="inline-alert__actions">
              <AppButton variant="secondary" size="sm" @click="handleAiParse">重试解析</AppButton>
              <AppButton variant="primary" size="sm" @click="switchToManualMode">切换纯手填</AppButton>
            </div>
          </div>

        </section>

        <!-- ② 结果核对与微调区（左右双轨道 / 手机上下堆叠） -->
        <section v-if="step2Visible" id="feedback-step-2" class="dual-section">
          <div class="dual-section__title-row">
            <div class="step-title-wrap">
              <span class="step-num">2</span>
              <h2 class="section-title">核对课堂总结与家长文案</h2>
            </div>
            <AppBadge v-if="manualMode" tone="neutral">纯手填模式</AppBadge>
            <AppBadge v-else-if="parseMode === 'llm'" tone="primary">课堂总结草稿 · 待老师确认</AppBadge>
            <AppBadge v-else-if="parseMode === 'mock_fallback'" tone="warning">课堂总结草稿 · 待老师确认</AppBadge>
          </div>

          <div class="dual-grid">
            <!-- 左：对内结构化证据卡 -->
            <div class="internal-surface dual-panel">
              <div class="dual-panel__head">
                <div class="dual-panel__title">
                  <h3 class="section-title">结构化课堂证据</h3>
                </div>
              </div>

              <div class="evidence-fields">
                <div class="field-item">
                  <label class="field-label">课堂表现</label>
                  <input
                    v-model="evidence.classroom_performance"
                    type="text"
                    class="form-input"
                    placeholder="如：能跟上例题讲解，笔记完整"
                    maxlength="500"
                    @input="markDirty"
                  />
                </div>
                <div class="field-item">
                  <label class="field-label">课后作业</label>
                  <input
                    v-model="evidence.homework_assigned"
                    type="text"
                    class="form-input"
                    placeholder="如：完成应用题两道"
                    maxlength="500"
                    @input="markDirty"
                  />
                </div>
                <div class="field-item">
                  <label class="field-label">下节待办</label>
                  <input
                    v-model="evidence.next_lesson_todo"
                    type="text"
                    class="form-input"
                    placeholder="如：先做两道变式复测"
                    maxlength="500"
                    @input="markDirty"
                  />
                </div>

                <!-- 风险标记 -->
                <div class="field-item">
                  <label class="field-label">风险标记</label>
                  <div v-if="evidence.risk_flags.length > 0" class="risk-edit-list">
                    <span
                      v-for="(flag, idx) in evidence.risk_flags"
                      :key="`${flag}-${idx}`"
                      class="risk-chip"
                    >
                      <AlertTriangle :size="12" aria-hidden="true" />
                      <span>{{ flag }}</span>
                      <button
                        type="button"
                        class="risk-chip__del"
                        aria-label="删除风险标记"
                        @click="removeRiskFlag(idx)"
                      >
                        <X :size="12" aria-hidden="true" />
                      </button>
                    </span>
                  </div>
                  <div class="add-risk-row">
                    <input
                      v-model="newRiskFlag"
                      type="text"
                      class="form-input"
                      placeholder="新增风险标记，例如：需跟进作业完成情况"
                      maxlength="200"
                      @keydown.enter.prevent="addRiskFlag"
                    />
                    <AppButton variant="secondary" @click="addRiskFlag">添加标记</AppButton>
                  </div>
                </div>
              </div>
            </div>

            <!-- 右：对外家长微信版文案 -->
            <div class="parent-surface dual-panel parent-sticky">
              <div class="dual-panel__head">
                <div class="dual-panel__title">
                  <MessageSquareText :size="15" aria-hidden="true" />
                  <h3 class="section-title">家长微信版文案</h3>
                </div>
                <AppBadge tone="parent">发给家长</AppBadge>
              </div>

              <p class="text-caption parent-safety-note">
                请核对语气与事实准确度。此处文案将展示在回执「一键复制家长版」中，请勿带入风险标记或敏感评价。
              </p>

              <textarea
                v-model="parentWechatFinal"
                class="form-textarea parent-textarea"
                placeholder="家长您好！本节课学习了……"
                aria-label="发给家长的微信版文案"
                maxlength="2000"
                @input="markDirty"
              />

              <div class="parent-footer-row">
                <span class="text-caption tabular-nums">{{ parentWechatFinal.length }} / 2000</span>
                <AppButton
                  variant="ghost"
                  size="sm"
                  :disabled="!parentWechatFinal.trim()"
                  @click="copyParentOnly(parentWechatFinal)"
                >
                  <Copy :size="14" aria-hidden="true" />
                  预复制家长草稿
                </AppButton>
              </div>
            </div>
          </div>
        </section>

        <!-- ③ 确认提交区（桌面） -->
        <section v-if="step2Visible" class="surface-card submit-bar">
          <div v-if="submitError" class="inline-alert inline-alert--danger submit-alert" role="alert">
            <AlertTriangle :size="16" aria-hidden="true" />
            <div class="inline-alert__content">{{ submitError }}</div>
            <AppButton v-if="conflictStale" variant="secondary" size="sm" @click="refreshLessonOnConflict">
              刷新课次状态
            </AppButton>
          </div>

          <div class="submit-bar__inner">
            <div class="submit-bar__meta">
              <div class="step-title-wrap">
                <span class="step-num">3</span>
                <span class="text-aux">
                  <span v-if="hasPendingNext">保存后将自动切换至下一位待提交学员（{{ nextPendingPerson?.name }}）</span>
                  <span v-else>本课次全部到课学员将完成反馈</span>
                </span>
              </div>
            </div>

            <div class="submit-bar__actions">
              <AppButton
                variant="primary"
                size="lg"
                :loading="submitting"
                @click="handleSubmit"
              >
                <CheckCircle2 :size="17" aria-hidden="true" />
                {{ submitting ? '正在归档…' : primarySubmitLabel }}
              </AppButton>
            </div>
          </div>
        </section>

        <!-- 手机吸底主操作栏 (<1024px) -->
        <div class="mobile-sticky-bar">
          <AppButton
            v-if="!step2Visible"
            variant="primary"
            size="lg"
            block
            :loading="parsing"
            @click="handleAiParse"
          >
            <Sparkles :size="16" aria-hidden="true" />
            {{ parsing ? '正在整理课堂记录…' : '生成课堂总结与家长文案' }}
          </AppButton>
          <AppButton
            v-else
            variant="primary"
            size="lg"
            block
            :loading="submitting"
            @click="handleSubmit"
          >
            <CheckCircle2 :size="17" aria-hidden="true" />
            {{ submitting ? '正在归档…' : primarySubmitLabel }}
          </AppButton>
        </div>
      </template>
    </template>

    <!-- 离开未提交页面确认 Modal（禁用 window.confirm） -->
    <AppModal
      :open="leaveModalOpen"
      title="尚有未提交的课堂反馈"
      @close="cancelLeaveModal"
    >
      <p>当前输入与核对内容尚未归档提交。离开页面将丢失本次草稿（系统不会将学生原文长期缓存到本地）。确定离开吗？</p>
      <template #footer>
        <AppButton variant="secondary" @click="cancelLeaveModal">继续编辑</AppButton>
        <AppButton variant="danger" @click="confirmLeaveModal">放弃并离开</AppButton>
      </template>
    </AppModal>
  </PageShell>
</template>

<style src="@/styles/modules/lesson-feedback.css" scoped></style>
