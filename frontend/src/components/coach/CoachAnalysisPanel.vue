<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { BookmarkPlus, BookOpen, ChevronDown, ChevronUp, FileAudio, Send, Square, Upload } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import CoachMarkdown from './CoachMarkdown.vue'
import type {
  CoachHint,
  CoachKbRef,
  CoachMessage,
  CoachRecordKind,
  CoachStyle,
  CoachTargetMode,
} from '@/types/coach'

const props = defineProps<{
  subMode: 'consult' | 'record'
  style: CoachStyle
  styles: { key: CoachStyle; label: string }[]
  hints: CoachHint[]
  messages: CoachMessage[]
  streamingText: string
  streamingReasoning: string
  streamingKbRefs: CoachKbRef[]
  busy: boolean
  targetMode: CoachTargetMode
  canSaveFollowup: boolean
}>()

const emit = defineEmits<{
  'update:subMode': [value: 'consult' | 'record']
  'update:style': [value: CoachStyle]
  'send-consult': [content: string]
  'send-record': [payload: { transcript: string; kind: CoachRecordKind }]
  stop: []
  'open-kb-doc': [docId: string]
  'save-followup': [content: string]
}>()

const subTabs = [
  { key: 'consult' as const, label: '问诊分析' },
  { key: 'record' as const, label: '录音文字稿复盘' },
]

const inputText = ref('')
const recordKind = ref<CoachRecordKind>('meeting')
const transcript = ref('')
const fileInputRef = ref<HTMLInputElement | null>(null)
const listRef = ref<HTMLElement | null>(null)
const openKbMap = ref<Record<string, boolean>>({})

watch(
  () => [props.messages.length, props.streamingText],
  async () => {
    await nextTick()
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  },
)

function sendConsult() {
  const text = inputText.value.trim()
  if (!text || props.busy) return
  inputText.value = ''
  emit('send-consult', text)
}

function sendRecord() {
  const text = transcript.value.trim()
  if (text.length < 10 || props.busy) return
  emit('send-record', { transcript: text, kind: recordKind.value })
}

async function onPickFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  transcript.value = await file.text()
  ;(event.target as HTMLInputElement).value = ''
}

function toggleKb(id: string) {
  openKbMap.value[id] = !openKbMap.value[id]
}
</script>

