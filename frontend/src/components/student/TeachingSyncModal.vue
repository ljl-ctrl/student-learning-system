<script setup lang="ts">
import AppModal from '@/components/ui/AppModal.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { PlanSuggestion } from '@/types/teachingPlan'

defineProps<{ studentId: string; suggestion: PlanSuggestion }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <AppModal :open="true" title="课堂总结 · AI 教学计划关联" width="680px" @close="emit('close')">
    <p class="text-aux">关联关系由后端 AI 自动匹配并存库，当前页面仅展示匹配结果。</p>
    <div v-if="suggestion.candidates.length" class="readonly-list">
      <div v-for="item in suggestion.candidates" :key="item.plan_item_id" class="readonly-row">
        <strong>{{ item.plan_title ? `[${item.plan_title}] ` : '' }}#{{ item.seq }} {{ item.topic }}</strong>
        <span>{{ item.relation_type === 'review_consolidate' ? '巩固验收' : item.relation_type === 'new_lesson' ? '本节新授' : '已匹配' }}</span>
      </div>
    </div>
    <p v-else class="text-aux">当前没有匹配到教学计划课次。</p>
    <template #footer><AppButton @click="emit('close')">关闭</AppButton></template>
  </AppModal>
</template>

<style scoped>
.readonly-list { display: grid; gap: 8px; margin: 14px 0; }
.readonly-row { display: flex; justify-content: space-between; gap: 12px; padding: 10px 12px; border: 1px solid var(--color-border); border-radius: 8px; }
</style>
