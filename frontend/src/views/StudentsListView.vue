<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, RefreshCw, RotateCcw, Search, UserPlus, X } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import PageShell from '@/components/ui/PageShell.vue'
import SectionCard from '@/components/ui/SectionCard.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { STUDENTS_PAGE_SIZE, useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { STUDENT_STATUS_LABEL } from '@/utils/labels'
import { canEnrollStudent } from '@/utils/permissions'
import { STUDENT_STAGES, studentQuickFilter } from '@/utils/studentFilters'
import type { StudentListItem, StudentTodo } from '@/types/api'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const canEnroll = computed(() => canEnrollStudent(session.role))

const searchInput = ref(appData.studentFilterQ)
const gradeInput = ref(appData.studentFilterGrade)
const quickFilter = computed(() => studentQuickFilter(route.query.filter))
const subjectFilter = computed(() => typeof route.query.subject === 'string' ? route.query.subject : '')
const ownerFilter = computed(() => typeof route.query.owner === 'string' ? route.query.owner : '')
const todo = computed<StudentTodo | undefined>(() => {
  const value = route.query.todo ?? route.query.filter
  if (value === 'missing' || value === 'renewal' || value === 'paper' || value === 'feedback') {
    return value
  }
  return undefined
})
const hasRouteFilters = computed(() => Boolean(
  quickFilter.value !== 'all' || subjectFilter.value || ownerFilter.value || todo.value,
))
const hasFilters = computed(() => hasRouteFilters.value || !!searchInput.value || !!gradeInput.value)
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isSafeInteger(value) && value > 0 ? value : 1
})
const pageCount = computed(() => Math.max(1, Math.ceil(appData.studentsTotal / STUDENTS_PAGE_SIZE)))
let timer: number | null = null

function openStudent(student: StudentListItem) {
  appData.studentsScrollY = window.scrollY
  router.push({
    name: 'student-detail',
    params: { id: student.id },
    query: {
      from_filter: quickFilter.value === 'all' ? undefined : quickFilter.value,
      from_todo: todo.value,
      from_subject: subjectFilter.value || undefined,
      from_owner: ownerFilter.value || undefined,
      from_page: page.value === 1 ? undefined : page.value,
    },
    hash: todo.value === 'renewal' ? '#renewal' : undefined,
  })
}

function openPage(nextPage: number) {
  router.push({ query: { ...route.query, page: nextPage === 1 ? undefined : nextPage } })
}

function changeFilter(event: Event) {
  const { name, value } = event.target as HTMLSelectElement
  router.push({
    name: 'students',
    query: {
      ...route.query,
      filter: quickFilter.value === 'all' ? undefined : quickFilter.value,
      todo: todo.value,
      [name]: value || undefined,
      page: undefined,
    },
  })
}

function subjectLabel(subjects: StudentListItem['subjects']) {
  if (!subjects?.length) return '—'
  if (subjects.length <= 2) return subjects.join('、')
  const first = subjects.includes(subjectFilter.value) ? subjectFilter.value : subjects[0]
  return `${first}等 ${subjects.length} 科`
}

const contextHeading = computed(() => {
  if (todo.value === 'renewal') return '最低剩余课时'
  if (todo.value === 'missing') return '待办'
  return ''
})

function contextLabel(student: StudentListItem) {
  if (todo.value === 'renewal') {
    const [lowest] = student.lesson_balances
    return lowest ? `${lowest.balance} ${lowest.unit}` : '—'
  }
  return [student.missing_paper && '待收试卷', student.missing_feedback && '缺反馈'].filter(Boolean).join(' · ')
}

async function fetchList(force = true) {
  if (timer !== null) {
    window.clearTimeout(timer)
    timer = null
  }
  try {
    await appData.fetchStudents({
      q: searchInput.value.trim(),
      grade: gradeInput.value,
      page: page.value,
      quickFilter: quickFilter.value,
      todo: todo.value,
      subject: subjectFilter.value,
      owner: ownerFilter.value,
    }, force)
    if (route.name === 'students' && appData.studentsLoaded && page.value > pageCount.value) {
      await router.replace({ query: { ...route.query, page: pageCount.value > 1 ? pageCount.value : undefined } })
    }
  } catch {
    // Error handled via appData.studentsError
  }
}