<template>
  <section class="surface-card coach-panel">
    <header class="coach-panel__head">
      <AppTabs
        :model-value="subMode"
        :items="subTabs"
        variant="segmented"
        aria-label="分析诊断子模式"
        @update:model-value="emit('update:subMode', $event)"
      />
      <div class="style-picker">
        <span class="text-caption">教练风格</span>
        <select
          :value="props.style"
          class="form-select style-select"
          aria-label="教练风格"
          @change="emit('update:style', ($event.target as HTMLSelectElement).value as CoachStyle)"
        >
          <option v-for="s in styles" :key="s.key" :value="s.key">{{ s.label }}</option>
        </select>
      </div>
    </header>

    <div ref="listRef" class="msg-list">
      <div v-if="!messages.length && !busy" class="empty-guide">
        <template v-if="subMode === 'consult'">
          <div class="empty-guide__hero">
            <h3>把手上搞不定的单说给 Jonny 听</h3>
            <p class="text-aux">按「六层共识 + 天龙八步」定位卡点，给出可直接说出口的话术。点下方常见问题快速开始：</p>
          </div>
          <div class="hint-cards">
            <button
              v-for="h in hints"
              :key="h.t"
              type="button"
              class="hint-card"
              @click="inputText = h.q"
            >
              <strong>{{ h.t }}</strong>
              <span class="text-caption">{{ h.q }}</span>
            </button>
          </div>
        </template>
        <template v-else>
          <FileAudio :size="28" class="empty-guide__icon" aria-hidden="true" />
          <h3>粘贴外呼或谈单文字稿，做五章深度复盘</h3>
          <p class="text-aux">支持直接粘贴或导入 <code>.txt / .md / .srt / .vtt</code> 文稿，系统保留摘要上屏、全文直传模型复盘。</p>
        </template>
      </div>

      <article
        v-for="msg in messages"
        :key="msg.id"
        class="msg-row"
        :class="msg.role === 'user' ? 'msg-row--user' : 'msg-row--assistant'"
      >
        <div class="msg-bubble">
          <div class="msg-bubble__meta">
            <span class="msg-role">{{ msg.role === 'user' ? '课程顾问' : 'Jonny 教练' }}</span>
            <AppBadge v-if="msg.role === 'assistant' && msg.kb_refs?.length" tone="primary">
              引用 {{ msg.kb_refs.length }} 篇知识
            </AppBadge>
          </div>
          <p v-if="msg.role === 'user'" class="msg-user-text">{{ msg.content }}</p>
          <CoachMarkdown v-else :content="msg.content" />

          <div v-if="msg.role === 'assistant'" class="msg-foot">
            <button
              v-if="msg.kb_refs?.length"
              type="button"
              class="kb-ref-toggle"
              @click="toggleKb(msg.id)"
            >
              <BookOpen :size="13" aria-hidden="true" />
              参考来源
              <ChevronUp v-if="openKbMap[msg.id]" :size="13" aria-hidden="true" />
              <ChevronDown v-else :size="13" aria-hidden="true" />
            </button>
            <AppButton
              v-if="canSaveFollowup"
              size="sm"
              variant="soft"
              @click="emit('save-followup', msg.content)"
            >
              <BookmarkPlus :size="13" aria-hidden="true" />
              保存到学生跟进记录
            </AppButton>
          </div>

          <div v-if="openKbMap[msg.id] && msg.kb_refs?.length" class="kb-ref-list">
            <button
              v-for="ref in msg.kb_refs"
              :key="ref.id"
              type="button"
              class="kb-ref-chip"
              @click="emit('open-kb-doc', ref.id)"
            >
              <strong>[{{ ref.id }}] {{ ref.title }}</strong>
              <span class="text-caption">{{ ref.excerpt }}</span>
            </button>
          </div>
        </div>
      </article>

      <article v-if="busy" class="msg-row msg-row--assistant">
        <div class="msg-bubble msg-bubble--stream">
          <div class="msg-bubble__meta">
            <span class="msg-role">Jonny 教练 · 输出中…</span>
            <AppBadge v-if="streamingKbRefs.length" tone="primary">已检索 {{ streamingKbRefs.length }} 篇切片</AppBadge>
          </div>
          <p v-if="streamingReasoning && !streamingText" class="stream-reasoning text-caption">
            思考中：{{ streamingReasoning.slice(-260) }}
          </p>
          <CoachMarkdown v-if="streamingText" :content="streamingText" />
          <p v-else-if="!streamingReasoning" class="text-caption">正在连接大模型生成回复…</p>
        </div>
      </article>
    </div>

    <footer class="composer">
      <template v-if="subMode === 'consult'">
        <div v-if="messages.length" class="hint-bar">
          <button v-for="h in hints" :key="h.t" type="button" class="mini-hint" @click="inputText = h.q">
            {{ h.t }}
          </button>
        </div>
        <div class="composer-box">
          <textarea
            v-model="inputText"
            class="composer-input"
            rows="3"
            :placeholder="targetMode === 'real' ? '输入这单当前的沟通进展、家长原话或卡点…（Enter 发送，Shift+Enter 换行）' : '描述你要诊断的谈单难题…（Enter 发送，Shift+Enter 换行）'"
            :disabled="busy"
            @keydown.enter.exact.prevent="sendConsult"
          />
          <div class="composer-box__bar">
            <span class="text-caption">Enter 发送 · Shift+Enter 换行</span>
            <AppButton v-if="busy" variant="danger" size="sm" @click="emit('stop')">
              <Square :size="13" aria-hidden="true" />
              停止
            </AppButton>
            <AppButton v-else variant="primary" size="sm" :disabled="!inputText.trim()" @click="sendConsult">
              <Send :size="13" aria-hidden="true" />
              发送
            </AppButton>
          </div>
        </div>
      </template>

      <template v-else>
        <div class="composer-box">
          <div class="record-controls">
            <select v-model="recordKind" class="form-select record-kind" aria-label="录音场景">
              <option value="meeting">谈单（面谈 / 深度咨询 · 六层全判）</option>
              <option value="outbound">外呼（电话邀约 · 判到④层 + 钩子）</option>
            </select>
            <input ref="fileInputRef" type="file" accept=".txt,.md,.markdown,.srt,.vtt,text/plain" hidden @change="onPickFile" />
            <AppButton size="sm" variant="secondary" @click="fileInputRef?.click()">
              <Upload :size="13" aria-hidden="true" />
              导入文稿
            </AppButton>
            <span class="text-caption tabular-nums">{{ transcript.length }} 字</span>
          </div>
          <textarea
            v-model="transcript"
            class="composer-input"
            rows="4"
            placeholder="粘贴通话或面谈文字稿（至少 10 字）…"
            :disabled="busy"
          />
          <div class="composer-box__bar">
            <span class="text-caption">摘要上屏显示 · 全文直传模型分析</span>
            <AppButton v-if="busy" variant="danger" size="sm" @click="emit('stop')">
              <Square :size="13" aria-hidden="true" />
              停止
            </AppButton>
            <AppButton v-else variant="primary" size="sm" :disabled="transcript.trim().length < 10" @click="sendRecord">
              <Send :size="13" aria-hidden="true" />
              开始复盘
            </AppButton>
          </div>
        </div>
      </template>
    </footer>
  </section>
</template>

<style src="@/styles/modules/coach-analysis.css" scoped></style>
