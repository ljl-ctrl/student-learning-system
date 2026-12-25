<script setup lang="ts">
import DiagnosticPdfPreview from './DiagnosticPdfPreview.vue'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { PaperAnalysis } from '@/types/api'

withDefaults(defineProps<{ report: PaperAnalysis; busy?: boolean; allowConfirm?: boolean }>(), {
  allowConfirm: true,
})
defineEmits<{ confirm: [] }>()
</script>

<template>
  <DiagnosticPdfPreview v-if="report.pdf_available || report.preview_images?.length" :report="report">
    <template #actions>
      <AppButton v-if="allowConfirm && report.status === 'draft'" size="sm" variant="primary" :loading="busy" @click="$emit('confirm')">确认归档</AppButton>
    </template>
  </DiagnosticPdfPreview>
  <article v-else class="analysis-result">
    <p class="text-caption">历史报告未保存逐页预览，以下为原有分析。</p>
    <div class="result-head">
      <AppBadge :tone="report.status === 'draft' ? 'warning' : 'success'">{{ report.status === 'draft' ? '草稿待确认' : report.status === 'confirmed' ? '已确认归档' : '历史报告' }}</AppBadge>
      <AppButton v-if="allowConfirm && report.status === 'draft'" size="sm" variant="primary" :loading="busy" @click="$emit('confirm')">确认归档</AppButton>
    </div>
    <template v-if="report.analysis_json">
      <section>
        <h3>试卷元信息与难度</h3>
        <p>{{ report.analysis_json.paper_meta.subject }} · {{ report.analysis_json.paper_meta.grade }} · {{ report.analysis_json.paper_meta.exam_type }}</p>
        <p>满分 {{ report.analysis_json.paper_meta.total_score ?? '待核验' }} · 时长 {{ report.analysis_json.paper_meta.duration_minutes ?? '待核验' }} 分钟 · 题数 {{ report.analysis_json.paper_meta.question_count ?? '待核验' }} · 难度 {{ report.analysis_json.paper_meta.difficulty ?? '待核验' }} / 5</p>
        <p>区分度 {{ report.analysis_json.paper_meta.discrimination }} · {{ report.analysis_json.paper_meta.discrimination_note }}</p>
        <p>题型 · {{ report.analysis_json.paper_meta.question_types?.join('、') || '待核验' }}</p>
      </section>
      <section>
        <h3>知识点分值分布</h3>
        <p v-for="(item, i) in report.analysis_json.knowledge_distribution" :key="i">{{ item.module }} · {{ item.sub_topic }} · {{ item.kp_name }} | {{ item.score ?? '待核验' }} 分 / {{ item.ratio_pct ?? '待核验' }}% {{ item.estimated ? '（估计）' : '' }}</p>
        <p v-if="!report.analysis_json.knowledge_distribution.length">暂无可识别分布</p>
      </section>
      <section>
        <h3>整体评价</h3>
        <p>质量 · {{ report.analysis_json.overall_review.quality }}</p>
        <p>均衡性 · {{ report.analysis_json.overall_review.balance }}</p>
        <p>课程匹配 · {{ report.analysis_json.overall_review.curriculum_fit }}</p>
        <p>年级匹配 · {{ report.analysis_json.overall_review.grade_fit }}</p>
      </section>
      <section>
        <h3>重点题目与易失分点</h3>
        <p v-for="(item, i) in report.analysis_json.focus_items" :key="i">第 {{ item.q_no }} 题 · {{ item.kp_name }} {{ item.is_wrong_marked ? '（已标错）' : '' }} · {{ item.loss_reason }} · 前置知识 {{ item.missing_prereq }}</p>
        <p>{{ report.analysis_json.archived_data.weak_points.join('、') }}</p>
      </section>
      <section>
        <h3>提分优先级</h3>
        <p v-for="item in report.analysis_json.improvement_priorities" :key="item.rank">{{ item.rank }}. {{ item.kp_name }} · {{ item.fix_method }} · {{ item.lesson_plan_slot }}</p>
      </section>
      <section v-if="report.analysis_json.uncertainty_notes.length">
        <h3>不确定项（请核验）</h3>
        <p v-for="note in report.analysis_json.uncertainty_notes" :key="note">{{ note }}</p>
      </section>
    </template>
    <p v-else class="legacy">{{ report.report_markdown.split(/\n(?=#{1,3}\s*(?:第\s*)?[6六7七][、.．\s章节])/)[0] }}</p>
  </article>
</template>

<style scoped>
.analysis-result { display: grid; gap: var(--space-3); padding: var(--space-3); background: var(--color-surface-subtle); border-radius: var(--radius-md); overflow-wrap: anywhere; }
.result-head { display: flex; gap: var(--space-2); flex-wrap: wrap; align-items: center; }
section { border-top: 1px solid var(--color-border); padding-top: var(--space-2); }
h3 { font-size: var(--font-size-body); }
p { white-space: pre-wrap; margin: var(--space-1) 0; }
</style>
