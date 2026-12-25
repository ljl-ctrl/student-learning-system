<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, Eye } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import ReportPreviewModal from '@/components/student/ReportPreviewModal.vue'
import { useToastStore } from '@/stores/toast'
import type { PaperAnalysis } from '@/types/api'
import { formatShortDate } from '@/utils/feedback'

const toast = useToastStore()
const previewOpen = ref(false)
const previewLoading = ref(false)
const previewHtml = ref<string | null>(null)

async function openHtmlPreview() {
  if (!htmlUrl.value) return
  previewOpen.value = true
  if (previewHtml.value) return
  previewLoading.value = true
  try {
    const res = await fetch(htmlUrl.value)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    previewHtml.value = await res.text()
  } catch {
    previewOpen.value = false
    toast.danger('加载 HTML 报告预览失败，请稍后重试')
  } finally {
    previewLoading.value = false
  }
}

const props = defineProps<{
  report: PaperAnalysis
  examTitle: string
  disabled: boolean
  confirming: boolean
  deleting: boolean
}>()
defineEmits<{ confirm: []; delete: [] }>()

const kpi = computed(() => props.report.report_json?.paper_kpi)
const htmlUrl = computed(() => props.report.html_url?.trim())
const htmlUnavailable = '这份报告没有可查看的 HTML 版本'
const title = computed(() => kpi.value?.title.replace(/[ ·｜|—-]*试卷分析报告$/, '').trim()
  || props.report.source_name?.trim() || `${props.examTitle} · ${props.report.subject}试卷`)
const status = computed(() => {
  if (props.report.status === 'draft') return { label: '草稿待确认', tone: 'warning' } as const
  if (props.report.status === 'confirmed') return { label: '已确认归档', tone: 'success' } as const
  return { label: '历史报告', tone: 'neutral' } as const
})

const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
const metrics = computed(() => {
  const { report } = props
  const archived = report.report_json?.archive_meta ?? report.archived_data
  const score = kpi.value?.got_score ?? report.got_score ?? archived?.got_score ?? report.score
  const total = kpi.value?.total_score ?? report.total_score ?? archived?.total_score ?? report.full_score
  const rate = score != null && total != null && total > 0 ? kpi.value?.score_rate ?? score / total * 100 : null
  const lost = kpi.value?.lost_score ?? report.lost_score ?? archived?.lost_score
    ?? (score != null && total != null && total >= score ? total - score : null)
  const difficulty = kpi.value?.difficulty ?? archived?.difficulty ?? report.analysis_json?.paper_meta?.difficulty
  const wrongQuestions = new Set([
    ...(report.report_json?.knowledge_distribution?.items ?? []).filter(item => item.status === '已标错').map(item => item.q_no),
    ...(report.analysis_json?.focus_items ?? []).filter(item => item.is_wrong_marked).map(item => item.q_no),
  ])

  const summary: string[] = []
  if (score != null) summary.push(`得分 ${number.format(score)}${total != null ? ` / ${number.format(total)}` : ''}${rate != null ? `（${number.format(rate)}%）` : ''}`)
  const losses = []
  if (lost != null) losses.push(`失分 ${number.format(lost)} 分`)
  if (wrongQuestions.size) losses.push(`错 ${wrongQuestions.size} 题`)
  if (losses.length) summary.push(losses.join(' / '))
  if (difficulty != null) summary.push(`难度 ${number.format(difficulty)}`)
  return summary.join(' · ')
})

const weakPoints = computed(() => {
  const { report } = props
  const points = report.report_json?.archive_meta?.weak_points ?? report.archived_data?.weak_points
    ?? report.analysis_json?.archived_data?.weak_points ?? []
  return [...new Set(points.map(point => point.trim()).filter(Boolean))].slice(0, 3).join(' · ')
})
</script>

<template>
  <article class="paper-report-row">
    <div class="paper-report-row__info">
      <div class="paper-report-row__title">
        <button v-if="htmlUrl" type="button" class="paper-report-row__name paper-report-row__name-btn" :title="title" @click="openHtmlPreview">{{ title }}</button>
        <strong v-else class="paper-report-row__name" :title="title">{{ title }}</strong>
        <time class="text-caption tabular-nums" :datetime="report.created_at">{{ formatShortDate(report.created_at) }}</time>
        <AppBadge :tone="status.tone">{{ status.label }}</AppBadge>
      </div>
      <div v-if="metrics || weakPoints" class="paper-report-row__summary text-caption">
        <span v-if="metrics" class="tabular-nums">{{ metrics }}</span>
        <span v-if="weakPoints" class="paper-report-row__points" :title="weakPoints">{{ weakPoints }}</span>
      </div>
    </div>
    <div class="paper-report-row__actions">
      <button v-if="htmlUrl" type="button" class="paper-report-link paper-report-link--primary" :disabled="previewLoading" @click="openHtmlPreview">
        <Eye :size="14" aria-hidden="true" />查看 HTML
      </button>
      <span v-else class="paper-report-row__unavailable" :title="htmlUnavailable" tabindex="0" :aria-label="htmlUnavailable">
        <button type="button" class="paper-report-link paper-report-link--primary" disabled>
          <Eye :size="14" aria-hidden="true" />查看 HTML
        </button>
      </span>
      <a v-if="report.pdf_available !== false && report.pdf_download_url" class="paper-report-link" :href="report.pdf_download_url" download>
        <Download :size="14" aria-hidden="true" />下载 PDF
      </a>
      <AppButton v-if="report.status === 'draft'" variant="secondary" size="sm" :disabled="disabled" :loading="confirming" @click="$emit('confirm')">
        确认归档
      </AppButton>
      <AppButton variant="danger" size="sm" :disabled="disabled" :loading="deleting" @click="$emit('delete')">删除</AppButton>
    </div>
  </article>

  <ReportPreviewModal
    :open="previewOpen"
    :title="`${title} · 试卷分析报告`"
    :html-content="previewHtml"
    :open-url="htmlUrl"
    :download-filename="`${title}.html`"
    @close="previewOpen = false"
  />
</template>

<style src="@/styles/modules/paper-report-row.css" scoped></style>
