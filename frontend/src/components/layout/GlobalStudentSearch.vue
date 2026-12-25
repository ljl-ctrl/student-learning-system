<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Search, UserRound, X } from 'lucide-vue-next'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import type { StudentSummary } from '@/types/api'

import { STUDENT_STATUS_LABEL } from '@/utils/labels'

const router = useRouter()
const session = useSessionStore()

const rootRef = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLInputElement | null>(null)
const query = ref('')
const results = ref<StudentSummary[]>([])
const open = ref(false)
const loading = ref(false)
const error = ref<string | null>(null)
const activeIndex = ref(-1)

let timer: number | null = null
let requestSeq = 0

async function performSearch(term: string) {
  const seq = ++requestSeq
  loading.value = true
  error.value = null
  try {
    const res = await api.getStudents({ q: term.trim(), page: 1, page_size: 8 })
    if (seq !== requestSeq) return
    results.value = res.items
    activeIndex.value = res.items.length > 0 ? 0 : -1
  } catch (err) {
    if (seq !== requestSeq) return
    results.value = []
    error.value = err instanceof Error ? err.message : '检索失败'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

watch(query, (val) => {
  if (!open.value) return
  if (timer) window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    performSearch(val)
  }, 180)
})

watch(
  () => session.roleVersion,
  () => {
    query.value = ''
    results.value = []
    open.value = false
    error.value = null
  },
)

function handleFocus() {
  open.value = true
  performSearch(query.value)
}

function selectStudent(student: StudentSummary) {
  open.value = false
  query.value = ''
  router.push(`/students/${encodeURIComponent(student.id)}`)
}

function clearQuery() {
  query.value = ''
  performSearch('')
}

function handleKeydown(event: KeyboardEvent) {
  if (!open.value) {
    if (event.key === 'ArrowDown' || event.key === 'Enter') {
      open.value = true
      performSearch(query.value)
    }
    return
  }
  if (event.key === 'Escape') {
    open.value = false
    return
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    if (results.value.length > 0) {
      activeIndex.value = (activeIndex.value + 1) % results.value.length
    }
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    if (results.value.length > 0) {
      activeIndex.value = (activeIndex.value - 1 + results.value.length) % results.value.length
    }
  } else if (event.key === 'Enter' && activeIndex.value >= 0) {
    const target = results.value[activeIndex.value]
    if (target) {
      event.preventDefault()
      selectStudent(target)
    }
  }
}

function onClickOutside(event: MouseEvent) {
  if (rootRef.value && !rootRef.value.contains(event.target as Node)) {
    open.value = false
  }
}

onMounted(() => {
  document.addEventListener('click', onClickOutside)
})

function focusInput() {
  inputRef.value?.focus()
  inputRef.value?.select()
  open.value = true
  performSearch(query.value)
}

defineExpose({ focusInput })

onBeforeUnmount(() => {
  document.removeEventListener('click', onClickOutside)
  if (timer) window.clearTimeout(timer)
})
</script>

<template>
  <div ref="rootRef" class="quick-search">
    <div class="quick-search__input-wrap">
      <Search :size="15" class="quick-search__icon" aria-hidden="true" />
      <input
        ref="inputRef"
        v-model="query"
        type="text"
        class="quick-search__input"
        placeholder="搜索学生姓名或学号… (Ctrl+K)"
        aria-label="全局学生快捷搜索"
        autocomplete="off"
        @focus="handleFocus"
        @keydown="handleKeydown"
      />
      <button
        v-if="query"
        type="button"
        class="quick-search__clear"
        aria-label="清空搜索"
        @click="clearQuery"
      >
        <X :size="14" aria-hidden="true" />
      </button>
    </div>

    <div v-if="open" class="quick-search__dropdown" role="listbox" aria-label="学生检索结果">
      <div v-if="loading" class="quick-search__hint">正在检索…</div>
      <div v-else-if="error" class="quick-search__hint is-error">
        <span>{{ error }}</span>
        <button type="button" class="quick-search__retry" @click="performSearch(query)">重试</button>
      </div>
      <div v-else-if="results.length === 0" class="quick-search__hint">未找到匹配学生</div>
      <button
        v-for="(item, idx) in results"
        :key="item.id"
        type="button"
        role="option"
        :aria-selected="idx === activeIndex"
        class="quick-search__option"
        :class="{ 'is-active': idx === activeIndex }"
        @mouseenter="activeIndex = idx"
        @click="selectStudent(item)"
      >
        <UserRound :size="15" class="quick-search__option-icon" aria-hidden="true" />
        <div class="quick-search__option-main">
          <span class="quick-search__name">{{ item.name }}</span>
          <span class="quick-search__meta">{{ item.id }} · {{ item.grade }} · {{ item.school }}</span>
        </div>
        <span v-if="item.status" class="quick-search__status">{{ STUDENT_STATUS_LABEL[item.status] }}</span>
        <span v-if="item.task_count > 0" class="quick-search__count">{{ item.task_count }} 待办</span>
      </button>
    </div>
  </div>
</template>

<style src="@/styles/modules/global-student-search.css" scoped></style>
