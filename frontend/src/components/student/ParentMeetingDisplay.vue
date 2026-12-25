<script setup lang="ts">
import { computed } from 'vue'
import { Eye, Printer } from 'lucide-vue-next'
import AppButton from '@/components/ui/AppButton.vue'
import type { ParentMeetingRecord } from '@/types/api'

const props = withDefaults(defineProps<{
  report: ParentMeetingRecord
  studentName: string
  studentId: string
  reportPeriod: string
  showActions?: boolean
}>(), { showActions: true })

const emit = defineEmits<{ demo: []; print: [] }>()
const parent = computed(() => props.report.parent_report)
const scorePercent = computed(() => {
  const score = parent.value.exam_score
  const fullScore = parent.value.full_score
  return score !== null && score !== undefined && fullScore ? Math.max(0, Math.min(100, score / fullScore * 100)) : null
})
const scorePointer = computed(() => `${Math.min(97, Math.max(3, scorePercent.value ?? 0))}%`)
const metrics = computed(() => [
  parent.value.lesson_count == null ? null : { label: '专项课堂', value: `${parent.value.lesson_count} 次` },
  parent.value.completed_sessions == null || parent.value.planned_sessions == null
    ? null : { label: '计划进度', value: `${parent.value.completed_sessions} / ${parent.value.planned_sessions}` },
  parent.value.topic_mastery.length ? { label: '核心专题', value: `${parent.value.topic_mastery.length} 个` }
    : parent.value.focus_topics.length ? { label: '核心专题', value: `${parent.value.focus_topics.length} 个` } : null,
].filter(Boolean) as { label: string; value: string }[])
const evidence = computed(() => {
  const seen = new Set<string>()
  return parent.value.progress_evidence.filter((item) => {
    const key = `${item.title.trim()}|${item.evidence.trim()}`
    if (!item.title.trim() || !item.evidence.trim() || seen.has(key)) return false
    seen.add(key)
    return true
  })
})
const topicBars = computed(() => parent.value.topic_mastery.map((item) => ({
  ...item,
  bars: Array.from({ length: 5 }, (_, index) => index < item.level),
})))
const selectedMaterialCount = computed(() => {
  const selected = props.report.source_summary.selected_materials
  if (!selected) return 0
  return selected.assessment_count + selected.plan_count + selected.summary_count + selected.exam_count
})

const hasEvidenceSection = computed(() => Boolean(
  evidence.value.length || parent.value.latest_progress || parent.value.baseline_comparison || parent.value.prior_review,
))
const hasCoordinationSection = computed(() => Boolean(
  parent.value.challenge || parent.value.habit_focus || parent.value.family_actions.length,
))
const sectionNumbers = computed(() => {
  let current = 0
  const next = () => String(++current).padStart(2, '0')
  return {
    overview: next(),
    mastery: topicBars.value.length ? next() : '',
    evidence: hasEvidenceSection.value ? next() : '',
    coordination: hasCoordinationSection.value ? next() : '',
    roadmap: parent.value.roadmap.length ? next() : '',
  }
})

function formatEvidenceDate(value: string | null) {
  if (!value) return ''
  const match = value.match(/(?:20)?\d{2}[-年](\d{1,2})[-月](\d{1,2})/)
  return match ? `${Number(match[1])}月${Number(match[2])}日` : value
}
</script>

