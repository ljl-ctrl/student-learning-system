<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import { api } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { StudentDetail, StudentStatus } from '@/types/api'
import { STUDENT_STATUS_LABEL } from '@/utils/labels'
import { STUDENT_STAGES } from '@/utils/studentFilters'

const props = withDefaults(defineProps<{
  student: StudentDetail
  compact?: boolean
}>(), {
  compact: false,
})
const emit = defineEmits<{ saved: [student: StudentDetail] }>()
const toast = useToastStore()
const target = ref<StudentStatus | null>(null)
const transferTo = ref('')
const saving = ref(false)
const transferOnly = computed(() => props.student.stage === 'enrolled' && target.value === 'enrolled')
const targets = computed(() => Object.entries(props.student.transfer_targets ?? {}))
const historicalStage = computed(() => {
  if (!props.student.stage || STUDENT_STAGES.some(stage => stage.key === props.student.stage)) return null
  return { key: props.student.stage, label: STUDENT_STATUS_LABEL[props.student.stage] ?? '历史阶段' }
})

watch(() => props.student.stage, () => { target.value = null })

function choose(event: Event) {
  const select = event.target as HTMLSelectElement
  if (saving.value || !props.student.can_manage_stage || select.value === props.student.stage) return
  target.value = select.value as StudentStatus
  select.value = props.student.stage ?? ''
  transferTo.value = ''
  if (target.value !== 'lost' && target.value !== 'enrolled') void confirm()
}

async function confirm() {
  if (!target.value || saving.value) return
  const student = props.student
  saving.value = true
  try {
    const updated = await api.changeStudentStage(student.id, {
      expected_stage: student.stage ?? null,
      target: target.value,
      confirm_baseline: target.value === 'enrolled' && !transferOnly.value,
      transfer_to: transferTo.value || undefined,
    })
    target.value = null
    toast.success(transferTo.value ? `已交接给${updated.owner}` : '学生阶段已更新')
    emit('saved', updated)
  } catch (err) {
    target.value = null
    toast.danger(err instanceof Error ? err.message : '更新学生阶段失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="stage-control" :class="{ 'stage-control--compact': compact }">
    <label class="stage-field" :class="{ 'stage-field--compact': compact }">
      <span v-if="!compact" class="text-caption">当前阶段</span>
      <select class="form-select stage-select" :class="{ 'stage-select--compact': compact }" aria-label="当前阶段" :value="student.stage ?? ''"
        :disabled="!student.can_manage_stage || saving" @change="choose">
        <option v-if="!student.stage" value="" disabled>请选择阶段</option>
        <option v-if="historicalStage" :value="historicalStage.key">{{ historicalStage.label }}（历史记录）</option>
        <option v-for="stage in STUDENT_STAGES" :key="stage.key" :value="stage.key">{{ stage.label }}</option>
      </select>
    </label>
    <p v-if="student.stage_review" class="text-caption">{{ student.stage_review }}</p>
    <p v-if="!student.can_manage_stage" class="text-caption">由负责人或管理人员确认阶段变更。</p>
    <AppButton v-if="student.stage === 'enrolled' && targets.length" variant="secondary" size="sm"
      @click="transferTo = ''; target = 'enrolled'">交接班主任</AppButton>
    <AppModal :open="target === 'lost' || target === 'enrolled'" :title="transferOnly ? '交接班主任' : '确认学生阶段'" @close="!saving && (target = null)">
      <div v-if="target" class="stage-field">
        <p v-if="!transferOnly">确认将{{ student.name }}的阶段改为「{{ STUDENT_STATUS_LABEL[target] }}」？</p>
        <p v-if="target === 'lost'" class="text-aux">将停止招生跟进，保留全部档案。重新咨询时可选择「咨询中」。</p>
        <template v-if="target === 'enrolled'">
          <p v-if="!transferOnly" class="text-aux">确认后清除招生跟进日期并保存当前学生资料。后续测评可继续单独新增。</p>
          <label v-if="targets.length" class="stage-field">
            <span>交接给同校区负责人</span>
            <select v-model="transferTo" class="form-select">
              <option value="" :disabled="transferOnly">{{ transferOnly ? '请选择接收人' : '暂不交接，保留当前负责人' }}</option>
              <option v-for="[id, name] in targets" :key="id" :value="id">{{ name }}</option>
            </select>
          </label>
        </template>
      </div>
      <template #footer>
        <AppButton variant="secondary" :disabled="saving" @click="target = null">取消</AppButton>
        <AppButton variant="primary" :loading="saving" :disabled="transferOnly && !transferTo" @click="confirm">
          {{ transferOnly ? '确认交接' : target === 'enrolled' ? '确认成交' : target === 'lost' ? '确认流失' : '确认变更' }}
        </AppButton>
      </template>
    </AppModal>
  </div>
</template>

<style scoped>
.stage-control { display: grid; gap: var(--space-2); }
.stage-control--compact { display: inline-flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.stage-field { display: grid; gap: var(--space-2); }
.stage-field--compact { display: inline-flex; gap: 0; }
.stage-select--compact {
  width: auto;
  min-width: 92px;
  border-radius: var(--radius-pill);
  border-color: var(--color-primary-border);
  background: var(--color-primary-soft);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
  padding-block: 5px;
}
</style>
