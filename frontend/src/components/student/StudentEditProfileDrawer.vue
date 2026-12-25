<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRecordDeletion } from './useRecordDeletion'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { StudentDetail, StudentPatchInput } from '@/types/api'
import { DEFAULT_SUBJECTS } from '@/utils/labels'

const props = defineProps<{
  open: boolean
  detail: StudentDetail | null
  campusLocked?: string | null
}>()

const emit = defineEmits<{
  close: []
  saved: [detail: StudentDetail]
  deleted: []
}>()

const toast = useToastStore()
const session = useSessionStore()
const saving = ref(false)
const { deleting, remove } = useRecordDeletion(() => props.detail?.id ?? '')
const customSubject = ref('')

const form = reactive({
  name: '',
  gender: '',
  grade: '',
  school: '',
  campus: '',
  guardian_name: '',
  guardian_phone: '',
  owner: '',
  consultant: '',
  source: '',
  textbook: '',
  next_followup_date: '',
  core_needs: '',
  habit_observation: '',
  communication_preference: '',
  notes: '',
  subjects: [] as string[],
})

function syncFromDetail() {
  const d = props.detail
  if (!d) return
  form.name = d.name ?? ''
  form.gender = d.gender ?? ''
  form.grade = d.grade ?? ''
  form.school = d.school ?? ''
  form.campus = d.campus ?? ''
  form.guardian_name = d.guardian_name ?? ''
  form.guardian_phone = d.guardian_phone ?? ''
  form.owner = d.owner ?? ''
  form.consultant = d.consultant ?? ''
  form.source = d.source ?? ''
  form.textbook = d.textbook ?? ''
  form.next_followup_date = d.next_followup_date ?? ''
  form.core_needs = d.core_needs ?? ''
  form.habit_observation = String(d.current_habits_personality?.note ?? '')
  form.communication_preference = String(d.current_habits_personality?.communication_preference ?? '')
  form.notes = d.notes ?? ''
  form.subjects = d.subjects ? [...d.subjects] : []
  customSubject.value = ''
}

watch(
  () => [props.open, props.detail?.id],
  ([isOpen]) => {
    if (isOpen) syncFromDetail()
  },
  { immediate: true },
)

function toggleSubject(subject: string) {
  const idx = form.subjects.indexOf(subject)
  if (idx >= 0) form.subjects.splice(idx, 1)
  else form.subjects.push(subject)
}

function addCustomSubject() {
  const val = customSubject.value.trim()
  if (!val) return
  if (!form.subjects.includes(val)) form.subjects.push(val)
  customSubject.value = ''
}

async function handleDelete() {
  const id = props.detail?.id
  if (!id || saving.value) return
  if (await remove('student', '学生「' + props.detail.name + '」及其全部关联记录', () => api.deleteStudent(id))) {
    emit('deleted')
    emit('close')
  }
}

