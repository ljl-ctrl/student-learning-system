import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

afterEach(() => vi.unstubAllGlobals())

const makeRouter = () => createRouter({
  history: createMemoryHistory(),
  routes: ['workbench', 'students', 'coach', 'management', 'integrations', 'student-detail'].map(name => ({
    path: '/' + name, name, component: { template: '<div />' },
  })),
})

it('一级页面没有桌面和移动端全局搜索，学生详情保留搜索', async () => {
  const router = makeRouter()
  await router.push('/workbench')
  const wrapper = mount(AppShell, { global: { plugins: [createPinia(), router] } })
  for (const path of ['/workbench', '/management', '/integrations', '/students']) {
    await router.push(path)
    expect(wrapper.find('[aria-label="全局学生快捷搜索"]').exists()).toBe(false)
    if (path !== '/students') {
      const key = new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, cancelable: true })
      window.dispatchEvent(key)
      expect(key.defaultPrevented).toBe(false)
    }
  }
  await router.push('/student-detail')
  expect(wrapper.find('[aria-label="全局学生快捷搜索"]').exists()).toBe(true)
  wrapper.unmount()
})

it('零人阶段可以选中，刷新仍保留空状态，并能切回全部', async () => {
  const router = makeRouter()
  await router.push('/workbench')
  vi.stubGlobal('fetch', async (url: string) => {
    if (url.endsWith('/me')) return Response.json({ role: 'homeroom', today: '2026-11-16', actions: [] })
    if (url.includes('/students?')) return Response.json({ total: 1, items: [{ id: 'S1', name: '学生甲', stage: 'enrolled' }] })
    if (url.endsWith('/exams')) return Response.json({ exams: [], matrix: [] })
    return Response.json({ items: [] })
  })
  const wrapper = mount(WorkbenchView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  const stages = wrapper.get('[aria-label="学员阶段"]').findAll('button')
  expect(stages.every(stage => !stage.element.disabled)).toBe(true)
  const empty = stages.find(stage => stage.text().includes('已测评'))!
  await empty.trigger('click')
  expect(wrapper.get('#board [role="status"]').text()).toBe('暂无学员')
  await wrapper.findAll('button').find(button => button.text() === '刷新待办')!.trigger('click')
  await flushPromises()
  expect(empty.attributes('aria-pressed')).toBe('true')
  expect(wrapper.find('.student-card').exists()).toBe(false)
  await stages[0]!.trigger('click')
  expect(wrapper.get('.student-card').text()).toContain('学生甲')
  wrapper.unmount()
})
