<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { AlertTriangle, ChevronDown, FileText } from 'lucide-vue-next'
import AppButton from '@/components/ui/AppButton.vue'
import type { StructuredLessonType, TimelineEvent } from '@/types/api'
import { lessonSummaryConflict, structuredLessonExtract } from '@/utils/lessonSummary'

const props = defineProps<{
  event: TimelineEvent
  initiallyExpanded: boolean
  deleting: boolean
  hasRevisionInProgress: boolean
  revisionAction?: 'restructure' | 'correct'
}>()
const emit = defineEmits<{ remove: []; restructure: []; correct: [] }>()
const id = useId()
const expanded = ref(props.initiallyExpanded)
const sourceOpen = ref(false)
watch(() => props.event.revision, () => { expanded.value = true })
const extract = computed(() => structuredLessonExtract(props.event))
const meta = computed(() => extract.value?.meta)
const conflict = computed(() => lessonSummaryConflict(props.event))
const raw = computed(() => props.event.raw_note || props.event.text)
const headline = computed(() => {
  if (extract.value) return extract.value.one_line_summary
  const summary = props.event.summary?.trim()
  return (summary && !raw.value.trimStart().startsWith(summary) ? summary : '')
    || props.event.ai_analysis?.student_performance || props.event.topic || '历史课堂总结'
})
const lessonLabels: Record<StructuredLessonType, string> = {
  review_homework: '复盘讲评', new_content: '新课讲授', exam_review: '考试复盘', practice: '练习强化',
}
const homeworkLabels = {
  completed_well: '已完成且落实良好', partial: '部分完成', not_done: '未完成', not_mentioned: '未提及',
}
const masteryRows = computed(() => {
  const mastery = extract.value?.knowledge_mastery
  if (!mastery) return []
  return [
    { label: '已扎实 / 有进步', tone: 'green', points: mastery.mastered_or_improved },
    { label: '已理解（基础）', tone: 'blue', points: mastery.understood_basic },
    { label: '存在卡点 / 待熟练', tone: 'amber', points: mastery.weak_or_unstable },
    { label: '已讲待验收', tone: 'slate', points: mastery.taught_unverified },
  ].filter(row => row.points.length)
})
const metrics = computed(() => {
  const signals = extract.value?.learning_signals
  if (!signals) return []
  const focus = { high: '高', medium: '中', low: '低', unknown: '未提及' }
  const pace = { fast: '快', good: '良好', slow: '较慢', unknown: '未提及' }
  const execution = { high: '优秀', medium: '一般', low: '待加强', unknown: '未提及' }
  return [
    { label: '课堂专注度', value: focus[signals.focus] },
    { label: '配合与接受度', value: pace[signals.comprehension_pace] },
    { label: '课后执行力', value: execution[signals.homework_execution] },
  ]
})

function toggleCard() {
  expanded.value = !expanded.value
  if (!expanded.value) sourceOpen.value = false
}
</script>

