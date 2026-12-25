<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import {
  Award,
  BookmarkPlus,
  BookOpen,
  Play,
  Save,
  Send,
  Settings2,
  Sparkles,
  Square,
  Trash2,
  UserCheck,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import CoachMarkdown from './CoachMarkdown.vue'
import type {
  CoachCaseData,
  CoachEmotion,
  CoachKbRef,
  CoachMessage,
  CoachSavedCase,
  CoachViewState,
  CoachVirtualPreset,
} from '@/types/coach'

const props = defineProps<{
  presets: CoachVirtualPreset[]
  savedCases: CoachSavedCase[]
  caseData: Partial<CoachCaseData>
  viewState: CoachViewState
  messages: CoachMessage[]
  streamingText: string
  streamingKbRefs: CoachKbRef[]
  busy: boolean
  canSaveFollowup: boolean
  hasRealStudent: boolean
}>()

const emit = defineEmits<{
  'apply-case': [caseData: CoachCaseData, autoStart: boolean]
  'save-case': [name: string, caseData: CoachCaseData]
  'delete-case': [caseId: string]
  'use-real-student': []
  send: [content: string]
  summon: []
  resume: []
  review: []
  stop: []
  'open-kb-doc': [docId: string]
  'save-followup': [content: string]
}>()

const showSetup = ref(props.messages.length === 0)
const inputText = ref('')
const listRef = ref<HTMLElement | null>(null)
const caseName = ref('')

const form = reactive<CoachCaseData>({
  cs_stuName: '',
  cs_grade: '初二',
  cs_role: '妈妈',
  cs_parName: '',
  cs_parJob: '',
  cs_budget: '',
  cs_situation: '',
  cs_concern: '',
  cs_extra: '',
})

watch(
  () => props.caseData,
  (val) => {
    Object.assign(form, {
      cs_stuName: val?.cs_stuName || '',
      cs_grade: val?.cs_grade || '初二',
      cs_role: val?.cs_role || '妈妈',
      cs_parName: val?.cs_parName || '',
      cs_parJob: val?.cs_parJob || '',
      cs_budget: val?.cs_budget || '',
      cs_situation: val?.cs_situation || '',
      cs_concern: val?.cs_concern || '',
      cs_extra: val?.cs_extra || '',
    })
  },
  { immediate: true, deep: true },
)

watch(
  () => [props.messages.length, props.streamingText],
  async () => {
    await nextTick()
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  },
)

const emotionTrail = computed(() =>
  props.messages
    .map((m) => m.emotion?.label)
    .filter((label): label is CoachEmotion['label'] => Boolean(label)),
)

const latestEmotion = computed(() => emotionTrail.value[emotionTrail.value.length - 1] ?? null)

function emotionTone(label: CoachEmotion['label']) {
  if (label === '信任' || label === '感兴趣') return 'success'
  if (label === '犹豫' || label === '观望') return 'warning'
  return 'danger'
}

const formValid = computed(
  () =>
    form.cs_stuName.trim() &&
    form.cs_grade.trim() &&
    form.cs_parName.trim() &&
    form.cs_parJob.trim() &&
    form.cs_situation.trim() &&
    form.cs_concern.trim(),
)

function applyPreset(preset: CoachVirtualPreset) {
  Object.assign(form, preset.case)
  caseName.value = preset.label
}

function loadSavedCase(item: CoachSavedCase) {
  Object.assign(form, item.case)
  caseName.value = item.name
}

function startDrill() {
  if (!formValid.value) return
  showSetup.value = false
  emit('apply-case', { ...form }, true)
}

function saveCustomCase() {
  if (!formValid.value) return
  const name = caseName.value.trim() || `${form.cs_stuName}（${form.cs_grade}）${form.cs_role}`
  emit('save-case', name, { ...form })
}

function sendMsg() {
  const text = inputText.value.trim()
  if (!text || props.busy) return
  inputText.value = ''
  emit('send', text)
}

const GRADES = ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三']
const BUDGETS = [
  '价格敏感，会反复比价',
  '愿意投入，但要看到效果',
  '预算充足，主要担心时间与效果',
  '经济压力大，要分期或低价方案',
  '家里意见不统一，另一半管钱',
]
</script>

<template>
  <section class="surface-card drill-panel">
    <header class="drill-head">
      <div class="drill-head__left">
        <AppBadge :tone="viewState === 'coach' ? 'warning' : 'primary'">
          {{ viewState === 'coach' ? '教练点评视角' : '家长角色扮演中' }}
        </AppBadge>
        <span v-if="form.cs_stuName" class="text-aux">
          当前案例：<strong>{{ form.cs_stuName }}</strong>（{{ form.cs_grade }}）· {{ form.cs_parName || form.cs_role }}
        </span>
        <AppBadge v-if="latestEmotion" :tone="emotionTone(latestEmotion)">
          当前情绪：{{ latestEmotion }}
        </AppBadge>
      </div>
      <div class="drill-head__actions">
        <AppButton size="sm" variant="ghost" @click="showSetup = !showSetup">
          <Settings2 :size="14" aria-hidden="true" />
          {{ showSetup ? '收起案例设定' : '案例设定' }}
        </AppButton>
        <AppButton
          v-if="messages.length"
          size="sm"
          variant="soft"
          :disabled="busy"
          @click="emit('review')"
        >
          <Award :size="14" aria-hidden="true" />
          结束陪练 · 出评价
        </AppButton>
      </div>
    </header>

    <div v-if="showSetup" class="case-setup" :class="{ 'case-setup--full': !messages.length }">
      <div class="preset-section">
        <div class="preset-head">
          <strong class="text-aux">4 个开箱可用典型家长预设（一键填入后可自由修改）</strong>
          <AppButton v-if="hasRealStudent" size="sm" variant="secondary" @click="emit('use-real-student')">
            <UserCheck :size="14" aria-hidden="true" />
            从当前真实学生带入
          </AppButton>
        </div>
        <div class="preset-grid">
          <button
            v-for="preset in presets"
            :key="preset.id"
            type="button"
            class="preset-card"
            @click="applyPreset(preset)"
          >
            <strong>{{ preset.label }}</strong>
            <span class="text-caption">{{ preset.summary }}</span>
          </button>
        </div>
      </div>

      <div v-if="savedCases.length" class="saved-strip">
        <span class="text-caption">我保存的案例：</span>
        <div v-for="item in savedCases" :key="item.id" class="saved-chip">
          <button type="button" class="saved-chip__load" @click="loadSavedCase(item)">{{ item.name }}</button>
          <button type="button" class="saved-chip__del" title="删除案例" @click="emit('delete-case', item.id)">
            <Trash2 :size="12" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div class="case-form">
        <div class="form-grid-3">
          <label class="field"><span>学生姓名 *</span><input v-model="form.cs_stuName" class="form-input" placeholder="如 小雨" /></label>
          <label class="field">
            <span>年级 *</span>
            <select v-model="form.cs_grade" class="form-select">
              <option v-for="g in GRADES" :key="g" :value="g">{{ g }}</option>
            </select>
          </label>
          <label class="field">
            <span>家长身份</span>
            <select v-model="form.cs_role" class="form-select">
              <option value="妈妈">妈妈</option>
              <option value="爸爸">爸爸</option>
            </select>
          </label>
          <label class="field"><span>家长姓名 *</span><input v-model="form.cs_parName" class="form-input" placeholder="如 王女士" /></label>
          <label class="field"><span>家长职业 *</span><input v-model="form.cs_parJob" class="form-input" placeholder="如 会计 / 个体户" /></label>
          <label class="field">
            <span>预算态度</span>
            <select v-model="form.cs_budget" class="form-select">
              <option value="">— 选一个 —</option>
              <option v-for="b in BUDGETS" :key="b" :value="b">{{ b }}</option>
            </select>
          </label>
        </div>
        <label class="field">
          <span>学习情况描述 *</span>
          <textarea v-model="form.cs_situation" class="form-textarea" rows="2" placeholder="如：初二，数学平时七八十分，上课能听懂但一做题就错……" />
        </label>
        <label class="field">
          <span>家长主要顾虑 *</span>
          <textarea v-model="form.cs_concern" class="form-textarea" rows="2" placeholder="如：怕报了没效果，担心作业多没时间上……" />
        </label>
        <div class="case-foot">
          <input v-model="caseName" class="form-input case-name-input" placeholder="案例保存名称（选填）" />
          <div class="case-foot__btns">
            <AppButton size="md" variant="secondary" :disabled="!formValid" @click="saveCustomCase">
              <Save :size="14" aria-hidden="true" />
              保存案例
            </AppButton>
            <AppButton size="md" variant="primary" :disabled="!formValid || busy" @click="startDrill">
              <Play :size="14" aria-hidden="true" />
              开始陪练
            </AppButton>
          </div>
        </div>
      </div>
    </div>

    <div v-if="emotionTrail.length" class="emotion-trail">
      <span class="text-caption">情绪轨迹：</span>
      <template v-for="(em, idx) in emotionTrail" :key="idx">
        <span v-if="idx > 0" class="text-caption">→</span>
        <AppBadge :tone="emotionTone(em)">{{ em }}</AppBadge>
      </template>
    </div>

    <div v-if="!showSetup || messages.length || busy" ref="listRef" class="msg-list">
      <div v-if="!messages.length && !busy" class="empty-tip text-aux">
        选好上方预设或填写案例后点「开始陪练」，Jonny 会按人设扮演家长；中途随时点「召唤教练」获取即时指导，结束点「结束陪练 · 出评价」。
      </div>

      <article
        v-for="msg in messages"
        :key="msg.id"
        class="msg-row"
        :class="msg.role === 'user' ? 'msg-row--user' : 'msg-row--assistant'"
      >
        <div class="msg-bubble" :class="{ 'msg-bubble--coach': msg.role === 'assistant' && msg.view_state === 'coach' }">
          <div class="msg-bubble__meta">
            <span class="msg-role">
              {{ msg.role === 'user' ? '顾问' : msg.view_state === 'coach' ? 'Jonny 教练点评' : (form.cs_parName || form.cs_role || '家长') }}
            </span>
            <AppBadge v-if="msg.emotion" :tone="emotionTone(msg.emotion.label)">
              {{ msg.emotion.label }}
            </AppBadge>
          </div>
          <p v-if="msg.role === 'user'" class="msg-user-text">{{ msg.content }}</p>
          <CoachMarkdown v-else :content="msg.content" />
          <div v-if="msg.role === 'assistant' && (msg.kb_refs?.length || canSaveFollowup)" class="msg-foot">
            <div v-if="msg.kb_refs?.length" class="kb-chips">
              <button v-for="ref in msg.kb_refs" :key="ref.id" type="button" class="kb-chip" @click="emit('open-kb-doc', ref.id)">
                <BookOpen :size="12" aria-hidden="true" />
                {{ ref.id }}
              </button>
            </div>
            <AppButton v-if="canSaveFollowup" size="sm" variant="soft" @click="emit('save-followup', msg.content)">
              <BookmarkPlus :size="13" aria-hidden="true" />
              保存复盘/话术
            </AppButton>
          </div>
        </div>
      </article>

      <article v-if="busy" class="msg-row msg-row--assistant">
        <div class="msg-bubble">
          <div class="msg-bubble__meta">
            <span class="msg-role">{{ viewState === 'coach' ? 'Jonny 教练思考中…' : '家长回复中…' }}</span>
            <AppBadge v-if="streamingKbRefs.length" tone="primary">{{ streamingKbRefs.length }} 篇参考</AppBadge>
          </div>
          <CoachMarkdown v-if="streamingText" :content="streamingText" />
          <p v-else class="text-caption">正在生成…</p>
        </div>
      </article>
    </div>

    <footer v-if="messages.length || !showSetup" class="composer">
      <div class="composer-box">
        <textarea
          v-model="inputText"
          class="composer-input"
          rows="2"
          :placeholder="viewState === 'coach' ? '现在是教练点评视角，继续问教练或点「继续陪练」切回家长…' : '你现在扮演顾问，跟家长对话…（Enter 发送，Shift+Enter 换行）'"
          :disabled="busy"
          @keydown.enter.exact.prevent="sendMsg"
        />
        <div class="composer-box__bar">
          <div class="composer-box__left">
            <AppButton
              v-if="messages.length && viewState === 'train'"
              size="sm"
              variant="soft"
              :disabled="busy"
              @click="emit('summon')"
            >
              <Sparkles :size="13" aria-hidden="true" />
              召唤教练
            </AppButton>
            <AppButton
              v-else-if="viewState === 'coach'"
              size="sm"
              variant="secondary"
              :disabled="busy"
              @click="emit('resume')"
            >
              继续陪练
            </AppButton>
            <span class="text-caption">Enter 发送 · Shift+Enter 换行</span>
          </div>
          <AppButton v-if="busy" variant="danger" size="sm" @click="emit('stop')">
            <Square :size="13" aria-hidden="true" />
            停止
          </AppButton>
          <AppButton v-else variant="primary" size="sm" :disabled="!inputText.trim()" @click="sendMsg">
            <Send :size="13" aria-hidden="true" />
            发送
          </AppButton>
        </div>
      </div>
    </footer>
  </section>
</template>

<style src="@/styles/modules/coach-drill.css" scoped></style>
