import { api } from '@/api/client'
import type { ExamOverview, RenewalItem, StudentListItem, Task } from '@/types/api'

export async function loadRoster() {
  const roster: StudentListItem[] = []
  for (let page = 1; ; page++) {
    const result = await api.getStudents({ page, page_size: 100 })
    roster.push(...result.items)
    if (!result.items.length || roster.length >= result.total) return roster
  }
}

export function renewalAlerts(students: StudentListItem[], packages: RenewalItem[]) {
  const byStudent = new Map<string, RenewalItem[]>()
  for (const pkg of packages) {
    if (pkg.remaining_lessons > 12) continue
    const list = byStudent.get(pkg.student_id) ?? []
    list.push(pkg)
    byStudent.set(pkg.student_id, list)
  }
  return students.flatMap(student => {
    const list = byStudent.get(student.id)
    if (!['enrolled', 'studying'].includes(student.stage ?? '') || !list?.length) return []
    list.sort((a, b) => a.remaining_weeks - b.remaining_weeks || a.remaining_lessons - b.remaining_lessons)
    const pkg = list[0]!
    const total = pkg.total_lessons
    const used = total ? pkg.used_lessons ?? total - pkg.remaining_lessons : null
    const percent = total && used !== null ? Math.max(0, Math.min(100, Math.round(used / total * 100))) : null
    return [{ student, pkg, count: list.length, percent }]
  }).sort((a, b) => a.pkg.remaining_weeks - b.pkg.remaining_weeks || a.pkg.remaining_lessons - b.pkg.remaining_lessons)
}

export function recentPapers(students: StudentListItem[], overview: ExamOverview) {
  const roster = new Map(students.map(s => [s.id, s]))
  const exams = new Map(overview.exams.map(e => [e.id, e]))
  const today = Date.parse(overview.today)
  return overview.matrix.flatMap(row => {
    const student = roster.get(row.student_id)
    const exam = exams.get(row.exam_id)
    if (!student || !exam || !['enrolled', 'studying'].includes(student.stage ?? '')
      || (exam.school && exam.school !== student.school)) return []
    const uploaded = row.status === 'uploaded'
    // A submitted paper is evidence even if a school's actual date differs from the calendar.
    const age = (today - Date.parse(exam.exam_date)) / 86400000
    if (!uploaded && !(row.status === 'missing' && age >= 0 && age < 30)) return []
    return [{ student, exam, subject: row.subject, uploaded }]
  }).sort((a, b) => Number(b.uploaded) - Number(a.uploaded)
    || b.exam.exam_date.localeCompare(a.exam.exam_date) || a.student.school.localeCompare(b.student.school))
}

export function todayItems(students: StudentListItem[], tasks: Task[], today: string) {
  const roster = new Map(students.map(s => [s.id, s]))
  const items = tasks.flatMap(task => {
    const student = roster.get(task.student_id)
    if (!student || task.kind !== 'feedback' || task.due_on > today) return []
    return [{
      key: task.id, student, kind: '课堂反馈', note: `${task.subject} · ${task.reason}`,
      action: task.action, lesson: task.object_id,
    }]
  })
  for (const student of students) {
    if (student.stage === 'lost' || !student.next_followup_date || student.next_followup_date > today) continue
    items.push({
      key: 'contact-' + student.id, student, kind: '家长沟通',
      note: `计划跟进日 ${student.next_followup_date}`, action: '记录跟进', lesson: '',
    })
  }
  return items
}