<template>
  <article class="lesson-summary">
    <header class="lesson-summary__header">
      <button
        type="button"
        class="lesson-summary__toggle"
        :aria-expanded="expanded"
        :aria-controls="id + '-body'"
        @click="toggleCard"
      >
        <ChevronDown :size="16" class="lesson-summary__chevron" :class="{ 'is-open': expanded }" aria-hidden="true" />
        <span class="lesson-summary__heading">
          <span class="lesson-summary__meta">
            <time :datetime="event.occurred_at.slice(0, 10)">{{ event.occurred_at.slice(0, 10) }}</time>
            <span v-if="meta?.time_range || meta?.duration_hours != null" class="lesson-summary__time">
              {{ [meta?.time_range, meta?.duration_hours != null ? meta.duration_hours + ' 课时' : ''].filter(Boolean).join(' · ') }}
            </span>
            <span v-if="event.subject || conflict" class="lesson-pill" :class="conflict ? 'lesson-pill--red' : 'lesson-pill--blue'">
              {{ event.subject || '科目' }}<template v-if="conflict"> · 待核对</template>
            </span>
            <span v-if="expanded && meta?.lesson_type.length" class="lesson-pill lesson-pill--slate">
              {{ meta.lesson_type.map(type => lessonLabels[type]).join(' + ') }}
            </span>
            <span v-if="expanded && meta?.topic_label" class="lesson-pill lesson-pill--topic">{{ meta.topic_label }}</span>
          </span>
          <span v-if="!expanded" class="lesson-summary__preview">{{ headline }}</span>
        </span>
      </button>
      <div class="lesson-summary__actions">
        <span v-if="extract" class="lesson-summary__status"><i aria-hidden="true" />AI 已结构化</span>
        <AppButton
          v-else size="sm" variant="secondary"
          :loading="revisionAction === 'restructure'" :disabled="hasRevisionInProgress || deleting"
          @click="emit('restructure')"
        >重新结构化</AppButton>
        <AppButton
          size="sm" variant="danger" :loading="deleting" :disabled="hasRevisionInProgress"
          @click="emit('remove')"
        >删除</AppButton>
      </div>
    </header>

    <div v-if="conflict" class="lesson-summary__conflict" role="alert">
      <AlertTriangle :size="16" aria-hidden="true" />
      <div><strong>课堂信息待核对</strong><p>{{ conflict.message }}</p></div>
      <AppButton
        size="sm" variant="secondary" :loading="revisionAction === 'correct'"
        :disabled="hasRevisionInProgress || deleting" @click="emit('correct')"
      >一键修正为 {{ [conflict.date, conflict.subject].filter(Boolean).join(' · ') }}</AppButton>
    </div>

    <div v-show="expanded" :id="id + '-body'" class="lesson-summary__body">
      <template v-if="extract">
        <section class="lesson-summary__conclusion">
          <h3>本节核心结论 · 5 秒速览</h3>
          <p>{{ extract.one_line_summary }}</p>
        </section>

        <section class="lesson-summary__plan">
          <div class="lesson-summary__section-head">
            <h3>关联教学计划</h3>
            <span v-if="extract.plan_linkage.matched_plan_version" class="lesson-pill lesson-pill--slate">{{ extract.plan_linkage.matched_plan_version }}</span>
            <span class="lesson-summary__plan-note">AI 自动匹配，供考教对照使用</span>
          </div>
          <ul v-if="extract.plan_linkage.matched_items.length" class="lesson-summary__tags lesson-summary__list">
            <li v-for="(item, index) in extract.plan_linkage.matched_items" :key="item.plan_item_id || index" class="lesson-summary__match">
              <span>
                <strong v-if="item.plan_title">[{{ item.plan_title }}] </strong>
                <strong v-if="item.lesson_no">#{{ item.lesson_no }} </strong>{{ item.topic }}
              </span>
              <span class="lesson-pill" :class="item.relation === 'review_verify' ? 'lesson-pill--green' : 'lesson-pill--blue'">
                {{ item.relation === 'review_verify' ? '巩固验收' : '本节新授' }}
              </span>
            </li>
          </ul>
          <p v-else class="lesson-summary__muted">未匹配到教学计划课次。</p>
        </section>

        <section class="lesson-summary__mastery">
          <h3>分知识点掌握矩阵</h3>
          <div class="lesson-summary__table-wrap">
            <table>
              <colgroup><col class="lesson-summary__level-col" /><col class="lesson-summary__points-col" /><col /></colgroup>
              <thead>
                <tr><th scope="col">掌握分级</th><th scope="col">对应知识点</th><th scope="col">课堂观察与具体卡点（供考教对照）</th></tr>
              </thead>
              <tbody>
                <tr v-for="row in masteryRows" :key="row.label" :class="{ 'lesson-summary__weak-row': row.tone === 'amber' }">
                  <th scope="row"><span class="lesson-pill" :class="'lesson-pill--' + row.tone">{{ row.label }}</span></th>
                  <td>
                    <ul class="lesson-summary__tags lesson-summary__list">
                      <li v-for="(item, index) in row.points" :key="index" class="lesson-pill" :class="'lesson-pill--' + row.tone">{{ item.point }}</li>
                    </ul>
                  </td>
                  <td>
                    <ul class="lesson-summary__observations lesson-summary__list">
                      <li v-for="(item, index) in row.points" :key="index">
                        <template v-if="row.points.length > 1"><strong>{{ item.point }}</strong><span aria-hidden="true"> · </span></template>
                        <template v-if="'evidence' in item">{{ item.evidence }}</template>
                        <template v-else-if="'gap' in item">{{ item.gap }}<span v-if="item.trigger" class="lesson-summary__trigger">触发情境 {{ item.trigger }}</span></template>
                        <template v-else>{{ item.note || '待课堂验收' }}</template>
                      </li>
                    </ul>
                  </td>
                </tr>
                <tr v-if="!masteryRows.length"><td colspan="3" class="lesson-summary__muted">原文暂无可分级的知识点观察。</td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <div class="lesson-summary__information">
          <section class="lesson-summary__info-card">
            <h3>学习状态与习惯信号</h3>
            <dl class="lesson-summary__metrics">
              <div v-for="metric in metrics" :key="metric.label">
                <dt>{{ metric.label }}</dt><dd :class="{ 'lesson-summary__muted': metric.value === '未提及' }">{{ metric.value }}</dd>
              </div>
            </dl>
            <ul v-if="extract.learning_signals.habit_risks.length || extract.learning_signals.prerequisite_notes?.length" class="lesson-summary__notices lesson-summary__list">
              <li v-for="(risk, index) in extract.learning_signals.habit_risks" :key="'risk-' + index"><strong>习惯风险点</strong> {{ risk }}</li>
              <li v-for="(note, index) in extract.learning_signals.prerequisite_notes" :key="'prerequisite-' + index"><strong>前置依赖提醒</strong> {{ note }}</li>
            </ul>
          </section>
          <section class="lesson-summary__info-card">
            <h3>跨课次闭环追踪</h3>
            <div class="lesson-summary__loop" :class="{ 'lesson-summary__loop--reviewed': extract.loop_tracking.previous_homework_note || extract.loop_tracking.previous_homework_status !== 'not_mentioned' }">
              <div class="lesson-summary__section-head">
                <h4>✓ 上节遗留验收</h4>
                <span v-if="extract.loop_tracking.previous_homework_status !== 'not_mentioned'" class="lesson-pill lesson-pill--green">{{ homeworkLabels[extract.loop_tracking.previous_homework_status] }}</span>
              </div>
              <p v-if="extract.loop_tracking.previous_homework_note">{{ extract.loop_tracking.previous_homework_note }}</p>
              <p v-else-if="extract.loop_tracking.previous_homework_status === 'not_mentioned'" class="lesson-summary__muted">未提及</p>
            </div>
            <div class="lesson-summary__loop">
              <h4>→ 本节作业与下节必查项</h4>
              <ul v-if="extract.loop_tracking.assigned_homework.length" class="lesson-summary__homework">
                <li v-for="(homework, index) in extract.loop_tracking.assigned_homework" :key="index">{{ homework }}</li>
              </ul>
              <p v-else class="lesson-summary__muted">未提及本节作业。</p>
              <ul v-if="extract.loop_tracking.next_lesson_checkpoints.length" class="lesson-summary__tags lesson-summary__list">
                <li v-for="(checkpoint, index) in extract.loop_tracking.next_lesson_checkpoints" :key="index" class="lesson-pill lesson-pill--amber">必查：{{ checkpoint }}</li>
              </ul>
            </div>
          </section>
        </div>
      </template>
      <p v-else class="lesson-summary__muted">{{ headline }}</p>

      <footer class="lesson-summary__footer">
        <AppButton
          size="sm" :variant="sourceOpen ? 'secondary' : 'ghost'"
          :aria-expanded="sourceOpen" :aria-controls="id + '-source'" @click="sourceOpen = !sourceOpen"
        ><FileText :size="15" aria-hidden="true" />查看老师原始总结</AppButton>
        <div v-show="sourceOpen" :id="id + '-source'" class="lesson-summary__source">{{ sourceOpen ? raw : '' }}</div>
      </footer>
    </div>
  </article>
</template>

<style src="@/styles/modules/lesson-summary-card.css" scoped></style>
