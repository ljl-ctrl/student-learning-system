<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, ExternalLink, Eye, Printer, X } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { EvidenceRef, RenewalSection } from '@/types/api'
import { EVIDENCE_SOURCE_LABEL } from '@/utils/labels'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    subtitle?: string
    mode?: string | null
    htmlContent?: string | null
    markdownContent?: string | null
    sections?: RenewalSection[] | null
    evidenceRefs?: EvidenceRef[] | null
    downloadFilename?: string
    openUrl?: string | null
    demoAvailable?: boolean
  }>(),
  {
    subtitle: '',
    mode: null,
    htmlContent: null,
    markdownContent: null,
    sections: null,
    evidenceRefs: null,
    downloadFilename: '入学测评报告.html',
    openUrl: null,
    demoAvailable: false,
  },
)

const emit = defineEmits<{
  close: []
  openEvidence: [ref: EvidenceRef]
  demo: []
}>()

const iframeRef = ref<HTMLIFrameElement | null>(null)

const markdownBlocks = computed(() => {
  const raw = props.markdownContent?.trim() || ''
  if (!raw) return []
  return raw.split(/\n{2,}/).map((block) => {
    const trimmed = block.trim()
    if (trimmed.startsWith('### ')) return { kind: 'h3' as const, text: trimmed.slice(4) }
    if (trimmed.startsWith('## ')) return { kind: 'h2' as const, text: trimmed.slice(3) }
    if (trimmed.startsWith('# ')) return { kind: 'h1' as const, text: trimmed.slice(2) }
    if (trimmed.startsWith('```')) return { kind: 'code' as const, text: trimmed.replace(/^```[a-zA-Z]*\n?/, '').replace(/\n?```$/, '') }
    return { kind: 'p' as const, text: trimmed }
  })
})

function htmlUrl() {
  const doc = new DOMParser().parseFromString(props.htmlContent || '', 'text/html')
  const policy = doc.createElement('meta')
  policy.httpEquiv = 'Content-Security-Policy'
  // Permit only the fixed v3 toolbar's window.print() event handler.
  policy.content = "script-src 'unsafe-hashes' 'sha256-MguIPR6qNR8D3B+eAlK+bIRTZe8t3wkOY4B/56Me9FU='; object-src 'none'; base-uri 'none'"
  doc.head.prepend(policy)
  return URL.createObjectURL(new Blob(['<!DOCTYPE html>', doc.documentElement.outerHTML], { type: 'text/html;charset=utf-8' }))
}

function openFullReport() {
  if (props.openUrl) {
    window.open(props.openUrl, '_blank', 'noopener,noreferrer')
    return
  }
  const url = htmlUrl()
  window.open(url, '_blank', 'noopener,noreferrer')
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

function downloadHtml() {
  const url = htmlUrl()
  const link = document.createElement('a')
  link.href = url
  link.download = props.downloadFilename || '报告.html'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function handlePrint() {
  if (props.htmlContent && iframeRef.value?.contentWindow) {
    try {
      iframeRef.value.contentWindow.focus()
      iframeRef.value.contentWindow.print()
      return
    } catch {
      // Fallback to outer page print when iframe printing is blocked
    }
  }
  window.print()
}

function bindPrintToolbar() {
  const button = iframeRef.value?.contentDocument?.querySelector('.rp-tools button')
  button?.addEventListener('click', handlePrint)
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="report-overlay"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
      @click.self="emit('close')"
    >
      <div class="report-modal">
        <header class="report-modal__head no-print">
          <div class="report-modal__title-wrap">
            <div class="report-modal__title-row">
              <h2 class="section-title">{{ title }}</h2>
            </div>
            <p v-if="subtitle" class="text-caption">{{ subtitle }}</p>
          </div>
          <div class="report-modal__actions">
            <AppButton v-if="demoAvailable" variant="primary" size="sm" @click="emit('demo')"><Eye :size="14" />演示模式</AppButton>
            <AppButton v-if="htmlContent" :variant="demoAvailable ? 'secondary' : 'primary'" size="sm" @click="openFullReport"><ExternalLink :size="14" />新窗口打开</AppButton>
            <AppButton v-if="htmlContent" variant="secondary" size="sm" @click="downloadHtml"><Download :size="14" />下载 HTML</AppButton>
            <AppButton variant="secondary" size="sm" @click="handlePrint">
              <Printer :size="14" aria-hidden="true" />
              打印 / 存为 PDF
            </AppButton>
            <button type="button" class="report-close" aria-label="关闭报告预览" @click="emit('close')">
              <X :size="18" aria-hidden="true" />
            </button>
          </div>
        </header>

        <div class="report-modal__body">
          <slot />
          <!-- HTML 沙箱渲染（《学情诊断报告》完整 7 模块 + 内联 SVG 图表） -->
          <iframe
            v-if="htmlContent"
            ref="iframeRef"
            class="report-iframe"
            sandbox="allow-same-origin allow-modals"
            :srcdoc="htmlContent"
            :title="title"
            @load="bindPrintToolbar"
          />

          <!-- 结构化 7 部分视图（《续课分析报告》） -->
          <div v-else-if="sections?.length" class="report-sections">
            <article v-for="(sec, idx) in sections" :key="sec.key || idx" class="report-section-card">
              <h3 class="report-section-card__title">{{ idx + 1 }}. {{ sec.title }}</h3>
              <p class="report-section-card__content prose-measure">{{ sec.content }}</p>
            </article>
          </div>

          <!-- 纯文本安全 Markdown 分段（《试卷分析报告》） -->
          <div v-else-if="markdownBlocks.length" class="report-markdown">
            <template v-for="(block, idx) in markdownBlocks" :key="idx">
              <h1 v-if="block.kind === 'h1'" class="md-h1">{{ block.text }}</h1>
              <h2 v-else-if="block.kind === 'h2'" class="md-h2">{{ block.text }}</h2>
              <h3 v-else-if="block.kind === 'h3'" class="md-h3">{{ block.text }}</h3>
              <pre v-else-if="block.kind === 'code'" class="md-code">{{ block.text }}</pre>
              <p v-else class="md-p prose-measure">{{ block.text }}</p>
            </template>

            <section v-if="evidenceRefs?.length" class="evidence-refs-box internal-surface">
              <h3 class="report-section-card__title">可回查的历史教学证据（{{ evidenceRefs.length }}）</h3>
              <div class="evidence-ref-list">
                <button
                  v-for="(refItem, idx) in evidenceRefs"
                  :key="`${refItem.source_id}-${idx}`"
                  type="button"
                  class="evidence-ref-item"
                  @click="emit('openEvidence', refItem)"
                >
                  <div class="evidence-ref-item__head">
                    <AppBadge tone="neutral">{{ EVIDENCE_SOURCE_LABEL[refItem.source_kind] ?? refItem.source_kind }}</AppBadge>
                    <span class="text-caption tabular-nums">{{ refItem.occurred_on }}</span>
                    <span v-if="refItem.subject" class="text-caption">{{ refItem.subject }}</span>
                  </div>
                  <p class="text-aux">{{ refItem.quote }}</p>
                </button>
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style src="@/styles/modules/report-preview-modal.css" scoped></style>
