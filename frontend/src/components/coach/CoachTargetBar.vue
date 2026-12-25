<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronDown, ChevronUp, FileText, Search, Sparkles, UserCheck, Users } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { StudentListItem } from '@/types/api'
import type { CoachStudentContext, CoachTargetMode } from '@/types/coach'

const props = defineProps<{
  targetMode: CoachTargetMode
  students: StudentListItem[]
  selectedStudentId: string | null
  studentContext: CoachStudentContext | null
  contextLoading: boolean
  contextError: string
  useKb: boolean
}>()

const emit = defineEmits<{
  'update:targetMode': [mode: CoachTargetMode]
  'select-student': [studentId: string]
  'update:useKb': [value: boolean]
  'apply-to-drill': []
}>()

const keyword = ref('')
const dropdownOpen = ref(false)
const briefExpanded = ref(false)

const filteredStudents = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return props.students.slice(0, 40)
  return props.students
    .filter((s) => `${s.name} ${s.id} ${s.grade || ''} ${s.school || ''} ${s.owner || ''}`.toLowerCase().includes(q))
    .slice(0, 40)
})

const selectedStudent = computed(
  () => props.students.find((s) => s.id === props.selectedStudentId) ?? null,
)

watch(
  () => props.selectedStudentId,
  (id) => {
    if (!id) briefExpanded.value = false
  },
)

function pickStudent(s: StudentListItem) {
  keyword.value = ''
  dropdownOpen.value = false
  emit('select-student', s.id)
}

function handleBlur() {
  window.setTimeout(() => {
    dropdownOpen.value = false
  }, 180)
}
</script>

<template>
  <section class="surface-card target-bar">
    <div class="target-bar__row">
      <div class="mode-switch" role="group" aria-label="分析对象模式切换">
        <button
          type="button"
          class="mode-switch__btn"
          :class="{ 'is-active': targetMode === 'real' }"
          @click="emit('update:targetMode', 'real')"
        >
          <UserCheck :size="15" aria-hidden="true" />
          真实学生模式
        </button>
        <button
          type="button"
          class="mode-switch__btn"
          :class="{ 'is-active': targetMode === 'virtual' }"
          @click="emit('update:targetMode', 'virtual')"
        >
          <Users :size="15" aria-hidden="true" />
          虚拟角色模式
        </button>
      </div>

      <div v-if="targetMode === 'real'" class="student-picker">
        <div class="student-picker__input-wrap">
          <Search :size="15" class="student-picker__icon" aria-hidden="true" />
          <input
            v-model="keyword"
            type="text"
            class="form-input student-picker__input"
            :placeholder="selectedStudent ? `当前：${selectedStudent.name}（${selectedStudent.id}）— 输入搜索切换` : '搜索并选择学生（如 S001 小禾）'"
            aria-label="搜索真实学生"
            @focus="dropdownOpen = true"
            @blur="handleBlur"
          />
          <div v-if="dropdownOpen" class="student-picker__menu surface-card">
            <p v-if="!filteredStudents.length" class="student-picker__empty text-caption">未找到匹配学生</p>
            <button
              v-for="s in filteredStudents"
              :key="s.id"
              type="button"
              class="student-picker__option"
              :class="{ 'is-selected': s.id === selectedStudentId }"
              @mousedown.prevent="pickStudent(s)"
            >
              <strong>{{ s.name }}</strong>
              <span class="text-caption tabular-nums">{{ s.id }} · {{ s.grade }} · {{ s.campus }}</span>
            </button>
          </div>
        </div>
        <AppButton
          v-if="studentContext"
          size="sm"
          variant="soft"
          @click="briefExpanded = !briefExpanded"
        >
          <FileText :size="14" aria-hidden="true" />
          档案摘要
          <ChevronUp v-if="briefExpanded" :size="14" aria-hidden="true" />
          <ChevronDown v-else :size="14" aria-hidden="true" />
        </AppButton>
        <AppButton
          v-if="studentContext"
          size="sm"
          variant="secondary"
          @click="emit('apply-to-drill')"
        >
          带入陪练案例
        </AppButton>
      </div>

      <div v-else class="virtual-hint text-aux">
        <AppBadge tone="primary">只读练习</AppBadge>
        <span>使用内置典型家长预设或自定义案例，不影响任何真实学生档案。</span>
      </div>

      <div class="target-bar__tools">
        <label class="kb-toggle" title="开启后每次对话自动检索 133 篇谈单知识库 Top 3 切片作为参考">
          <input
            type="checkbox"
            :checked="useKb"
            @change="emit('update:useKb', ($event.target as HTMLInputElement).checked)"
          />
          <Sparkles :size="14" aria-hidden="true" />
          <span>引用知识库</span>
        </label>
      </div>
    </div>

    <div v-if="targetMode === 'real' && contextLoading" class="context-state text-aux">
      正在只读聚合学生档案上下文…
    </div>
    <div v-else-if="targetMode === 'real' && contextError" class="context-state context-state--err text-aux">
      {{ contextError }}
    </div>
    <div v-else-if="targetMode === 'real' && studentContext" class="context-summary-strip">
      <div class="context-chips">
        <AppBadge tone="success">只读已连接</AppBadge>
        <span class="text-caption tabular-nums">
          {{ studentContext.student.name }}（{{ studentContext.student.id }}）· {{ studentContext.student.grade }} · {{ studentContext.student.stage_label }}
        </span>
        <span class="text-caption tabular-nums">
          课包 {{ studentContext.counts.packages }} · 考试 {{ studentContext.counts.exams }} · 课堂 {{ studentContext.counts.lessons }} · 跟进 {{ studentContext.counts.followups }} · 家长会 {{ studentContext.counts.parent_meetings }}
        </span>
        <AppBadge v-if="studentContext.truncated" tone="warning">已按上限裁剪</AppBadge>
      </div>
      <div v-if="briefExpanded" class="context-brief-box">
        <p v-if="studentContext.truncated_note" class="text-caption context-brief-note">
          {{ studentContext.truncated_note }}
        </p>
        <pre class="context-brief-pre">{{ studentContext.brief_text }}</pre>
      </div>
    </div>
  </section>
</template>

<style src="@/styles/modules/coach-target-bar.css" scoped></style>