async function handleSubmit() {
  if (!props.detail) return
  if (!form.name.trim() || !form.grade.trim() || !form.school.trim() || !form.owner.trim()) {
    toast.warning('姓名、年级、学校和班主任不能为空')
    return
  }
  saving.value = true
  try {
    const payload: StudentPatchInput = {
      name: form.name.trim(),
      gender: form.gender.trim() || null,
      grade: form.grade.trim(),
      school: form.school.trim(),
      campus: props.campusLocked ? props.campusLocked : form.campus.trim() || props.detail.campus,
      subjects: form.subjects,
      guardian_name: form.guardian_name.trim() || null,
      guardian_phone: form.guardian_phone.trim() || null,
      owner: form.owner.trim(),
      consultant: form.consultant.trim() || null,
      source: form.source.trim() || null,
      textbook: form.textbook.trim() || null,
      next_followup_date: form.next_followup_date.trim() || null,
      core_needs: form.core_needs.trim() || null,
      ...(form.habit_observation !== String(props.detail.current_habits_personality?.note ?? '')
        || form.communication_preference !== String(props.detail.current_habits_personality?.communication_preference ?? '')
        ? { habits_personality: { note: form.habit_observation.trim(), communication_preference: form.communication_preference.trim() } }
        : {}),
      notes: form.notes.trim() || null,
    }
    const updated = await api.updateStudentProfile(props.detail.id, payload)
    toast.success('已保存学生基础资料')
    emit('saved', updated)
    emit('close')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存基础资料失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AppDrawer
    :open="open"
    title="编辑学生基础资料"
    width="560px"
    @close="emit('close')"
  >
    <form class="edit-form" @submit.prevent="handleSubmit">
      <div class="field-grid">
        <label class="field">
          <span class="field__label">学生姓名 *</span>
          <input v-model="form.name" type="text" class="form-input" required />
        </label>
        <label class="field">
          <span class="field__label">性别</span>
          <select v-model="form.gender" class="form-select">
            <option value="">未填写</option>
            <option value="男">男</option>
            <option value="女">女</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">年级 *</span>
          <input v-model="form.grade" type="text" class="form-input" placeholder="如：初二" required />
        </label>
        <label class="field">
          <span class="field__label">学校 *</span>
          <input v-model="form.school" type="text" class="form-input" required />
        </label>
        <label class="field">
          <span class="field__label">所属校区 *</span>
          <input
            v-model="form.campus"
            type="text"
            class="form-input"
            :disabled="Boolean(campusLocked) || ['homeroom', 'consultant'].includes(session.role)"
            required
          />
        </label>
        <label class="field">
          <span class="field__label">教材版本</span>
          <input v-model="form.textbook" type="text" class="form-input" placeholder="如：人教版 / 沪科版" />
        </label>
        <label class="field">
          <span class="field__label">监护人姓名</span>
          <input v-model="form.guardian_name" type="text" class="form-input" />
        </label>
        <label class="field">
          <span class="field__label">监护人电话</span>
          <input v-model="form.guardian_phone" type="tel" class="form-input" placeholder="支持查重" />
        </label>
        <label class="field">
          <span class="field__label">班主任 *</span>
          <input v-model="form.owner" :disabled="['homeroom', 'consultant'].includes(session.role)" type="text" class="form-input" required />
        </label>
        <label class="field">
          <span class="field__label">课程顾问</span>
          <input v-model="form.consultant" type="text" class="form-input" />
        </label>
        <label class="field">
          <span class="field__label">学员来源</span>
          <input v-model="form.source" type="text" class="form-input" placeholder="如：转介绍 / 公众号 / 地推" />
        </label>
        <label class="field">
          <span class="field__label">下次跟进日期</span>
          <input v-model="form.next_followup_date" type="date" class="form-input" />
        </label>
      </div>

      <div class="field">
        <span class="field__label">报读科目</span>
        <div class="subject-chips">
          <button
            v-for="sub in DEFAULT_SUBJECTS"
            :key="sub"
            type="button"
            class="chip-btn"
            :class="{ 'is-active': form.subjects.includes(sub) }"
            @click="toggleSubject(sub)"
          >
            {{ sub }}
          </button>
          <button
            v-for="sub in form.subjects.filter((s) => !DEFAULT_SUBJECTS.includes(s))"
            :key="sub"
            type="button"
            class="chip-btn is-active"
            @click="toggleSubject(sub)"
          >
            {{ sub }} ×
          </button>
        </div>
        <div class="inline-add">
          <input
            v-model="customSubject"
            type="text"
            class="form-input"
            placeholder="添加其他科目后回车"
            @keydown.enter.prevent="addCustomSubject"
          />
          <AppButton type="button" variant="secondary" size="sm" @click="addCustomSubject">
            添加
          </AppButton>
        </div>
      </div>

      <label class="field">
        <span class="field__label">家长核心诉求</span>
        <textarea
          v-model="form.core_needs"
          class="form-textarea"
          rows="3"
          placeholder="如：希望期末数学冲到 90+，先改掉审题漏条件问题"
        />
      </label>

      <label class="field">
        <span class="field__label">习惯与性格观察</span>
        <textarea v-model="form.habit_observation" class="form-textarea" rows="2" />
      </label>
      <label class="field">
        <span class="field__label">沟通偏好</span>
        <textarea v-model="form.communication_preference" class="form-textarea" rows="2" />
      </label>
      <label class="field">
        <span class="field__label">跟进备注</span>
        <textarea
          v-model="form.notes"
          class="form-textarea"
          rows="3"
          placeholder="记录方便联系时段、竞品对比等"
        />
      </label>

      <div class="drawer-actions">
        <AppButton type="button" variant="danger" :disabled="saving" :loading="deleting === 'student'" @click="handleDelete">删除学生档案</AppButton>
        <span class="drawer-actions__spacer" />
        <AppButton type="button" variant="secondary" :disabled="!!deleting" @click="emit('close')">取消</AppButton>
        <AppButton type="submit" variant="primary" :disabled="!!deleting" :loading="saving">保存资料</AppButton>
      </div>
    </form>
  </AppDrawer>
</template>

<style scoped>
.edit-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}
.drawer-actions__spacer { flex: 1; }

.field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.field__label {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}

.subject-chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.chip-btn {
  min-height: 32px;
  padding: 0 var(--space-3);
  border-radius: var(--radius-pill);
  border: 1px solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text-secondary);
  font-size: var(--font-size-caption);
  cursor: pointer;
}

.chip-btn.is-active {
  border-color: var(--color-primary);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
}

.inline-add {
  display: flex;
  gap: var(--space-2);
  margin-top: var(--space-1);
}

.drawer-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  padding-top: var(--space-3);
  border-top: 1px solid var(--color-border-subtle);
}

@media (max-width: 639px) {
  .field-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
