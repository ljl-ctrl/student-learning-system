<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import type { CoachSaveTargetType, CoachStudentContext } from '@/types/coach'
import { RENEWAL_OUTCOME_OPTIONS, RENEWAL_RECORD_STAGE_OPTIONS } from '@/utils/labels'

const props = defineProps<{
  open: boolean
  initialContent: string
  studentContext: CoachStudentContext | null
  saving: boolean
}>()

const emit = defineEmits<{
  close: []
  submit: [payload: {
    target_type: CoachSaveTargetType
    content: string
    channel: string
    stage: string
    outcome: string
    next_followup_date?: string
  }]
}>()

const isEnrolled = computed(() =>
  ['enrolled', 'studying'].includes(props.studentContext?.student.stage ?? ''),
)

const form = reactive({
  target_type: 'followup' as CoachSaveTargetType,
  content: '',
  channel: 'AI 谈单教练',
  stage: '续课沟通',
  outcome: '跟进中',
  next_followup_date: '',
})

watch(
  () => props.open,
  (open) => {
    if (!open) return
    form.target_type = isEnrolled.value ? 'renewal' : 'followup'
    form.content = props.initialContent.trim().slice(0, 4000)
    form.channel = 'AI 谈单教练'
    form.stage = '续课沟通'
    form.outcome = '跟进中'
    form.next_followup_date = ''
  },
)

function handleSubmit() {
  if (!form.content.trim()) return
  emit('submit', {
    target_type: form.target_type,
    content: form.content.trim(),
    channel: form.channel,
    stage: form.stage,
    outcome: form.outcome,
    next_followup_date: form.next_followup_date || undefined,
  })
}
</script>

<template>
  <AppModal :open="open" title="保存到学生跟进记录" width="560px" @close="emit('close')">
    <div class="save-form">
      <p class="text-aux save-hint">
        目标学生：<strong>{{ studentContext?.student.name }}（{{ studentContext?.student.id }}）</strong>
        · 当前状态：{{ studentContext?.student.stage_label || '待确认' }}。默认仅按你的选择追加一条记录，绝不覆盖既有档案。
      </p>

      <div class="target-options" role="radiogroup" aria-label="写入位置">
        <label class="target-radio" :class="{ 'is-checked': form.target_type === 'followup' }">
          <input v-model="form.target_type" type="radio" value="followup" />
          <div>
            <strong>谈单跟进</strong>
            <span class="text-caption">写入学生详情「谈单与入学」时间线</span>
          </div>
        </label>
        <label class="target-radio" :class="{ 'is-checked': form.target_type === 'renewal' }">
          <input v-model="form.target_type" type="radio" value="renewal" />
          <div>
            <strong>续课跟进</strong>
            <span class="text-caption">写入学生详情「续课管理」记录</span>
          </div>
        </label>
      </div>

      <div v-if="form.target_type === 'followup'" class="two-col">
        <label class="field">
          <span class="field__label">跟进渠道</span>
          <input v-model="form.channel" type="text" class="form-input" placeholder="如：AI 谈单教练 / 微信" />
        </label>
        <label class="field">
          <span class="field__label">下次跟进日期（选填）</span>
          <input v-model="form.next_followup_date" type="date" class="form-input tabular-nums" />
        </label>
      </div>

      <div v-else class="two-col">
        <label class="field">
          <span class="field__label">续课阶段</span>
          <select v-model="form.stage" class="form-select">
            <option v-for="option in RENEWAL_RECORD_STAGE_OPTIONS" :key="option" :value="option">{{ option }}</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">跟进结果</span>
          <select v-model="form.outcome" class="form-select">
            <option v-for="option in RENEWAL_OUTCOME_OPTIONS" :key="option" :value="option">{{ option }}</option>
          </select>
        </label>
      </div>

      <label class="field">
        <span class="field__label">跟进正文（可编辑后再保存）</span>
        <textarea v-model="form.content" class="form-textarea" rows="6" placeholder="整理后的沟通要点或下一步动作…" />
      </label>
    </div>

    <template #footer>
      <AppButton variant="secondary" size="md" :disabled="saving" @click="emit('close')">取消</AppButton>
      <AppButton
        variant="primary"
        size="md"
        :loading="saving"
        :disabled="!form.content.trim()"
        @click="handleSubmit"
      >
        确认写入
      </AppButton>
    </template>
  </AppModal>
</template>

<style scoped>
.save-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.save-hint {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border-subtle);
}

.target-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
}

.target-radio {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  cursor: pointer;
  transition: all var(--transition-fast);
}

.target-radio div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.target-radio.is-checked {
  border-color: var(--color-primary);
  background: var(--color-primary-soft);
}

.target-radio input {
  margin-top: 3px;
  accent-color: var(--color-primary);
}

.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field__label {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}
</style>
