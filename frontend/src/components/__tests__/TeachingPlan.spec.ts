import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import TeachingPlanPanel from '@/components/student/TeachingPlanPanel.vue'
import TeachingSyncModal from '@/components/student/TeachingSyncModal.vue'
import { api } from '@/api/client'
import type { PlanHistory, PlanSuggestion, TeachingPlan } from '@/types/teachingPlan'

const plan: TeachingPlan = {
  title: '物理辅导计划',
  subject: '物理',
  grade: '初三',
  teacher_name: null,
  unit_label: '课时',
  declared_total_sessions: 23,
  declared_total_hours: 46,
  summary_blocks: null,
  extraction_warnings: ['根据正文推断第 1–2 次已完成，请复核'],
  items: Array.from({ length: 23 }, (_, i) => ({
    seq: i + 1,
    phase_name: i < 2 ? '已完成' : i < 8 ? '寒假前' : '寒假后',
    topic: '主题' + (i + 1),
    planned_hours: 2,
    planned_sessions: 1,
    status: i < 2 ? 'completed' : 'pending',
    key_points: [],
    normalized_chapters: [],
    remark: null,
  })),
}
const history: PlanHistory = {
  versions: [
    {
      id: 'v1',
      plan_id: 'plan-1',
      change_token: 'v1-token',
      version: 1,
      filename: null,
      is_active: true,
      plan_status: 'active',
      terminated_reason: null,
      terminated_at: null,
      created_at: '2026-12-19',
      plan,
      item_ids: plan.items.map((i) => String(i.seq)),
    },
  ],
  adjustments: [],
  links: [
    {
      id: 'l1',
      plan_id: 'v1',
      plan_item_id: '2',
      lesson_summary_id: 's1',
      lesson_date: '2026-12-19',
      relation_type: 'review_consolidate',
      actual_hours: 1,
    },
  ],
}
const suggestion: PlanSuggestion = {
  lesson_summary_id: 's1',
  base_version: 1,
  subject: '物理',
  manual: [],
  message: '',
  candidates: [
    {
      seq: 2,
      plan_id: 'plan-1',
      plan_title: plan.title,
      topic: '内能的利用',
      plan_item_id: '2',
      current_status: 'completed',
      relation_type: 'review_consolidate',
      planned_hours: 2,
      actual_total: 1,
    },
    {
      seq: 3,
      plan_id: 'plan-1',
      plan_title: plan.title,
      topic: '电流和电路',
      plan_item_id: '3',
      current_status: 'pending',
      suggested_status: 'completed',
      relation_type: 'new_lesson',
      planned_hours: 2,
      actual_total: 0,
    },
  ],
}
const global = () => ({ plugins: [createPinia()], stubs: { teleport: true } })
afterEach(() => vi.restoreAllMocks())