function applySearch() {
  if (page.value > 1) {
    router.replace({ query: { ...route.query, page: undefined } })
  } else {
    fetchList()
  }
}

function handleSearchInput() {
  if (timer) window.clearTimeout(timer)
  timer = window.setTimeout(applySearch, 220)
}

function resetFilters() {
  searchInput.value = ''
  gradeInput.value = ''
  if (hasRouteFilters.value || page.value > 1) {
    router.push({ name: 'students' })
  } else {
    fetchList()
  }
}

onMounted(async () => {
  if (!session.me) {
    try {
      await session.loadMe()
    } catch {
      return
    }
  }
  await fetchList(true)
  if (appData.studentsScrollY > 0) {
    window.requestAnimationFrame(() => {
      window.scrollTo({ top: appData.studentsScrollY, behavior: 'auto' })
    })
  }
})

watch([quickFilter, page, todo, subjectFilter, ownerFilter], () => {
  if (route.name === 'students') fetchList(false)
})

watch(
  () => session.roleVersion,
  () => {
    if (timer) window.clearTimeout(timer)
    searchInput.value = ''
    gradeInput.value = ''
    applySearch()
  },
)

onBeforeUnmount(() => {
  if (timer) window.clearTimeout(timer)
  appData.studentsScrollY = window.scrollY
})
</script>

