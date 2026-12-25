<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronDown, ChevronUp, Copy, RefreshCw, Sparkles, Trash2 } from 'lucide-vue-next'
import AppButton from '@/components/ui/AppButton.vue'
import { renderConsultationAdvice } from '@/utils/consultationAdvice'
import { formatDateTime } from '@/utils/feedback'
import { formatAdviceScenario } from '@/utils/labels'

const props = withDefaults(defineProps<{
  adviceText?: string | null
  scenario?: string | null
  generatedAt?: string | null
  generating?: boolean
  deleting?: boolean
  note?: string
}>(), {
  adviceText: null,
  scenario: null,
  generatedAt: null,
  generating: false,
  deleting: false,
  note: '',
})

const emit = defineEmits<{
  generate: [note: string]
  delete: []
  'update:note': [value: string]
}>()

const isExpanded = ref(false)
const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | undefined

const maxBreakpoint = computed(() => {
  const text = props.adviceText || ''
  const match = text.match(/最大断点[\s*_`#]*[：:]\s*([^\n|]+)/)
  return match?.[1]?.replace(/[*`>#]/g, '').trim() || ''
})

const renderedAdviceHtml = computed(() => renderConsultationAdvice(props.adviceText || ''))

watch(() => props.generating, (running) => {
  if (running) isExpanded.value = true
})

watch(() => props.adviceText, (text) => {
  if (!text && !props.generating) isExpanded.value = false
})

function generate() {
  isExpanded.value = true
  emit('generate', props.note.trim())
}

async function handleAdviceClick(event: MouseEvent) {
  const target = event.target as HTMLElement
  const button = target.closest<HTMLButtonElement>('.advice-copy-button')
  if (!button) return
  event.preventDefault()
  event.stopPropagation()
  const value = button.dataset.copyText || ''
  try {
    await navigator.clipboard.writeText(value)
    copied.value = true
    if (copiedTimer) clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => { copied.value = false }, 1600)
  } catch {
    copied.value = false
  }
}

function toggleExpanded() {
  if (!props.adviceText && !props.generating) return
  if (!props.generating) isExpanded.value = !isExpanded.value
}

function stopPropagation(event: Event) {
  event.stopPropagation()
}

</script>

<template>
  <section class="surface-card consultation-advice" :class="{ 'is-expanded': isExpanded, 'is-generating': generating }">
    <div class="consultation-advice__bar" role="button" tabindex="0" :aria-expanded="isExpanded" @click="toggleExpanded" @keydown.enter.prevent="toggleExpanded">
      <div class="consultation-advice__identity">
        <Sparkles :size="17" aria-hidden="true" />
        <h2 class="section-title">AI 谈单建议</h2>
        <span v-if="scenario" class="advice-tag">{{ formatAdviceScenario(scenario) }}</span>
        <span v-if="generatedAt" class="advice-meta">生成于 {{ formatDateTime(generatedAt) }}</span>
        <span v-if="maxBreakpoint" class="advice-tag advice-tag--breakpoint">最大断点：{{ maxBreakpoint }}</span>
        <span v-if="generating" class="advice-live" role="status">正在生成</span>
      </div>
      <div class="consultation-advice__actions">
        <button v-if="adviceText" type="button" class="advice-expand-button" @click.stop="toggleExpanded">
          {{ isExpanded ? '收起建议' : '展开完整建议' }}
          <ChevronUp v-if="isExpanded" :size="15" aria-hidden="true" />
          <ChevronDown v-else :size="15" aria-hidden="true" />
        </button>
        <AppButton v-if="adviceText" size="sm" variant="ghost" :disabled="generating || deleting" title="重新生成" @click.stop="generate">
          <RefreshCw :size="15" aria-hidden="true" />
          <span class="sr-only">重新生成</span>
        </AppButton>
        <AppButton v-if="adviceText" size="sm" variant="danger" :disabled="generating" :loading="deleting" title="删除" @click.stop="emit('delete')">
          <Trash2 :size="15" aria-hidden="true" />
          <span class="sr-only">删除建议</span>
        </AppButton>
      </div>
    </div>

    <div v-if="!adviceText && !generating" class="consultation-advice__empty" @click="stopPropagation">
      <p class="text-aux">还没有生成谈单建议，可补充最新顾虑后生成。</p>
      <div class="consultation-advice__composer">
        <textarea :value="note" class="form-textarea" rows="1" placeholder="补充顾虑（可选）" @input="emit('update:note', ($event.target as HTMLTextAreaElement).value)" />
        <AppButton size="sm" variant="primary" :disabled="deleting" @click="generate">
          <Sparkles :size="14" aria-hidden="true" />生成 AI 谈单建议
        </AppButton>
      </div>
    </div>

    <div v-if="isExpanded" class="consultation-advice__body" @click="handleAdviceClick">
      <div v-if="generating" class="consultation-advice__loading" role="status">
        <RefreshCw :size="17" class="spin" aria-hidden="true" />正在生成谈单建议，请稍候…
      </div>
      <div v-else class="advice-report" v-html="renderedAdviceHtml" />
      <div class="consultation-advice__footer" @click="stopPropagation">
        <textarea :value="note" class="form-textarea" rows="2" placeholder="补充家长顾虑 / 调整重点（可选）" @input="emit('update:note', ($event.target as HTMLTextAreaElement).value)" />
        <AppButton size="sm" variant="primary" :loading="generating" :disabled="deleting" @click="generate">
          <Sparkles :size="14" aria-hidden="true" />重新生成谈单建议
        </AppButton>
      </div>
      <p v-if="copied" class="advice-copied" role="status"><Copy :size="14" aria-hidden="true" />已复制</p>
    </div>
  </section>
</template>

<style scoped>
.consultation-advice { overflow: hidden; gap: 0; border: 1px solid var(--color-border); }
.consultation-advice__bar { min-height: 60px; padding: 10px 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; cursor: pointer; }
.consultation-advice__identity, .consultation-advice__actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-width: 0; }
.consultation-advice__identity > svg { color: var(--color-primary); flex-shrink: 0; }
.consultation-advice__identity .section-title { margin: 0; }
.advice-tag { border-radius: 999px; padding: 3px 8px; background: var(--color-primary-soft); color: var(--color-primary); font-size: 12px; white-space: nowrap; }
.advice-tag--breakpoint { background: #fff7ed; color: #c2410c; }
.advice-meta { color: var(--color-text-tertiary); font-size: 12px; white-space: nowrap; }
.advice-live { color: var(--color-primary); font-size: 12px; font-weight: 600; }
.advice-expand-button { display: inline-flex; align-items: center; gap: 4px; border: 0; background: transparent; color: var(--color-primary); font-size: 13px; cursor: pointer; }
.consultation-advice__empty { border-top: 1px solid var(--color-border-subtle); padding: 12px 16px; display: flex; align-items: center; gap: 16px; justify-content: space-between; }
.consultation-advice__empty p { margin: 0; }
.consultation-advice__composer { display: flex; align-items: center; gap: 8px; min-width: min(520px, 100%); }
.consultation-advice__composer .form-textarea { min-height: 36px; resize: vertical; }
.consultation-advice__body { border-top: 1px solid var(--color-border-subtle); padding: 20px 24px 16px; background: #fff; }
.advice-report { color: var(--color-text-primary); line-height: 1.7; font-size: 14px; overflow-wrap: anywhere; }
.advice-report :deep(h1), .advice-report :deep(h2), .advice-report :deep(h3) { color: var(--color-text-primary); line-height: 1.35; margin: 0 0 10px; }
.advice-report :deep(.advice-section) { margin: 0 0 20px; padding: 16px 18px; border: 1px solid var(--color-border-subtle); border-radius: 10px; background: #fff; }
.advice-report :deep(.advice-section__body > :last-child) { margin-bottom: 0; }
.advice-report :deep(.advice-summary-card) { margin: 0 0 18px; padding: 14px 18px; border-left: 4px solid var(--color-primary); background: #eff6ff; color: #1e3a5f; border-radius: 8px; }
.advice-report :deep(.advice-table-wrap) { overflow-x: auto; margin: 10px 0; }
.advice-report :deep(.advice-table) { width: 100%; min-width: 640px; border-collapse: separate; border-spacing: 0; border: 1px solid var(--color-border); border-radius: 8px; overflow: hidden; }
.advice-report :deep(.advice-table th) { background: #f1f5f9; font-weight: 600; text-align: left; }
.advice-report :deep(.advice-table th), .advice-report :deep(.advice-table td) { padding: 10px 12px; border-bottom: 1px solid var(--color-border-subtle); vertical-align: top; }
.advice-report :deep(.advice-table tr:last-child td) { border-bottom: 0; }
.advice-report :deep(.advice-status) { display: inline-flex; padding: 2px 7px; border-radius: 999px; font-size: 12px; line-height: 1.4; white-space: nowrap; }
.advice-report :deep(.advice-status--done) { color: #166534; background: #dcfce7; }
.advice-report :deep(.advice-status--uncertain) { color: #92400e; background: #fef3c7; }
.advice-report :deep(.advice-status--pending) { color: #991b1b; background: #fee2e2; }
.advice-report :deep(.advice-step-list) { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; padding-left: 0; list-style: none; counter-reset: advice-step; }
.advice-report :deep(.advice-step-list > li) { counter-increment: advice-step; padding: 12px 14px 12px 42px; position: relative; border: 1px solid var(--color-border-subtle); border-radius: 8px; background: #f8fafc; }
.advice-report :deep(.advice-step-list > li::before) { content: counter(advice-step); position: absolute; left: 14px; top: 12px; width: 20px; height: 20px; display: grid; place-items: center; border-radius: 50%; background: var(--color-primary); color: #fff; font-size: 12px; font-weight: 600; }
.advice-report :deep(.advice-objection-grid) { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; padding-left: 0; list-style: none; }
.advice-report :deep(.advice-objection-grid > li) { padding: 12px; border: 1px solid var(--color-border-subtle); border-radius: 8px; background: #f8fafc; }
.advice-report :deep(blockquote:not(.advice-summary-card)) { position: relative; margin: 12px 0; padding: 12px 90px 12px 14px; border-left: 3px solid #60a5fa; background: #f8fafc; color: #1e3a5f; border-radius: 6px; }
.advice-report :deep(.advice-copy-button) { position: absolute; right: 8px; top: 8px; border: 1px solid #bfdbfe; color: #2563eb; background: #fff; border-radius: 5px; padding: 3px 7px; font-size: 12px; cursor: pointer; }
.advice-report :deep(.advice-score-grid) { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 12px; }
.advice-report :deep(.advice-score-grid--single) { grid-template-columns: 1fr; }
.advice-report :deep(.advice-score-grid--double) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.advice-report :deep(.advice-score-card) { display: flex; flex-direction: column; gap: 10px; padding: 14px 16px; border: 1px solid var(--color-border-subtle); border-radius: 10px; background: #f8fafc; }
.advice-report :deep(.advice-score-card__head) { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.advice-report :deep(.advice-score-card__title) { font-size: 14px; color: var(--color-text-primary); }
.advice-report :deep(.advice-score-card__value) { padding: 2px 8px; border-radius: 999px; background: var(--color-primary-soft); color: var(--color-primary); font-size: 12px; font-weight: 600; white-space: nowrap; }
.advice-report :deep(.advice-score-card__desc) { margin: 0; color: var(--color-text-secondary); font-size: 13.5px; line-height: 1.65; }
.advice-report :deep(.advice-score-meter) { width: 100%; height: 7px; background: #e2e8f0; border-radius: 99px; overflow: hidden; }
.advice-report :deep(.advice-score-meter span) { display: block; height: 100%; background: var(--color-primary); border-radius: inherit; }
.consultation-advice__footer { display: flex; align-items: flex-end; gap: 10px; margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--color-border-subtle); }
.consultation-advice__footer .form-textarea { flex: 1; resize: vertical; }
.consultation-advice__loading { display: flex; align-items: center; gap: 8px; min-height: 120px; justify-content: center; color: var(--color-primary); }
.spin { animation: advice-spin 1s linear infinite; }
.advice-copied { display: inline-flex; align-items: center; gap: 5px; margin: 10px 0 0; color: #166534; font-size: 13px; }
@keyframes advice-spin { to { transform: rotate(360deg); } }
@media (max-width: 760px) {
  .consultation-advice__bar, .consultation-advice__empty, .consultation-advice__footer { align-items: stretch; flex-direction: column; }
  .consultation-advice__actions { justify-content: flex-start; }
  .consultation-advice__composer { min-width: 0; width: 100%; }
  .advice-report :deep(.advice-step-list), .advice-report :deep(.advice-objection-grid), .advice-report :deep(.advice-score-grid), .advice-report :deep(.advice-score-grid--double) { grid-template-columns: 1fr; }
  .consultation-advice__body { padding: 16px 12px 12px; }
}
</style>