describe('课次计划', () => {
  it('默认连续展示全部课次，保留进度、状态筛选和关联徽章', async () => {
    const wrapper = mount(TeachingPlanPanel, {
      global: global(),
      props: { studentId: 'S1', subjects: ['物理'], history },
    })
    expect(wrapper.text()).toContain('2 / 23 次 · 4 / 46 课时')
    const table = () => wrapper.get('table[aria-label="已发布课次明细"]')
    expect(table().findAll('tbody th').map((cell) => Number(cell.text()))).toEqual(
      Array.from({ length: 23 }, (_, index) => index + 1),
    )
    expect(wrapper.text()).toContain('12-19 巩固')
    await wrapper.findAll('button').find((button) => button.text().startsWith('已完成'))!.trigger('click')
    expect(table().findAll('tbody th').map((cell) => Number(cell.text()))).toEqual([1, 2])
    await wrapper.findAll('button').find((button) => button.text() === '全部')!.trigger('click')
    expect(table().findAll('tbody tr')).toHaveLength(23)
    wrapper.unmount()
  })
  it('默认只显示进行中计划，无进行中计划时回退全部并允许手动显示空状态', async () => {
    const first = history.versions[0]
    const completed = {
      ...first,
      id: 'completed-version',
      plan_id: 'completed-plan',
      plan_status: 'completed' as const,
      plan: { ...plan, title: '暑假课程' },
    }
    const terminated = {
      ...first,
      id: 'terminated-version',
      plan_id: 'terminated-plan',
      plan_status: 'terminated' as const,
      plan: { ...plan, title: '寒假课程' },
    }
    const mixed = { ...history, versions: [first, completed, terminated] }
    const wrapper = mount(TeachingPlanPanel, {
      global: global(), props: { studentId: 'S1', subjects: ['物理'], history: mixed },
    })
    expect(wrapper.findAll('.plan-card').map((card) => card.text())).toHaveLength(1)
    expect(wrapper.find('.plan-card')!.text()).toContain('物理辅导计划')
    expect(wrapper.get('.plan-card strong').attributes('title')).toBe('物理辅导计划')

    const endedTab = wrapper.findAll('[aria-label="计划状态筛选"] button').find((button) => button.text().startsWith('已结课'))!
    await endedTab.trigger('click')
    expect(wrapper.findAll('.plan-card')).toHaveLength(2)
    wrapper.unmount()

    const noActive = mount(TeachingPlanPanel, {
      global: global(),
      props: { studentId: 'S1', subjects: ['物理'], history: { ...history, versions: [completed, terminated] } },
    })
    expect(noActive.findAll('.plan-card')).toHaveLength(2)
    expect(noActive.findAll('[aria-label="计划状态筛选"] button').find((button) => button.text().startsWith('全部'))!.attributes('aria-pressed')).toBe('true')
    await noActive.findAll('[aria-label="计划状态筛选"] button').find((button) => button.text().startsWith('进行中'))!.trigger('click')
    expect(noActive.findAll('.plan-card')).toHaveLength(0)
    expect(noActive.text()).toContain('暂无符合此状态的教学计划。')
    noActive.unmount()
  })
  it('1、4、8 份计划在窄视口中保留单行容器，并按需显示滚动箭头', async () => {
    for (const count of [1, 4, 8]) {
      const versions = Array.from({ length: count }, (_, index) => ({
        ...history.versions[0],
        id: `version-${index + 1}`,
        plan_id: `plan-${index + 1}`,
        plan: { ...plan, title: `计划 ${index + 1}` },
      }))
      const wrapper = mount(TeachingPlanPanel, {
        global: global(), props: { studentId: 'S1', subjects: ['物理'], history: { ...history, versions } },
      })
      const scroller = wrapper.get('.plan-cards').element as HTMLDivElement
      let scrollLeft = 0
      Object.defineProperties(scroller, {
        clientWidth: { configurable: true, value: 260 },
        scrollWidth: { configurable: true, value: count === 1 ? 244 : count * 250 - 6 },
        scrollLeft: { configurable: true, get: () => scrollLeft },
      })
      window.dispatchEvent(new Event('resize'))
      await nextTick()

      expect(wrapper.findAll('.plan-card')).toHaveLength(count)
      expect(wrapper.findAll('.plan-cards')).toHaveLength(1)
      expect(wrapper.find('.plan-scroll-right').exists()).toBe(count > 1)
      if (count > 1) {
        scrollLeft = 120
        await wrapper.get('.plan-cards').trigger('scroll')
        expect(wrapper.find('.plan-scroll-left').exists()).toBe(true)
      }
      wrapper.unmount()
    }
  })
  it('提取不发布，存疑提示须勾选', async () => {
    const wrapper = mount(TeachingPlanPanel, {
      global: global(),
      props: { studentId: 'S1', subjects: ['物理'], history: { versions: [], links: [], adjustments: [] } },
    })
    const extracted = { ...plan, items: plan.items.map((item) => ({ ...item })) }
    extracted.items[0].key_points = ['老师给的原文重点、包含顿号']
    vi.spyOn(api, 'extractTeachingPlan').mockResolvedValue({ plan: extracted, source_digest: null })
    const confirm = vi.spyOn(api, 'confirmTeachingPlan').mockResolvedValue({ id: 'v1', plan_id: 'plan-1', change_token: 'v1-token', version: 1 })
    await wrapper.findAll('button').find((b) => b.text() === '新增教学计划')!.trigger('click')
    await wrapper.get('textarea').setValue('物理辅导计划')
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '提取草稿')!
      .trigger('click')
    await flushPromises()
    const table = wrapper.get('table[aria-label="课次明细"]')
    expect(table.get('thead').text()).toContain('序号授课主题重点内容')
    expect(table.findAll('tbody th').map((cell) => Number(cell.text()))).toEqual(
      Array.from({ length: 23 }, (_, index) => index + 1),
    )
    expect(table.get<HTMLTextAreaElement>('textarea[aria-label="第 1 次重点内容"]').element.value)
      .toBe('老师给的原文重点、包含顿号')
    await table.get('textarea[aria-label="第 2 次重点内容"]').setValue('实际重点一\n实际重点二')
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await wrapper.get('button[aria-label="移除第 1 次"]').trigger('click')
    const updatedTable = wrapper.get('table[aria-label="课次明细"]')
    expect(updatedTable.findAll('tbody th').map((cell) => Number(cell.text()))).toEqual(
      Array.from({ length: 22 }, (_, index) => index + 1),
    )
    const publish = wrapper.findAll('button').find((b) => b.text() === '确认新增计划')!
    expect(publish.element.disabled).toBe(true)
    expect(confirm).not.toHaveBeenCalled()
    await wrapper.findAll('label').find((label) => label.text().includes('已核对业务提示'))!.get('input').setValue(true)
    await flushPromises()
    const checked = wrapper.findAll('button').find((b) => b.text() === '确认新增计划')!
    expect(checked.element.disabled, checked.html()).toBe(false)
    await checked.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalledOnce()
    const review = JSON.parse(String(confirm.mock.calls[0][1].get('review')))
    expect(review.plan.items[0].key_points).toEqual(['实际重点一', '实际重点二'])
    expect(review.plan.items[1].phase_name).toBe('寒假前')
    wrapper.unmount()
  })
  it('在当前版本手动选择课次状态后显式保存', async () => {
    const update = vi.spyOn(api, 'updateTeachingPlanStatuses').mockResolvedValue({ id: 'v1', plan_id: 'plan-1', change_token: 'status-token', version: 1 })
    const wrapper = mount(TeachingPlanPanel, {
      global: global(),
      props: { studentId: 'S1', subjects: ['物理'], history },
    })
    await wrapper.get('select[aria-label="第 3 次课状态"]').setValue('skipped')
    expect(update).not.toHaveBeenCalled()
    await wrapper.findAll('button').find((button) => button.text().startsWith('保存状态调整'))!.trigger('click')
    await flushPromises()
    expect(update).toHaveBeenCalledWith('S1', 'plan-1', [{ plan_item_id: '3', status: 'skipped' }], 'v1-token')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
    wrapper.unmount()
  })
  it('同科目计划分开显示，历史修订和批量移除仅作用于所选计划', async () => {
    const original = history.versions[0]
    const older = { ...original, id: 'old-revision', version: 1, is_active: false }
    const spring = {
      ...original, id: 'v2', plan_id: 'plan-2', version: 2, change_token: 'spring-token',
      plan: { ...plan, title: '春季物理', teacher_name: '陈老师', term: '2027春', extraction_warnings: [] },
    }
    const confirm = vi.spyOn(api, 'confirmTeachingPlan').mockResolvedValue({
      id: 'v3', plan_id: 'plan-2', change_token: 'edited-token', version: 3,
    })
    const wrapper = mount(TeachingPlanPanel, {
      global: global(),
      props: { studentId: 'S1', subjects: ['物理'], history: { ...history, versions: [spring, older, original] } },
    })
    const button = (label: string) => wrapper.findAll('button').find((item) => item.text().startsWith(label))!
    const cards = wrapper.findAll('.plan-card')
    expect(cards).toHaveLength(2)
    expect(cards[0].attributes('aria-pressed')).toBe('true')
    await cards[1].trigger('click')
    await button('历史修订').trigger('click')
    expect(wrapper.findAll('.revisions option').map((option) => (option as any).attributes('value'))).toEqual(['', 'old-revision'])
    await cards[0].trigger('click')
    await button('历史修订').trigger('click')
    expect(wrapper.findAll('.revisions option').map((option) => (option as any).attributes('value'))).toEqual([''])
    await button('调整计划').trigger('click')
    await button('勾选全部待授课').trigger('click')
    await button('批量删除选中课次').trigger('click')
    expect(wrapper.get('.review-total').text()).toContain('2 次 · 4 课时')
    await button('保存并发布修订').trigger('click')
    await flushPromises()
    const review = JSON.parse(String(confirm.mock.calls[0][1].get('review')))
    expect(review).toMatchObject({ plan_id: 'plan-2', base_version: 2, change_token: 'spring-token', previous_item_ids: ['1', '2'] })
    wrapper.unmount()
  })
  it('中止与强制删除分别确认范围和历史引用', async () => {
    const terminate = vi.spyOn(api, 'terminateTeachingPlan').mockResolvedValue({
      id: 'v1', plan_id: 'plan-1', version: 1, change_token: 'terminated-token',
    })
    vi.spyOn(api, 'teachingPlanDeletionImpact').mockResolvedValue({
      completed_items: 2, lesson_summaries: 1, exam_alignments: 1, revisions: 1, change_token: 'impact-token',
    })
    const remove = vi.spyOn(api, 'deleteTeachingPlan').mockResolvedValue()
    const wrapper = mount(TeachingPlanPanel, {
      global: global(), props: { studentId: 'S1', subjects: ['物理'], history },
    })
    const button = (label: string) => wrapper.findAll('button').find((item) => item.text() === label)!
    await button('中止并清理未授课').trigger('click')
    expect(wrapper.get('[role=dialog]').text()).toContain('即将保留 2 节已完成')
    expect(wrapper.get('[role=dialog]').text()).toContain('即将删除 21 节待授课')
    await button('原老师离职/更换').trigger('click')
    await button('确认中止并清理').trigger('click')
    await flushPromises()
    expect(terminate).toHaveBeenCalledWith('S1', 'plan-1', {
      change_token: 'v1-token', reason: '原老师离职/更换', remove_skipped: false,
    })
    await button('删除此计划').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role=dialog]').text()).toContain('将解除 1 条课堂总结和 1 份考情解读')
    expect(button('确认删除计划').element.disabled).toBe(true)
    await wrapper.get('[role=dialog] input[type=checkbox]').setValue(true)
    await button('确认删除计划').trigger('click')
    await flushPromises()
    expect(remove).toHaveBeenCalledWith('S1', 'plan-1', 'impact-token', true)
    wrapper.unmount()
  })
  it('课堂总结的关联预览展示匹配结果，关闭时不写入', async () => {
    const sync = vi.spyOn(api, 'syncTeachingPlan').mockResolvedValue({ version: 2, warnings: [] })
    const wrapper = mount(TeachingSyncModal, {
      global: global(), props: { studentId: 'S1', suggestion },
    })
    expect(wrapper.text()).toContain('电流和电路')
    expect(wrapper.text()).toContain('本节新授')
    await wrapper.findAll('button').find((button) => button.text() === '关闭')!.trigger('click')
    expect(sync).not.toHaveBeenCalled()
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })
})
