<script setup lang="ts">
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { ParentCard, ReviewStatus, StructuredTags } from '@/types/api'
import { copyTextSafely } from '@/utils/feedback'
import { useToastStore } from '@/stores/toast'

const props = defineProps<{ card?: ParentCard | null; tags?: StructuredTags | null; editable?: boolean; disabled?: boolean; status?: ReviewStatus | null; lessonDate?: string }>()
const toast = useToastStore()
async function copy() {
  if (!props.card) return
  const copied = await copyTextSafely(parentCardText(props.card, props.lessonDate))
  if (copied) toast.success('已复制家长版文案')
  else toast.warning('复制失败，请手动选择文字')
}
</script>

<script lang="ts">
export function parentCardText(card: ParentCard, lessonDate?: string): string {
  return [[lessonDate, card.subject, card.teacher, card.topic].filter(Boolean).join(' '), ...card.sections.map(s => s.h + '：' + s.t), card.encourage].filter(Boolean).join('\n')
}
</script>

<template>
  <section class="feedback-card">
    <div class="card-head">
      <strong>家长反馈卡片</strong>
      <AppBadge :tone="editable || status === 'draft' ? 'warning' : 'success'">{{ editable || status === 'draft' ? '草稿待确认' : '已确认' }}</AppBadge>
      <AppButton v-if="card" size="sm" variant="secondary" :disabled="disabled" @click="copy">复制纯文本</AppButton>
    </div>
    <template v-if="card">
      <p class="text-caption">{{ card.subject }} · {{ card.teacher }} · {{ card.topic }}</p>
      <label v-for="section in card.sections" :key="section.h">
        <strong>{{ section.h }}</strong>
        <textarea v-if="editable" v-model="section.t" class="form-textarea" rows="2" :disabled="disabled" />
        <p v-else>{{ section.t }}</p>
      </label>
      <label>
        <strong>鼓励寄语</strong>
        <textarea v-if="editable" v-model="card.encourage" class="form-textarea" rows="2" :disabled="disabled" />
        <p v-else>{{ card.encourage }}</p>
      </label>
    </template>
    <details v-if="tags" class="internal-surface">
      <summary>内部结构化标签</summary>
      <p>知识点 · {{ tags.covered_kps.join('、') }}</p>
      <p>掌握程度 · {{ ({ mastered: '已掌握', partial: '部分掌握', weak: '薄弱', unrated: '未评级' })[tags.mastery_level] }}</p>
      <p>高亮 · {{ tags.highlights.join('、') }}</p>
      <p>卡点 · {{ tags.stuck_points.join('、') }}</p>
      <p>作业与完成情况 · {{ tags.homework_and_status }}</p>
      <p>下节重点 · {{ tags.next_lesson_focus }}</p>
    </details>
  </section>
</template>

<style scoped>
.feedback-card { display: grid; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--color-border); border-radius: var(--radius-md); }
.card-head { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
label { display: grid; gap: var(--space-1); }
p { white-space: pre-wrap; overflow-wrap: anywhere; }
details { padding: var(--space-2); }
summary { cursor: pointer; }
</style>
