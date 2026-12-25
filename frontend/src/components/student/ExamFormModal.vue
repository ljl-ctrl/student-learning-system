<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import { api } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { ExamInput, ExamItem, ExamType } from '@/types/api'
import { EXAM_TYPE_LABEL } from '@/utils/labels'
import { makeIdempotencyKey } from '@/utils/sourceLinks'

const props = defineProps<{
  open: boolean
  today: string
  exam?: ExamItem | null
  defaults?: { grade: string; school: string; subjects: string[] }
}>()
const emit = defineEmits<{ close: []; saved: [] }>()
const toast = useToastStore()
const creatingExam = ref(false)
const examForm = reactive<ExamInput>({
  title: '',
  exam_type: 'monthly',
  exam_date: '',
  academic_year: '',
  region: '',
  school: '',
  grade: '初二',
  subjects: [],
})
const examSubjectsText = ref('')

function defaultAcademicYear(baseDate: string) {
  const year = Number(baseDate.slice(0, 4))
  const start = Number(baseDate.slice(5, 7)) >= 8 ? year : year - 1
  return baseDate ? `${start}-${start + 1}` : ''
}

watch(() => [props.open, props.exam] as const, ([open, exam]) => {
  if (!open) return
  Object.assign(examForm, {
    title: exam?.title ?? '',
    exam_type: exam?.exam_type ?? 'monthly',
    exam_date: exam?.exam_date ?? props.today,
    academic_year: exam?.academic_year ?? defaultAcademicYear(props.today),
    region: exam?.region ?? '',
    school: exam?.school ?? props.defaults?.school ?? '',
    grade: exam?.grade ?? props.defaults?.grade ?? '初二',
  })
  examSubjectsText.value = (exam?.subjects ?? props.defaults?.subjects ?? ['数学', '物理']).join('、')
}, { immediate: true })

async function handleSaveExam() {
  if (!examForm.title.trim() || !examForm.exam_date) {
    toast.warning('请填写考试名称与考试日期')
    return
  }
  creatingExam.value = true
  try {
    const subjects = [...new Set(examSubjectsText.value.split(/[,，、\s]+/).filter(Boolean))]
    const payload: ExamInput = {
      ...examForm,
      title: examForm.title.trim(),
      subjects: subjects.length > 0 ? subjects : ['数学'],
    }
    if (props.exam) {
      await api.updateExam(props.exam.id, payload)
      toast.success('已更新考试日历节点')
    } else {
      await api.createExam(payload, makeIdempotencyKey('exam'))
      toast.success('已新增考试日历节点')
    }
    emit('saved')
    emit('close')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存考试失败')
  } finally {
    creatingExam.value = false
  }
}
</script>

<template>
<AppModal :open="open" :title="exam ? '调整考试节点' : '新增考试节点'" @close="emit('close')">
  <div class="modal-form">
    <label class="field">
      <span class="field__label">考试名称</span>
      <input v-model="examForm.title" type="text" class="form-input" placeholder="如：12 月月考" />
    </label>
    <div class="form-row-2">
      <label class="field">
        <span class="field__label">考试类型</span>
        <select v-model="examForm.exam_type" class="form-select">
          <option v-for="(label, val) in EXAM_TYPE_LABEL" :key="val" :value="val as ExamType">{{ label }}</option>
        </select>
      </label>
      <label class="field">
        <span class="field__label">考试日期</span>
        <input v-model="examForm.exam_date" type="date" class="form-input" />
      </label>
    </div>
    <div class="form-row-2">
      <label class="field">
        <span class="field__label">学年</span>
        <input v-model="examForm.academic_year" type="text" class="form-input" placeholder="如：2026-2027" />
      </label>
      <label class="field">
        <span class="field__label">年级</span>
        <input v-model="examForm.grade" type="text" class="form-input" />
      </label>
    </div>
    <div class="form-row-2">
      <label class="field">
        <span class="field__label">地区</span>
        <input v-model="examForm.region" type="text" class="form-input" placeholder="选填，如：海淀区" />
      </label>
      <label class="field">
        <span class="field__label">适用学校</span>
        <input v-model="examForm.school" type="text" class="form-input" placeholder="选填，留空为通用" />
      </label>
    </div>
    <label class="field">
      <span class="field__label">科目（逗号分隔）</span>
      <input v-model="examSubjectsText" type="text" class="form-input" />
    </label>
  </div>
  <template #footer>
    <AppButton variant="secondary" @click="emit('close')">取消</AppButton>
    <AppButton variant="primary" :loading="creatingExam" @click="handleSaveExam">
      {{ exam ? '保存调整' : '创建' }}
    </AppButton>
  </template>
</AppModal>
</template>

<style scoped>
.modal-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.form-row-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.field__label {
  font-size: var(--font-size-aux);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}

@media (max-width: 767px) {
  .form-row-2 {
    grid-template-columns: 1fr;
  }
}
</style>