<template>
  <article class="parent-report">
    <header v-if="showActions" class="report-toolbar no-print">
      <span>家长展示版 · 阶段学情诊断与提分规划书</span>
      <div class="toolbar-actions">
        <AppButton variant="secondary" size="sm" @click="emit('print')"><Printer :size="14" />打印 / 导出 PDF</AppButton>
        <AppButton variant="primary" size="sm" @click="emit('demo')"><Eye :size="14" />当面演示模式</AppButton>
      </div>
    </header>

    <header class="report-masthead">
      <div class="masthead-topline">
        <span class="brand-pill"><span aria-hidden="true">◆</span>阶段学情诊断与提分规划书</span>
        <span class="period-label">复盘周期 · {{ reportPeriod || '依据已选学习素材' }}</span>
      </div>
      <div class="masthead-main">
        <div class="masthead-copy">
          <span class="masthead-eyebrow">{{ report.subject }} · 学习过程阶段复盘</span>
          <h1>{{ studentName || studentId }} · <span class="title-phrase">{{ report.request.student_grade || '学生' }}{{ report.subject }}阶段复盘报告</span></h1>
          <div class="masthead-tags">
            <span>{{ report.request.student_grade || '学段未记录' }}</span>
            <span>{{ report.subject }}</span>
            <span>纳入 {{ selectedMaterialCount }} 项素材</span>
          </div>
        </div>
        <aside v-if="scorePercent !== null" class="score-badge" aria-label="最近一次已选考试成绩">
          <span>最近一次已选成绩</span>
          <strong>{{ parent.exam_score }} <small>/ {{ parent.full_score }}</small></strong>
          <span>{{ parent.latest_exam_date || report.source_summary.period_end }} · {{ report.subject }}</span>
        </aside>
      </div>
      <div class="masthead-glow" aria-hidden="true" />
    </header>

    <section v-if="parent.stage_summary" class="stage-summary">
      <span class="stage-summary__label">阶段总评</span>
      <p>{{ parent.stage_summary }}</p>
    </section>

    <section class="report-block overview-block">
      <div class="block-heading"><span>{{ sectionNumbers.overview }}</span><div><h2>当前成绩水位与阶段概览</h2><p>结合本次实际纳入的考试、课堂与计划记录</p></div></div>
      <div class="overview-grid">
        <article v-if="scorePercent !== null" class="score-water-card">
          <div class="card-kicker">本次考试成绩水位</div>
          <div class="score-value">{{ parent.exam_score }} <small>/ {{ parent.full_score }} 分</small></div>
          <div class="score-scale">
            <span class="score-pointer" :style="{ left: scorePointer }" aria-hidden="true"><i /></span>
            <div class="score-gradient" />
            <div class="score-zones"><span>基础筑基区</span><span>中档突破区</span><span>高分冲刺区</span></div>
          </div>
          <div v-if="parent.score_interpretation" class="score-reading"><strong>家长怎么看这个分数</strong><p>{{ parent.score_interpretation }}</p></div>
        </article>
        <article v-else class="score-water-card plan-water-card">
          <div class="card-kicker">阶段学习投入与计划进度</div>
          <strong class="plan-water-title">{{ report.source_summary.plan_title || '已选课堂学习过程' }}</strong>
          <div v-if="parent.completed_sessions !== null && parent.planned_sessions" class="plan-progress">
            <div><span>已完成课次</span><strong>{{ parent.completed_sessions }} / {{ parent.planned_sessions }}</strong></div>
            <span class="plan-progress__track"><i :style="{ width: `${Math.min(100, parent.completed_sessions / parent.planned_sessions * 100)}%` }" /></span>
          </div>
          <p v-if="parent.progress" class="score-reading__text">{{ parent.progress }}</p>
        </article>
        <div class="overview-side">
          <div v-if="metrics.length" class="metric-grid">
            <article v-for="metric in metrics" :key="metric.label" class="metric-card"><span>{{ metric.label }}</span><strong>{{ metric.value }}</strong></article>
          </div>
          <div v-if="parent.focus_topics.length" class="topic-cluster">
            <span>本阶段聚焦</span><div><em v-for="topic in parent.focus_topics" :key="topic">{{ topic }}</em></div>
          </div>
          <p v-if="parent.progress && scorePercent !== null" class="overview-progress">{{ parent.progress }}</p>
          <p v-if="parent.exam_summary" class="overview-progress">{{ parent.exam_summary }}</p>
        </div>
      </div>
    </section>

    <section v-if="topicBars.length" class="report-block">
      <div class="block-heading"><span>{{ sectionNumbers.mastery }}</span><div><h2>核心专题掌握度图谱</h2><p>用已记录的专题事实说明当前状态与下一步</p></div></div>
      <div class="mastery-list">
        <article v-for="item in topicBars" :key="item.topic" :class="['mastery-row', { 'mastery-row--focus': item.status === '下阶段重点突破' }]">
          <div class="mastery-topic"><strong>{{ item.topic }}</strong><span :class="['role-badge', `role-badge--${item.role}`]">{{ item.role }}</span></div>
          <div class="mastery-state"><strong>{{ item.status }}</strong><span :class="['mastery-bars', `mastery-bars--${item.role}`]" aria-hidden="true"><i v-for="(on, index) in item.bars" :key="index" :class="{ on }" /></span></div>
          <p>{{ item.parent_explanation }}</p>
        </article>
      </div>
    </section>

    <section v-if="hasEvidenceSection" class="report-block">
      <div class="block-heading"><span>{{ sectionNumbers.evidence }}</span><div><h2>本阶段已拿稳的进步证据</h2><p>从已选记录中提炼可复核的变化</p></div></div>
      <div v-if="evidence.length" class="evidence-grid">
        <article v-for="item in evidence" :key="item.title + item.evidence" class="evidence-card">
          <span class="evidence-pill">已验证进步</span>
          <time v-if="item.date" :datetime="item.date">{{ formatEvidenceDate(item.date) }}</time>
          <h3>{{ item.title }}</h3>
          <p>{{ item.evidence }}</p>
          <footer><strong>提分价值</strong>{{ item.learning_value }}</footer>
        </article>
      </div>
      <p v-if="parent.latest_progress" class="latest-progress"><strong>最新进展</strong>{{ parent.latest_progress }}</p>
      <div v-if="parent.baseline_comparison || parent.prior_review" class="comparison-grid">
        <article v-if="parent.baseline_comparison"><span>入班前后对比</span><p>{{ parent.baseline_comparison }}</p></article>
        <article v-if="parent.prior_review"><span>上次约定兑现复盘</span><p>{{ parent.prior_review }}</p></article>
      </div>
    </section>

    <section v-if="hasCoordinationSection" class="report-block">
      <div class="block-heading"><span>{{ sectionNumbers.coordination }}</span><div><h2>当前卡点与家校协同清单</h2><p>各自聚焦一两件能落实的行动</p></div></div>
      <div class="coordination-grid">
        <article class="teacher-actions">
          <span class="card-kicker">机构课堂负责</span>
          <div v-if="parent.challenge" class="focus-item"><i aria-hidden="true" /><p>{{ parent.challenge }}</p></div>
          <div v-if="parent.habit_focus" class="focus-item focus-item--gold"><i aria-hidden="true" /><p>{{ parent.habit_focus }}</p></div>
        </article>
        <article v-if="parent.family_actions.length" class="family-actions">
          <span class="card-kicker">家长每周 10 分钟轻配合清单</span>
          <ol><li v-for="(item, index) in parent.family_actions" :key="index"><span>{{ String(index + 1).padStart(2, '0') }}</span><p>{{ item }}</p></li></ol>
        </article>
      </div>
    </section>

    <section v-if="parent.roadmap.length" class="report-block roadmap-block">
      <div class="block-heading"><span>{{ sectionNumbers.roadmap }}</span><div><h2>下阶段三步提分规划</h2><p>每一步都有聚焦内容、训练动作与阶段目标</p></div></div>
      <ol class="roadmap-grid">
        <li v-for="(node, index) in parent.roadmap" :key="node.title" :class="['roadmap-card', { 'roadmap-card--current': index === 1 }]">
          <div class="roadmap-card__top"><strong>STEP {{ String(index + 1).padStart(2, '0') }}</strong><span>{{ index === 0 ? '地基已稳' : index === 1 ? '即将重点突破' : '综合冲刺' }}</span></div>
          <h3>{{ node.title }}</h3>
          <div v-if="node.focus_items.length" class="roadmap-detail"><span>主攻 / 巩固内容</span><p>{{ node.focus_items.join(' · ') }}</p></div>
          <div v-if="node.training_action || node.detail" class="roadmap-detail"><span>训练动作</span><p>{{ node.training_action || node.detail }}</p></div>
          <div v-if="node.stage_goal" class="roadmap-goal"><span>阶段目标</span><p>{{ node.stage_goal }}</p></div>
        </li>
      </ol>
    </section>

    <footer v-if="parent.parent_message" class="parent-message">
      <div><span>给家长的话</span><p>{{ parent.parent_message }}</p></div>
      <div class="report-signoff"><strong>教研与学管服务团队</strong><span>报告生成 · {{ report.meeting_date }}</span></div>
    </footer>
  </article>
</template>

<style src="@/styles/modules/parent-meeting-display.css" scoped></style>
