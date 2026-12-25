<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, Download, ExternalLink, Maximize2, X } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import type { DiagnosticReportView, PaperAnalysis, ExamAlignmentReportView } from '@/types/api'
import { formatShortDate } from '@/utils/feedback'

const props = defineProps<{
  report: DiagnosticReportView | PaperAnalysis | ExamAlignmentReportView
  compact?: boolean
  hideActions?: boolean
}>()

const emit = defineEmits<{
  openFull: [report: DiagnosticReportView]
}>()

const currentIndex = ref(0)
const zoomOpen = ref(false)
const imgError = ref(false)

const diagnostic = computed(() => 'subject_labels' in props.report ? props.report : null)
const alignment = computed(() => 'verified_ok' in props.report ? props.report : null)
const label = computed(() => {
  const report = props.report
  if ('verified_ok' in report) return report.subject + '考情解读报告'
  if ('subject_labels' in report) return report.subject_labels.join('、') || '学情诊断报告'
  return report.report_json?.paper_kpi?.title || report.subject + '试卷分析报告'
})
const statusLabel = computed(() => {
  const report = props.report
  if ('verified_ok' in report) return ''
  if ('subject_labels' in report) return report.status === 'draft' ? '草稿待复核' : '已生成'
  return report.status === 'draft' ? '草稿待确认' : report.status === 'confirmed' ? '已确认归档' : '历史报告'
})
const pages = computed(() => (props.report.preview_images ?? []).flatMap(item =>
  typeof item.url === 'string' && typeof item.page === 'number' ? [{ url: item.url, page: item.page }] : []))
const totalPages = computed(() => pages.value.length)
const activePage = computed(() => pages.value[currentIndex.value] ?? null)

const baseReportPath = computed(
  () => `/api/v1/students/${encodeURIComponent(props.report.student_id)}/assessments/diagnostic-reports/${encodeURIComponent(props.report.id)}`,
)
const pdfViewUrl = computed(() => props.report.pdf_url || `${baseReportPath.value}/pdf?download=0`)
const pdfDownloadUrl = computed(() => props.report.pdf_download_url || `${baseReportPath.value}/pdf?download=1`)
const hasPdfActions = computed(() => props.report.pdf_available !== false &&
  (diagnostic.value || (props.report.pdf_url && props.report.pdf_download_url)))

watch(
  () => props.report.id,
  () => {
    currentIndex.value = 0
    imgError.value = false
    zoomOpen.value = false
  },
)

watch(currentIndex, () => {
  imgError.value = false
})

function prev() {
  if (currentIndex.value > 0) currentIndex.value -= 1
}

function next() {
  if (currentIndex.value < totalPages.value - 1) currentIndex.value += 1
}

function onKeydown(event: KeyboardEvent) {
  if (!zoomOpen.value) return
  if (event.key === 'Escape') zoomOpen.value = false
  else if (event.key === 'ArrowLeft') prev()
  else if (event.key === 'ArrowRight') next()
}
</script>

