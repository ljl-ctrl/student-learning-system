<script setup lang="ts">
import { computed } from 'vue'
import { CheckCircle2 } from 'lucide-vue-next'
import type { PaperAnalysis } from '@/types/api'

const props = defineProps<{ report: PaperAnalysis }>()
const analysis = computed(() => props.report.analysis_json)
const meta = computed(() => analysis.value?.paper_meta)
const kpi = computed(() => props.report.report_json?.paper_kpi)
const focus = computed(() => analysis.value?.focus_items || [])
const wrong = computed(() => focus.value.filter(item => item.is_wrong_marked).map(item => item.q_no))
const total = computed(() => meta.value?.total_score ?? props.report.archived_data.total_score)
const difficulty = computed(() => meta.value?.difficulty ?? props.report.archived_data.difficulty)
const types = computed(() => analysis.value?.question_type_rows || [])
</script>

<template>
  <article class="baseline-summary" aria-label="已解析试卷摘要">
    <div class="baseline-summary__head">
      <CheckCircle2 :size="18" aria-hidden="true" />
      <strong>已解析试卷</strong>
      <span class="baseline-summary__name">{{ report.source_name || kpi?.title || `${report.subject}入学试卷` }}</span>
    </div>
    <div class="baseline-summary__stats">
      <span>总分 <b>{{ total ?? '—' }}</b></span>
      <span v-if="report.got_score != null">实得 <b>{{ report.got_score }}</b></span>
      <span>难度 <b>{{ difficulty == null ? '—' : `${difficulty.toFixed(1)} / 5.0` }}</b></span>
      <span v-if="meta?.question_count">{{ meta.question_count }} 题</span>
      <span v-if="meta?.duration_minutes">{{ meta.duration_minutes }} 分钟</span>
    </div>
    <div class="baseline-summary__wrong">
      <span>已识别错题号</span>
      <span v-for="number in wrong" :key="number" class="wrong-number">{{ number }}</span>
      <span v-if="!wrong.length">未标注错题</span>
    </div>
    <details>
      <summary>查看解析详情</summary>
      <p v-if="meta?.discrimination_note">区分度 {{ meta.discrimination }} · {{ meta.discrimination_note }}</p>
      <table v-if="types.length">
        <thead><tr><th>题型</th><th>题量 / 分值</th><th>占比</th></tr></thead>
        <tbody><tr v-for="type in types" :key="type.type_name"><td>{{ type.type_name }}</td><td>{{ type.count }} 题 / {{ type.score }} 分</td><td>{{ type.ratio_pct.toFixed(1) }}%</td></tr></tbody>
      </table>
      <p v-else-if="meta?.question_types?.length">{{ meta.question_types.join(' · ') }}</p>
      <ul v-if="focus.length" class="baseline-summary__focus">
        <li v-for="item in focus" :key="item.q_no">
          <strong>第 {{ item.q_no }} 题 · {{ item.kp_name }}</strong>
          <span>{{ item.is_wrong_marked ? '已标错' : '关键分水岭' }} · {{ item.tested_content || item.kp_name }}</span>
          <span v-if="item.core_attribution || item.loss_reason">{{ item.core_attribution || item.loss_reason }}</span>
        </li>
      </ul>
    </details>
  </article>
</template>

<style scoped>
.baseline-summary { padding: 12px 14px; border: 1px solid #bbdcc9; border-radius: 12px; background: #f5fbf7; color: #243f31; display: grid; gap: 8px; font-size: 13px; }
.baseline-summary__head, .baseline-summary__stats, .baseline-summary__wrong { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
.baseline-summary__head { color: #236641; gap: 7px; }
.baseline-summary__name { color: #334155; overflow-wrap: anywhere; }
.baseline-summary__stats { color: #526158; }
.baseline-summary__stats b { color: #1b2a41; }
.wrong-number { background: #ffedd5; color: #9a3412; border-radius: 999px; padding: 1px 9px; font-weight: 600; }
summary { cursor: pointer; color: #276749; font-weight: 600; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; text-align: left; }
th, td { padding: 6px; border-bottom: 1px solid #dce9e0; }
.baseline-summary__focus { margin: 8px 0 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.baseline-summary__focus li { display: grid; gap: 3px; padding: 8px; background: #fff; border-radius: 7px; }
</style>
