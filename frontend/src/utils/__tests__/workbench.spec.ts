import { afterEach, expect, it, vi } from 'vitest'
import type { ExamOverview, RenewalItem, StudentListItem, Task } from '@/types/api'
import { api } from '@/api/client'
import { loadRoster, recentPapers, renewalAlerts, todayItems } from '../workbench'

const today = '2026-11-16'
const student = { id: 'S1', stage: 'enrolled', school: '一中', grade: '初二' } as StudentListItem
const pkg = { student_id: student.id, subjects: ['数学'], remaining_weeks: 2, remaining_lessons: 4 } as RenewalItem

afterEach(() => vi.restoreAllMocks())

it('按学校和实际交卷状态提醒，未上传的只展示近期考试，不进今天的限时待办', () => {
  const exams = [
    { id: 'actual', school: '一中', exam_date: '2026-11-12' },
    { id: 'other', school: '二中', exam_date: '2026-11-10' },
    { id: 'later', school: '一中', exam_date: '2026-12-02' },
    { id: 'old', school: '一中', exam_date: '2026-08-20' },
  ]
  const overview = {
    today, exams, matrix: exams.flatMap(e => ['missing', 'uploaded', 'communicated', 'analyzed', 'not_taken']
      .map(status => ({ exam_id: e.id, student_id: 'S1', subject: status, status }))),
  } as ExamOverview
  const papers = recentPapers([student], overview)
  expect(papers.map(p => [p.exam.id, p.subject])).toEqual([
    ['later', 'uploaded'], ['actual', 'uploaded'], ['old', 'uploaded'], ['actual', 'missing'],
  ])
  const tasks = [{ student_id: 'S1', kind: 'collect_paper', due_on: '2026-11-01' }] as Task[]
  expect(todayItems([student], tasks, today)).toEqual([])
})

it('课时耗尽只在续费预警计一次，保留同一学生独立的反馈和家长沟通', () => {
  const exhausted = { ...pkg, remaining_weeks: 0, remaining_lessons: 0 }
  const renewal = { id: 'R1', student_id: student.id, kind: 'renewal', due_on: today } as Task
  const feedback = { ...renewal, id: 'F1', kind: 'feedback' as const, object_id: 'L1' }
  expect(renewalAlerts([student], [pkg, exhausted])).toMatchObject([{ pkg: exhausted, count: 2 }])
  expect(todayItems([student], [renewal], today)).toEqual([])
  const items = todayItems([{ ...student, next_followup_date: today }], [renewal, feedback], today)
  expect(items.map(item => item.kind)).toEqual(['课堂反馈', '家长沟通'])
})

it('预警按在读学生去重，取最先耗尽的课包，没有总课时不编造消耗比例', () => {
  const alerts = renewalAlerts([student, { ...student, id: 'S2', stage: 'lost' }], [
    { ...pkg, remaining_lessons: 12, remaining_weeks: 6 },
    { ...pkg, student_id: 'S2' }, { ...pkg, remaining_lessons: 13 }, pkg,
  ])
  expect(alerts).toHaveLength(1)
  expect(alerts[0]).toMatchObject({ pkg, count: 2, percent: null })
  expect(renewalAlerts([student], [{ ...pkg, total_lessons: 20 }])[0]?.percent).toBe(80)
  expect(renewalAlerts([student], [{ ...pkg, remaining_lessons: 12 }])).toHaveLength(1)
})

it('看板拉取所有页且不使用学生列表的筛选条件', async () => {
  const page = { total: 2, items: [student] } as Awaited<ReturnType<typeof api.getStudents>>
  const get = vi.spyOn(api, 'getStudents').mockResolvedValueOnce(page)
    .mockResolvedValueOnce({ ...page, items: [{ ...student, id: 'S2' }] })
  expect((await loadRoster()).map(s => s.id)).toEqual(['S1', 'S2'])
  expect(get).toHaveBeenLastCalledWith({ page: 2, page_size: 100 })
})