<template>
  <div class="pdf-preview" :class="{ 'is-compact': compact }" @keydown="onKeydown">
    <header class="pdf-preview__head">
      <div class="pdf-preview__meta">
        <strong>{{ label }}</strong>
        <span class="text-caption tabular-nums">{{ formatShortDate(report.created_at) }}</span>
        <AppBadge v-if="statusLabel" :tone="statusLabel.startsWith('草稿') ? 'warning' : 'success'">{{ statusLabel }}</AppBadge>
      </div>
      <div v-if="!props.hideActions" class="pdf-preview__actions">
        <a
          v-if="hasPdfActions"
          class="action-link"
          :href="pdfDownloadUrl"
          download
        >
          <Download :size="14" aria-hidden="true" />
          下载 PDF
        </a>
        <a
          v-if="hasPdfActions"
          class="action-link"
          :href="pdfViewUrl"
          target="_blank"
          rel="noopener noreferrer"
        >
          <ExternalLink :size="14" aria-hidden="true" />
          新窗口打开
        </a>
        <a v-if="alignment && activePage" class="action-link" :href="activePage.url" :download="'考情解读-' + activePage.page + '.png'">
          <Download />下载当前页图片
        </a>
        <slot name="actions" />
        <button v-if="diagnostic && (diagnostic.report_html || diagnostic.report_json)" type="button" class="action-link" @click="emit('openFull', diagnostic)">
          HTML 预览
        </button>
      </div>
    </header>

    <p v-if="diagnostic?.personality_hint" class="text-caption pdf-preview__hint">{{ diagnostic.personality_hint }}</p>

    <div v-if="totalPages > 0 && activePage && !imgError" class="pdf-stage">
      <div class="pdf-stage__toolbar">
        <button type="button" class="action-link pager-btn" :disabled="currentIndex <= 0" aria-label="上一页" @click="prev">
          <ChevronLeft :size="15" />
          上一页
        </button>
        <span class="text-aux tabular-nums">第 {{ activePage.page }} / {{ totalPages }} 页</span>
        <button type="button" class="action-link pager-btn" :disabled="currentIndex >= totalPages - 1" aria-label="下一页" @click="next">
          下一页
          <ChevronRight :size="15" />
        </button>
        <button type="button" class="action-link pager-btn pager-btn--zoom" aria-label="查看大图" @click="zoomOpen = true">
          <Maximize2 :size="14" />
          查看大图
        </button>
      </div>

      <button type="button" class="pdf-stage__canvas" aria-label="点击放大预览报告页面" @click="zoomOpen = true">
        <img
          :src="activePage.url"
          :alt="`${label} 第 ${activePage.page} 页`"
          @error="imgError = true"
        />
      </button>

      <div v-if="totalPages > 1" class="pdf-thumbs" role="tablist" aria-label="报告页面缩略图">
        <button
          v-for="(page, idx) in pages"
          :key="page.page"
          type="button"
          class="pdf-thumb"
          :class="{ 'is-active': idx === currentIndex }"
          :aria-label="`切换到第 ${page.page} 页`"
          @click="currentIndex = idx"
        >
          <img :src="page.url" :alt="`第 ${page.page} 页缩略图`" />
          <span class="tabular-nums">{{ page.page }}</span>
        </button>
      </div>
    </div>

    <div v-else class="pdf-empty">
      <p class="text-aux">
        {{ imgError ? '预览图加载失败。' : '暂无逐页预览。' }}{{ hasPdfActions ? '请下载 PDF 或在新窗口打开。' : '' }}
      </p>
      <p v-if="diagnostic?.summary_excerpt" class="text-caption">{{ diagnostic.summary_excerpt }}</p>
    </div>

    <Teleport to="body">
      <div
        v-if="zoomOpen && activePage"
        class="pdf-zoom-overlay"
        role="dialog"
        aria-modal="true"
        aria-label="报告页面放大预览"
        @click.self="zoomOpen = false"
      >
        <div class="pdf-zoom-bar">
          <button type="button" class="action-link pager-btn" :disabled="currentIndex <= 0" @click="prev">
            <ChevronLeft :size="16" /> 上一页
          </button>
          <span class="tabular-nums">第 {{ activePage.page }} / {{ totalPages }} 页</span>
          <button type="button" class="action-link pager-btn" :disabled="currentIndex >= totalPages - 1" @click="next">
            下一页 <ChevronRight :size="16" />
          </button>
          <a v-if="hasPdfActions" class="action-link" :href="pdfDownloadUrl" download>
            <Download :size="14" /> 下载 PDF
          </a>
          <button type="button" class="zoom-close" aria-label="关闭大图预览" @click="zoomOpen = false">
            <X :size="18" />
          </button>
        </div>
        <div class="pdf-zoom-body" @click.self="zoomOpen = false">
          <img :src="activePage.url" :alt="`${label} 第 ${activePage.page} 页大图`" />
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style src="@/styles/modules/diagnostic-pdf-preview.css" scoped></style>
