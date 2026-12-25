import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/api/client'
import type {
  Lesson,
  StudentDetail,
  StudentListItem,
  StudentQuickFilter,
  StudentTodo,
  Task,
  TimelineEvent,
} from '@/types/api'

export const STUDENTS_PAGE_SIZE = 100

export const useAppDataStore = defineStore('appData', () => {
  const tasks = ref<Task[]>([])
  const tasksLoaded = ref(false)
  const tasksLoading = ref(false)
  const tasksError = ref<string | null>(null)

  const students = ref<StudentListItem[]>([])
  const studentsTotal = ref(0)
  const studentsLoaded = ref(false)
  const studentsLoading = ref(false)
  const studentsError = ref<string | null>(null)
  const stageCounts = ref<Partial<Record<StudentQuickFilter, number>>>({})
  const studentOwnerOptions = ref<string[]>([])
  const studentSubjectOptions = ref<string[]>([])
  let studentsTodo: StudentTodo | undefined
  let studentsSubject = ''
  let studentsOwner = ''
  let studentsRequest = 0
  let studentsPage = 1
  let studentsQuickFilter: StudentQuickFilter | undefined

  // Preserved UI filter & scroll state (cleared on role switch)
  const studentFilterQ = ref('')
  const studentFilterGrade = ref('')
  const knownGrades = ref<string[]>([])
  const workbenchStage = ref<StudentQuickFilter>('all')
  const workbenchPage = ref(1)
  const workbenchScrollY = ref(0)
  const studentsScrollY = ref(0)
  const selectedTaskId = ref<string | null>(null)

  const studentDetails = ref<Record<string, StudentDetail>>({})
  const studentTimelines = ref<Record<string, TimelineEvent[]>>({})
  const lessons = ref<Record<string, Lesson>>({})

  function resetAll() {
    ++studentsRequest
    tasks.value = []
    tasksLoaded.value = false
    tasksLoading.value = false
    tasksError.value = null

    students.value = []
    studentsTotal.value = 0
    stageCounts.value = {}
    studentOwnerOptions.value = []
    studentSubjectOptions.value = []
    studentsLoaded.value = false
    studentsLoading.value = false
    studentsError.value = null

    studentFilterQ.value = ''
    studentFilterGrade.value = ''
    knownGrades.value = []
    workbenchStage.value = 'all'
    workbenchPage.value = 1
    workbenchScrollY.value = 0
    studentsScrollY.value = 0
    selectedTaskId.value = null

    studentDetails.value = {}
    studentTimelines.value = {}
    lessons.value = {}
  }

  async function fetchTasks(force = false) {
    if (tasksLoaded.value && !force) return tasks.value
    tasksLoading.value = true
    tasksError.value = null
    try {
      const res = await api.getTasks()
      tasks.value = res.items
      tasksLoaded.value = true
      if (selectedTaskId.value && !res.items.some((t) => t.id === selectedTaskId.value)) {
        selectedTaskId.value = res.items[0]?.id ?? null
      } else if (!selectedTaskId.value && res.items.length > 0) {
        selectedTaskId.value = res.items[0].id
      }
      return tasks.value
    } catch (err) {
      tasksError.value = err instanceof Error ? err.message : '加载待办失败'
      throw err
    } finally {
      tasksLoading.value = false
    }
  }

  async function fetchStudents(params: {
    q?: string
    grade?: string
    page?: number
    quickFilter?: StudentQuickFilter
    todo?: StudentTodo
    subject?: string
    owner?: string
  } = {}, force = false) {
    const q = params.q ?? studentFilterQ.value
    const grade = params.grade ?? studentFilterGrade.value
    const { page = 1, quickFilter, todo, subject = '', owner = '' } = params
    const filterChanged = q !== studentFilterQ.value || grade !== studentFilterGrade.value
      || page !== studentsPage || quickFilter !== studentsQuickFilter || todo !== studentsTodo
      || subject !== studentsSubject || owner !== studentsOwner
    if (studentsLoaded.value && !filterChanged && !force) return students.value

    const request = ++studentsRequest
    studentsPage = page
    studentsQuickFilter = quickFilter
    studentsTodo = todo
    studentsSubject = subject
    studentsOwner = owner
    studentFilterQ.value = q
    studentFilterGrade.value = grade
    studentsLoaded.value = false
    studentsLoading.value = true
    studentsError.value = null
    try {
      const res = await api.getStudents({
        q,
        grade,
        page,
        page_size: STUDENTS_PAGE_SIZE,
        quick_filter: quickFilter,
        todo,
        subject,
        owner,
      })
      if (request !== studentsRequest) return []
      students.value = res.items
      studentsTotal.value = res.total
      stageCounts.value = res.stage_counts ?? {}
      studentOwnerOptions.value = res.owner_options ?? []
      studentSubjectOptions.value = res.subject_options ?? []
      studentsLoaded.value = true
      knownGrades.value = res.grade_options ?? []
      return students.value
    } catch (err) {
      if (request === studentsRequest) {
        studentsError.value = err instanceof Error ? err.message : '加载学生列表失败'
      }
      throw err
    } finally {
      if (request === studentsRequest) studentsLoading.value = false
    }
  }

  async function fetchStudentDetail(studentId: string, force = false) {
    if (studentDetails.value[studentId] && !force) {
      return studentDetails.value[studentId]
    }
    const detail = await api.getStudentDetail(studentId)
    studentDetails.value = { ...studentDetails.value, [studentId]: detail }
    return detail
  }

  async function fetchStudentTimeline(studentId: string, force = false) {
    if (studentTimelines.value[studentId] && !force) {
      return studentTimelines.value[studentId]
    }
    const res = await api.getStudentTimeline(studentId, 1, 100)
    studentTimelines.value = { ...studentTimelines.value, [studentId]: res.items }
    return res.items
  }

  async function fetchLesson(lessonId: string, force = false) {
    if (lessons.value[lessonId] && !force) {
      return lessons.value[lessonId]
    }
    const lesson = await api.getLesson(lessonId)
    lessons.value = { ...lessons.value, [lessonId]: lesson }
    return lesson
  }

  function invalidateStudent(studentId: string) {
    tasksLoaded.value = false
    studentsLoaded.value = false
    const nextDetails = { ...studentDetails.value }
    delete nextDetails[studentId]
    studentDetails.value = nextDetails

    const nextTimelines = { ...studentTimelines.value }
    delete nextTimelines[studentId]
    studentTimelines.value = nextTimelines
  }

  function invalidateLists() {
    tasksLoaded.value = false
    studentsLoaded.value = false
  }

  function invalidateAfterFeedback(lessonId: string, studentId: string) {
    invalidateStudent(studentId)
    const nextLessons = { ...lessons.value }
    delete nextLessons[lessonId]
    lessons.value = nextLessons
  }

  return {
    tasks,
    tasksLoaded,
    tasksLoading,
    tasksError,
    students,
    studentsTotal,
    stageCounts,
    studentOwnerOptions,
    studentSubjectOptions,
    studentsLoaded,
    studentsLoading,
    studentsError,
    studentFilterQ,
    studentFilterGrade,
    knownGrades,
    workbenchStage,
    workbenchPage,
    workbenchScrollY,
    studentsScrollY,
    selectedTaskId,
    studentDetails,
    studentTimelines,
    lessons,
    resetAll,
    fetchTasks,
    fetchStudents,
    fetchStudentDetail,
    fetchStudentTimeline,
    fetchLesson,
    invalidateStudent,
    invalidateLists,
    invalidateAfterFeedback,
  }
})
