import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import StudentsListView from '@/views/StudentsListView.vue'

afterEach(() => vi.unstubAllGlobals())

it('档案列表多科收起，不展示跟进时间，仅续课筛选展示最低课时', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/students', name: 'students', component: StudentsListView }],
  })
  await router.push('/students')
  const rows = [
    { id: 'S1', name: '学员甲', stage: 'consulting', stage_days: 7, task_count: 0, overdue_days: 2 },
    { id: 'S2', name: '学员乙', stage: 'enrolled', stage_days: 12, task_count: 3 },
  ].map(row => ({
    ...row, grade: '初一', school: '示例中学', owner: '周班主任', has_baseline: true,
    subjects: row.id === 'S2' ? ['数学', '语文', '英语', '物理'] : ['数学'],
    recent_record: '课堂反馈原文',
    lesson_balances: [{ subjects: ['数学'], balance: 6, unit: '课时' }, { subjects: ['语文'], balance: 15, unit: '课时' }],
  }))
  vi.stubGlobal('fetch', async (url: string) => {
    if (url.endsWith('/me')) return Response.json({ role: 'homeroom', actions: [] })
    const filter = new URL(url, 'http://localhost').searchParams.get('quick_filter')
    const items = rows.filter(row => filter === 'all' || row.stage === filter)
    return Response.json({
      items, total: items.length, stage_counts: { all: 2, consulting: 1, enrolled: 1 },
      grade_options: ['初一'], subject_options: ['数学'], owner_options: ['周班主任'],
    })
  })
  const wrapper = mount(StudentsListView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  expect(wrapper.find('[role=tablist]').exists()).toBe(false)
  const stage = wrapper.get('select[aria-label="按阶段筛选"]')
  expect(stage.findAll('option').map(el => el.text())).toEqual([
    '全部阶段', '咨询中 (1)', '已测评 (0)', '体验课中 (0)', '已成交 (1)',
    '在读中 (0)', '已结课 (0)', '已流失 (0)',
  ])
  expect(wrapper.findAll('th').map(el => el.text())).toEqual([
    '学生姓名', '年级', '学校', '科目', '当前阶段', '班主任', '操作',
  ])
  expect(wrapper.get('select[name="owner"]').attributes('aria-label')).toBe('按班主任筛选')
  expect(wrapper.get('table').text()).toContain('数学等 4 科')
  expect(wrapper.get('[title="数学、语文、英语、物理"]').text()).toBe('数学等 4 科')
  expect(wrapper.get('.mobile-student-list').text()).toContain('数学等 4 科')
  expect(wrapper.text()).not.toMatch(/3 项待办|课堂反馈原文|停留|逾期 2 天|15 课时|6 课时/)
  await stage.setValue('consulting')
  await flushPromises()
  expect(wrapper.text()).toContain('学员甲')
  expect(wrapper.text()).not.toMatch(/学员乙|15 课时/)
  expect(wrapper.find('select[name="followup"]').exists()).toBe(false)
  expect(wrapper.text()).not.toMatch(/跟进时间|下次跟进|逾期 2 天/)
  await wrapper.get('select[name="subject"]').setValue('数学')
  await flushPromises()
  expect(router.currentRoute.value.query).toMatchObject({ filter: 'consulting', subject: '数学' })
  await wrapper.get('.reset-filters').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('学员乙')
  expect(router.currentRoute.value.query).toEqual({})
  expect(wrapper.get('.reset-filters').attributes('disabled')).toBeDefined()
  await wrapper.get('select[name="todo"]').setValue('renewal')
  await flushPromises()
  expect(wrapper.get('table').text()).toContain('最低剩余课时')
  expect(wrapper.get('table').text()).toContain('6 课时')
  expect(wrapper.get('table').text()).not.toContain('15 课时')
  wrapper.unmount()
})