<template>
  <PageShell class="students-page">
    <PageHeader
      title="学生档案"
      :badge="appData.studentsLoading ? '加载中…' : `共 ${appData.studentsTotal} 名`"
    >
      <template #actions>
        <AppButton variant="secondary" size="md" :loading="appData.studentsLoading" @click="fetchList(true)">
          <RefreshCw :size="15" aria-hidden="true" />
          刷新列表
        </AppButton>
        <AppButton v-if="canEnroll" variant="primary" size="md" @click="router.push('/students/new')">
          <UserPlus :size="15" aria-hidden="true" />
          入学建档
        </AppButton>
      </template>
    </PageHeader>

    <SectionCard flush class="directory-card" aria-label="学生列表" :aria-busy="appData.studentsLoading">
      <div class="directory-toolbar" role="search" aria-label="筛选学生">
        <div class="search-field">
          <Search :size="16" class="search-field__icon" aria-hidden="true" />
          <input
            id="student-list-search"
            v-model="searchInput"
            type="text"
            class="form-input search-field__input"
            placeholder="姓名、学号、学校或班主任"
            aria-label="搜索学生姓名、学号、学校或班主任"
            aria-keyshortcuts="Control+k Meta+k"
            @input="handleSearchInput"
            @keydown.enter.prevent="applySearch"
          />
          <button
            v-if="searchInput"
            type="button"
            class="search-field__clear"
            aria-label="清空搜索词"
            @click="searchInput = ''; applySearch()"
          >
            <X :size="14" aria-hidden="true" />
          </button>
        </div>

        <select
          name="filter"
          class="form-select"
          :value="quickFilter === 'all' ? '' : quickFilter"
          aria-label="按阶段筛选"
          @change="changeFilter"
        >
          <option value="">全部阶段</option>
          <option v-for="stage in STUDENT_STAGES" :key="stage.key" :value="stage.key">
            {{ stage.label }} ({{ appData.stageCounts[stage.key] ?? 0 }})
          </option>
        </select>
        <select v-model="gradeInput" class="form-select" aria-label="按年级筛选" @change="applySearch">
          <option value="">年级</option>
          <option v-for="grade in appData.knownGrades" :key="grade" :value="grade">{{ grade }}</option>
        </select>
        <select name="subject" :value="subjectFilter" class="form-select" aria-label="按科目筛选" @change="changeFilter">
          <option value="">科目</option>
          <option v-for="subject in appData.studentSubjectOptions" :key="subject" :value="subject">{{ subject }}</option>
        </select>
        <select name="owner" :value="ownerFilter" class="form-select" aria-label="按班主任筛选" @change="changeFilter">
          <option value="">班主任</option>
          <option v-for="owner in appData.studentOwnerOptions" :key="owner" :value="owner">{{ owner }}</option>
        </select>
        <select name="todo" :value="todo ?? ''" class="form-select" aria-label="按待办筛选" @change="changeFilter">
          <option value="">待办</option>
          <option value="paper">待收试卷</option>
          <option value="feedback">缺课堂反馈</option>
          <option value="missing">待收卷或缺反馈</option>
          <option value="renewal">续课预警 ≤12 课时</option>
        </select>
        <AppButton
          class="reset-filters"
          variant="ghost"
          size="md"
          :disabled="!hasFilters"
          @click="resetFilters"
        >
          <RotateCcw :size="14" aria-hidden="true" />
          重置
        </AppButton>
      </div>

      <StatePanel
        v-if="appData.studentsLoading && !appData.studentsLoaded"
        mode="loading"
        title="正在加载学生档案…"
      />
      <StatePanel
        v-else-if="appData.studentsError"
        mode="error"
        title="学生列表加载失败"
        :description="appData.studentsError"
        @retry="fetchList(true)"
      />
      <StatePanel
        v-else-if="appData.students.length === 0"
        mode="empty"
        title="未找到匹配的学生"
        :description="hasFilters ? '请更换或重置筛选条件。' : undefined"
      />

      <template v-else>
        <div class="table-scroll desktop-table">
          <table class="data-table">
            <thead>
              <tr>
                <th>学生姓名</th>
                <th class="grade">年级</th>
                <th class="school">学校</th>
                <th>科目</th>
                <th>当前阶段</th>
                <th>班主任</th>
                <th v-if="contextHeading">{{ contextHeading }}</th>
                <th class="col-action">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="student in appData.students"
                :key="student.id"
                @click="openStudent(student)"
              >
                <td :title="`${student.name} · ${student.id}`">
                  <button type="button" class="link-btn" @click.stop="openStudent(student)">
                    {{ student.name }}
                  </button>
                  <span class="text-caption tabular-nums" style="margin-left: 6px;">{{ student.id }}</span>
                </td>
                <td>{{ student.grade }}</td>
                <td :title="student.school">{{ student.school || '—' }}</td>
                <td :title="student.subjects?.join('、')">{{ subjectLabel(student.subjects) }}</td>
                <td>
                  <AppBadge :tone="student.stage === 'enrolled' || student.stage === 'studying' ? 'success' : student.stage === 'lost' ? 'neutral' : 'primary'">
                    {{ student.stage ? STUDENT_STATUS_LABEL[student.stage] : '待确认' }}
                  </AppBadge>
                </td>
                <td :title="student.owner">{{ student.owner || '—' }}</td>
                <td v-if="contextHeading" class="tabular-nums" :title="contextLabel(student)">{{ contextLabel(student) }}</td>
                <td class="col-action">
                  <button type="button" class="view-profile" @click.stop="openStudent(student)">
                    查看档案 <ArrowRight :size="14" aria-hidden="true" />
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="mobile-student-list">
          <button
            v-for="student in appData.students"
            :key="student.id"
            type="button"
            class="mobile-student-card"
            @click="openStudent(student)"
          >
            <strong>{{ student.name }}</strong>
            <AppBadge :tone="student.stage === 'enrolled' || student.stage === 'studying' ? 'success' : student.stage === 'lost' ? 'neutral' : 'primary'">
              {{ student.stage ? STUDENT_STATUS_LABEL[student.stage] : '待确认' }}
            </AppBadge>
            <span class="text-aux">{{ student.grade }} · {{ subjectLabel(student.subjects) }} · {{ student.school }}</span>
            <span class="text-caption" aria-label="班主任">{{ student.owner }}</span>
            <span v-if="contextHeading" class="text-aux">{{ contextHeading }} · {{ contextLabel(student) }}</span>
          </button>
        </div>
        <nav v-if="pageCount > 1" class="student-pagination" aria-label="学生列表分页">
          <AppButton size="sm" variant="secondary" :disabled="page === 1" @click="openPage(page - 1)">上一页</AppButton>
          <span class="text-caption">第 {{ page }} / {{ pageCount }} 页</span>
          <AppButton size="sm" variant="secondary" :disabled="page === pageCount" @click="openPage(page + 1)">下一页</AppButton>
        </nav>
      </template>
    </SectionCard>
  </PageShell>
</template>

<style src="@/styles/modules/students-list.css" scoped></style>
