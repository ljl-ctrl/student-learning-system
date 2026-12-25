import { afterEach, describe, expect, it, vi } from 'vitest'
import { useToastStore } from '@/stores/toast'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import StudentPlanView from '@/views/StudentPlanView.vue'
import StudentMeetingsView from '@/views/StudentMeetingsView.vue'
import StudentDetailView from '@/views/StudentDetailView.vue'
import { useSessionStore } from '@/stores/session'
import type { DemoRole } from '@/types/api'

async function mountProfile(role: DemoRole, url = '/students/S001', fixtures: Record<string, unknown> = {}) {
  const pinia = createPinia()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/students/:id', component: StudentDetailView },
      {
        path: '/students/:id/consultation',
        redirect: ({ params }) => ({ path: `/students/${params.id}`, hash: '#enrollment' }),
      },
      { path: '/students/:id/meetings', component: StudentMeetingsView },
      { path: '/students/:id/plan', component: StudentPlanView },
      { path: '/:pathMatch(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(url)
  const session = useSessionStore(pinia)
  session.role = role
  session.me = {
    id: role === 'consultant' ? 'C1' : 'H1',
    name: role === 'consultant' ? '王顾问' : '周班主任',
    role,
    demo: true,
    today: '2026-11-16',
    campus: '演示校区',
    actions: [
      'student.read',
      'timeline.read',
      'package.read',
      'feedback.create',
      'followup.create',
      'meeting.read',
      'plan.read',
      'exam.read',
    ],
  }
  const requests: { method: string; path: string }[] = []
  const calls: Record<string, unknown> = {
    '/api/v1/students/S001': {
      id: 'S001',
      name: '学生甲',
      stage: 'enrolled',
      status: 'enrolled',
      has_baseline: true,
      can_manage_stage: role === 'homeroom',
      grade: '初三',
      school: '示例中学',
      campus: '演示校区',
      owner: '周班主任',
      subjects: ['数学', '物理'],
      core_needs: '稳住数学中档题',
      task_count: 0,
      tasks: [],
      packages: [{ id: 'PKG-1', subjects: ['数学'], balance: 6, weekly_rate: 2, unit: '课时', as_of: '2026-11-16', source: 'manual' }],
      initial_summary: '入学时需要提醒',
      habit_changes: '近期开始主动检查',
      exams: [],
    },
    '/api/v1/students/S001/timeline': { items: [] },
    '/api/v1/students/S001/ai-summary': {
      student_id: 'S001',
      exists: true,
      summary_text: '当前数学基础稳步提升，需加强压轴分类讨论。',
      mode: 'mock_fallback',
      generated_at: '2026-11-10T10:00:00',
      generated_by: '周班主任',
      source_record_count: 5,
      current_record_count: 7,
      new_records_since_generated: 2,
      is_stale: true,
    },
    '/api/v1/students/S001/score-overview': {
      student_id: 'S001',
      comparability_note: '入学成绩为自报估分基线，不等同单次试卷得分。',
      items: [
        {
          subject: '数学',
          baseline_score: 82,
          baseline_full_score: 120,
          latest_score: 98,
          latest_full_score: 120,
          latest_exam_title: '上学期期中考试',
          latest_exam_date: '2026-11-10',
          target_score: 108,
          target_full_score: 120,
        },
      ],
    },
    '/api/v1/students/S001/exam-matrix': {
      student_id: 'S001',
      today: '2026-11-16',
      rows: [
        {
          exam_id: 'EX-MID-1',
          title: '上学期期中考试',
          exam_type: 'midterm_1',
          exam_date: '2026-11-10',
          trigger_month: 11,
          is_core: true,
          cells: {
            数学: { subject: '数学', status: 'analyzed', score: 98, full_score: 120, has_paper: true, analysis_count: 1, latest_analysis_id: 'PA-1', latest_report_at: '2026-11-12', note: '' },
            物理: { subject: '物理', status: 'missing_paper', score: null, full_score: 100, has_paper: false, analysis_count: 0, latest_analysis_id: null, latest_report_at: null, note: '' },
          },
        },
      ],
      pending_todos: [
        {
          exam_id: 'EX-MID-1',
          title: '上学期期中考试',
          trigger_month: 11,
          missing_subjects: ['物理'],
          reason: '已进入 11 月考试节点',
        },
      ],
    },
    '/api/v1/students/S001/assessments/diagnostic-reports': [],
    '/api/v1/students/S001/consultation': {
      course_recommendations: ['数学一对一专项'],
      open_questions: [],
      notes: '',
      enrollment_status: 'enrolled',
      updated_at: null,
    },
    '/api/v1/students/S001/plan': { student_id: 'S001', current: null, draft: null, versions: [], progress: null },
    '/api/v1/students/S001/meetings': { meetings: [] },
    '/api/v1/students/S001/meetings/briefing': { meeting: { id: 'NEW' } },
    '/api/v1/renewals/S001/reports': [],
    '/api/v1/renewals/S001/records': [],
    ...fixtures,
  }
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const path = url.split('?')[0]
    const method = (init.method || 'GET').toUpperCase()
    requests.push({ method, path })
    if (path === '/api/v1/students/S001/stage' && method === 'POST') {
      const stage = JSON.parse(String(init.body)).target as string
      const student = calls['/api/v1/students/S001'] as Record<string, unknown>
      const response = calls[path] as Record<string, unknown> | undefined
      calls['/api/v1/students/S001'] = { ...student, ...response, stage, status: stage }
      return Response.json(calls['/api/v1/students/S001'])
    }
    if (calls[path] instanceof Response) return calls[path].clone()
    return Response.json(calls[path] ?? {}, { status: path in calls ? 200 : 404 })
  })
  const wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, requests, router }
}

function parentMeetingReport(id: string, meetingDate: string) {
  return {
    id, student_id: 'S001', meeting_date: meetingDate, subject: '数学', plan_id: null,
    meeting_goal: 'routine_care', wechat_sync_draft: '',
    request: {
      subject: '数学', plan_id: null, date_range: 'all', date_from: null, date_to: null,
      meeting_goal: 'routine_care', internal_note: '', meeting_date: meetingDate,
      student_name: '学生甲', student_grade: '初三',
    },
    source_summary: {
      exams: { count: 0, available: false }, lessons: { count: 1, available: true },
      plans: { count: 0, available: false }, previous_meetings: { count: 0, available: false },
      consultation: { count: 0, available: false }, renewal: { count: 0, available: false },
      packages: { count: 0, available: false }, missing_sources: [],
      period_start: meetingDate, period_end: meetingDate, subject: '数学', plan_title: null,
      selected_materials: { assessment_count: 0, plan_count: 0, summary_count: 1, exam_count: 0, includes_assessment: false },
    },
    parent_report: {
      stage_summary: '课堂中能按步骤说明已学方法，接下来继续巩固专题转化。',
      progress: '本阶段有 1 次已选课堂记录。', exam_summary: null,
      exam_score: null, full_score: null, latest_exam_date: null, lesson_count: 1,
      focus_topics: ['一次函数'], classroom_moments: [], habit_focus: null,
      completed_sessions: null, planned_sessions: null, total_class_hours: null,
      attendance_summary: null, highlights: ['课堂中能按步骤说明已学方法。'],
      progress_evidence: [{ date: meetingDate, title: '课堂表达', evidence: '能说明关键步骤。', learning_value: '便于复核方法。' }],
      topic_mastery: [{ topic: '一次函数', role: '中档核心提分点', status: '下阶段重点突破', level: 3, parent_explanation: '把题目条件整理成清楚的关系。' }],
      score_interpretation: null, latest_progress: null, baseline_comparison: null,
      challenge: '继续练习条件转化。', family_actions: ['每周回顾一道代表题。'],
      roadmap: [
        { title: '巩固方法', detail: '完成基础练习。', focus_items: ['一次函数'], training_action: '先圈条件。', stage_goal: '独立列式。' },
        { title: '练稳转化', detail: '复核关键步骤。', focus_items: ['条件转化'], training_action: '复述依据。', stage_goal: '说明思路。' },
        { title: '综合运用', detail: '检查方法迁移。', focus_items: ['综合题'], training_action: '先判断关系。', stage_goal: '稳定运用。' },
      ],
      prior_review: null, parent_message: '感谢您持续关注孩子的学习过程。我们会结合课堂记录继续巩固具体方法，并及时与您同步新的学习变化。',
    },
    teacher_brief: {
      strategy_title: '本场策略定调', strategy: '先讲事实，再对齐下一步。', taboo_phrases: ['避免评价标签。'],
      check_items: [], warning_radar: [], initial_parent_concerns: [], package_overview: '', renewal_followups: [],
      translations: [{ learning_issue: '一次函数', parent_facing_phrase: '先看清题目条件，再按步骤写出关系。' }],
      conversation_script: [{ title: '回顾', dialogue: '先看课堂记录。', duration_minutes: 3 }],
      objections: [{ question: '如何配合？', response: '每周回顾一道题。' }],
    },
    parent_sentiment: null, parent_feedback: '', agreed_actions: '', next_follow_up_date: null,
    wechat_sync_text: '', minutes_updated_at: '2026-11-16T10:00:00+08:00', created_by: '班主任', created_at: `${meetingDate}T10:00:00+08:00`,
  }
}

afterEach(() => vi.unstubAllGlobals())

describe('学生档案 4-Tab 重构', () => {
  it('新建档案和草稿使用当前学生阶段，摘要空态禁用生成', async () => {
    const base = '/api/v1/students/S001'
    const student = {
      id: 'S001', name: '测试数据三', grade: '高三', school: '示例学校', campus: '演示校区',
      owner: '周班主任', subjects: ['数学'], task_count: 0, tasks: [], packages: [], exams: [],
      stage: 'consulting', status: 'consulting', assessment_status: 'not_started',
      initial_summary: '', habit_changes: '',
    }
    const fixtures = {
      [base]: student, [base + '/ai-summary']: { exists: false, current_record_count: 0 },
      [base + '/score-overview']: { items: [] },
      [base + '/exam-matrix']: { rows: [], pending_todos: [] },
    }
    const first = await mountProfile('homeroom', '/students/S001', fixtures)
    expect((first.wrapper.get('select[aria-label="当前阶段"]').element as HTMLSelectElement).value).toBe('consulting')
    expect(first.wrapper.get('.overview-summary').text()).toContain('暂未生成学情摘要')
    expect(first.wrapper.findAll('button').find(b => b.text() === '重新生成摘要')?.attributes('disabled')).toBeDefined()
    expect(first.requests.every(r => r.method === 'GET')).toBe(true)
    first.wrapper.unmount()
    const second = await mountProfile('homeroom', '/students/S001', {
      ...fixtures, [base]: { ...student, assessment_status: 'draft' },
    })
    expect((second.wrapper.get('select[aria-label="当前阶段"]').element as HTMLSelectElement).value).toBe('consulting')
    second.wrapper.unmount()
  })

  it('结构化摘要和历史 Markdown 都能安全展示', async () => {
    const base = '/api/v1/students/S001'
    const summary = {
      headline: '数学105/150，重点突破圆锥曲线。', stage_tag: '高三冲刺',
      strengths: ['基础计算稳定'], weak_points: ['圆锥曲线'],
      teaching_advice: '强化步骤训练。', source_label: '基于入学测评报告生成',
    }
    const result = await mountProfile('homeroom', '/students/S001', {
      [base + '/ai-summary']: { exists: true, summary, summary_text: JSON.stringify(summary) },
    })
    expect(result.wrapper.get('.headline-strip').text()).toContain(summary.headline)
    expect(result.wrapper.get('.weaknesses').text()).toContain('圆锥曲线')
    expect(result.wrapper.get('.overview-summary').text()).not.toContain('weak_points')
    result.wrapper.unmount()
    const legacy = await mountProfile('homeroom', '/students/S001', {
      [base + '/ai-summary']: { exists: true, summary_text: `## 学情

**基础稳定**

<script>alert(1)</script>` + '历史记录'.repeat(50) },
    })
    const card = legacy.wrapper.get('.legacy-summary')
    expect(card.find('h2').text()).toBe('学情')
    expect(card.find('strong').text()).toBe('基础稳定')
    expect(card.find('script').exists()).toBe(false)
    expect(legacy.wrapper.text()).toContain('展开全部')
    legacy.wrapper.unmount()
  })

  it('计划接口返回 500 时保留原规划，重试成功后展示课次计划入口', async () => {
    const { wrapper } = await mountProfile('homeroom', '/students/S001#plan', {
      '/api/v1/students/S001/teaching-plans': new Response('Internal Server Error', { status: 500 }),
      '/api/v1/students/S001/plan': { current: { title: '一次函数教学计划', status: 'confirmed', version: 1 } },
    })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('教学计划加载失败')
    expect(alert.text()).toContain('教学计划加载失败')
    expect(alert.text()).not.toMatch(/ApiError|启动后端|127\.0\.0\.1/)
    vi.stubGlobal('fetch', async () => Response.json({ versions: [], adjustments: [], links: [] }))
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('新增教学计划')
    wrapper.unmount()
  })

  it('展示 4 个一级分区，摘要零自动调用 AI，并显示固定月份传卷待办', async () => {
    const { wrapper, requests, router } = await mountProfile('homeroom')
    expect(wrapper.text()).toContain('整体概览')
    expect(wrapper.text()).toContain('谈单与入学')
    expect(wrapper.text()).toContain('学习过程')
    expect(wrapper.text()).toContain('续课管理')
    expect(wrapper.text()).not.toContain('考试与错题')
    expect(wrapper.text()).not.toContain('四维入学测评')

    // 打开页面只 GET 摘要，绝不自动 POST 调 AI
    expect(requests.some((r) => r.method === 'GET' && r.path === '/api/v1/students/S001/ai-summary')).toBe(true)
    expect(requests.some((r) => r.method === 'POST' && r.path === '/api/v1/students/S001/ai-summary')).toBe(false)
    expect(wrapper.text()).toContain('新增 2 条记录')
    expect(wrapper.text()).toContain('当前数学基础稳步提升')
    expect(wrapper.text()).toContain('上学期期中考试：物理待上传试卷')

    await wrapper.findAll('button').find((b) => b.text().includes('学习过程'))!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.paper-actions')).toHaveLength(1)
    expect(wrapper.text()).not.toContain('多卷对比')
    expect(wrapper.get('.identity-bar').text()).not.toContain('生成家长会报告')
    expect(wrapper.text()).toContain('已分析')
    expect(wrapper.text()).toContain('待上传')

    await wrapper.findAll('button').find((b) => b.text().trim() === '生成家长会报告')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/students/S001/meetings')
    expect(document.body.textContent).toContain('生成家长会报告')
    wrapper.unmount()
  })

  it('从指定报告引用要点并编辑同一条纪要，错误编号不回退到其他报告', async () => {
    const meeting = (id: string, text: string | null, date = '2026-11-16') => ({
      id, transcript: text, meeting_date: date, mode: 'mock_fallback',
      briefing: {
        student: { name: '学生甲' }, baseline_comparison: '基线' + id,
        exam_changes: { scores: [] }, recent_performance: [], suggestions: ['建议' + id],
        verification_notes: ['历史承诺'], predicted_questions: [{ question: '机构承诺', evidence_chain: [] }],
      },
    })
    const { wrapper, router, requests } = await mountProfile('homeroom', '/students/S001/meetings?report=A', {
      '/api/v1/students/S001/meetings': { meetings: [meeting('B', '另一次记录', '2026-11-15'), meeting('A', null, '2026-11-16')] },
      '/api/v1/students/S001/meetings/A/memory': meeting('A', '讨论结果', '2026-11-16'),
    })
    expect(wrapper.text()).toContain('基线A')
    expect(wrapper.text()).not.toContain('另一次记录')
    expect(wrapper.text()).not.toContain('承诺')
    const clickBody = (label: string) => Array.from(document.body.querySelectorAll('button')).find(b => b.textContent?.trim() === label)!.click()
    await wrapper.findAll('button').find(b => b.text().trim() === '填写')!.trigger('click')
    await flushPromises()
    clickBody('引用本次报告要点')
    await flushPromises()
    const ta = document.body.querySelector('textarea[aria-label="会后记录"]') as HTMLTextAreaElement
    expect(ta.value).toContain('建议A')
    ta.value = '讨论结果'
    ta.dispatchEvent(new Event('input'))
    await flushPromises()
    clickBody('保存会后记录')
    await flushPromises()
    expect(requests.filter(r => r.method !== 'GET')).toEqual([{ method: 'PUT', path: '/api/v1/students/S001/meetings/A/memory' }])
    expect(wrapper.text()).toContain('讨论结果')
    await router.replace({ query: { report: 'B' } })
    await flushPromises()
    expect(wrapper.text()).toContain('另一次记录')
    await router.replace({ query: { report: 'missing' } })
    await flushPromises()
    expect(wrapper.text()).toContain('找不到这次家长会')
    wrapper.unmount()
  })

  it('按一天一条归并，展开展示 3 条紧凑子条、统一 3 按钮与极简会后总结表单', async () => {
    const newReport = parentMeetingReport('PMR-NEW', '2026-11-16')
    const dupReport = { ...parentMeetingReport('PMR-DUP', '2026-11-16'), created_at: '2026-11-16T08:00:00+08:00' }
    const oldReport = parentMeetingReport('PMR-OLD', '2026-11-02')
    const { wrapper } = await mountProfile('homeroom', '/students/S001/meetings', {
      '/api/v1/students/S001/parent-meetings': [newReport, dupReport, oldReport],
      '/api/v1/students/S001/meetings': {
        meetings: [{ id: 'MTG-DUP', transcript: '同日旧记录', meeting_date: '2026-11-16', mode: 'mock_fallback', briefing: null }],
      },
      '/api/v1/students/S001/parent-meetings/options': {
        subjects: ['数学', '物理', '全科'], plans: [], today: '2026-11-16',
        assessments: [], selectable_plans: [], summaries: [], exams: [], last_meeting_at: null,
      },
      '/api/v1/students/S001/parent-meetings/PMR-NEW/minutes': {
        ...newReport,
        parent_sentiment: 'anxious',
        parent_feedback: '家长担心应用题失分',
        minutes_updated_at: '2026-11-16T12:00:00+08:00',
      },
    })
    // Same-day duplicate AI report and same-day legacy meeting are merged into 1 bar per day
    const headers = wrapper.findAll('.accordion-row__trigger')
    expect(headers).toHaveLength(2)
    expect(headers[0].attributes('aria-expanded')).toBe('true')
    expect(headers[1].attributes('aria-expanded')).toBe('false')
    expect(headers[0].text()).toContain('AI 双报告')
    expect(headers[0].text()).toContain('待补会后总结')

    // 3 compact structured sub-rows, no inline full poster
    const subRows = wrapper.findAll('.paper-report-row')
    expect(subRows).toHaveLength(3)
    expect(subRows[0].text()).toContain('家长版报告')
    expect(subRows[1].text()).toContain('教师/内部版报告')
    expect(subRows[2].text()).toContain('会后沟通总结')
    expect(subRows[2].text()).toContain('待补充')
    expect(wrapper.find('.parent-report').exists()).toBe(false)

    // Both report rows share the exact 3 unified buttons: 查看 HTML / 下载 PDF / 删除
    for (const row of [subRows[0], subRows[1]]) {
      const actionsText = row.get('.paper-report-row__actions').text()
      expect(actionsText).toContain('查看 HTML')
      expect(actionsText).toContain('下载 PDF')
      expect(actionsText).toContain('删除')
    }

    // Minimalist post-meeting summary modal: only sentiment tags + feedback textarea
    await subRows[2].findAll('button').find(b => b.text().trim() === '填写')!.trigger('click')
    await flushPromises()
    const dialog = document.body.querySelector('[role="dialog"]')!
    expect(dialog.textContent).toContain('认可配合')
    expect(dialog.textContent).toContain('平稳观望')
    expect(dialog.textContent).toContain('焦虑担心')
    expect(dialog.textContent).toContain('有异议')
    expect(dialog.textContent).toContain('家长意见与反馈')
    expect(dialog.textContent).not.toContain('下次跟进日期')
    expect(dialog.textContent).not.toContain('下阶段共识')

    const anxiousInput = dialog.querySelector('input[value="anxious"]') as HTMLInputElement
    anxiousInput.checked = true
    anxiousInput.dispatchEvent(new Event('change'))
    const feedback = dialog.querySelector('#parent-feedback') as HTMLTextAreaElement
    feedback.value = '家长担心应用题失分'
    feedback.dispatchEvent(new Event('input'))
    await flushPromises()
    Array.from(dialog.querySelectorAll('button')).find(b => b.textContent?.includes('保存总结'))!.click()
    await flushPromises()
    expect(wrapper.findAll('.accordion-row__trigger')[0].text()).toContain('已完成复盘')
    expect(wrapper.findAll('.paper-report-row')[2].text()).toContain('焦虑担心')
    expect(wrapper.findAll('.paper-report-row')[2].text()).toContain('家长担心应用题失分')

    // Toggle older day accordion
    await wrapper.findAll('.accordion-row__trigger')[1].trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.accordion-row__trigger')[0].attributes('aria-expanded')).toBe('false')
    expect(wrapper.findAll('.accordion-row__trigger')[1].attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('.paper-report-row')[0].text()).toContain('2026-11-02')

    await wrapper.findAll('button').find(button => button.text().trim() === '生成家长会报告')!.trigger('click')
    await flushPromises()
    const dialogText = document.body.querySelector('[role="dialog"]')?.textContent ?? ''
    expect(dialogText).toContain('入学测评')
    expect(dialogText).toContain('课堂总结')
    expect(dialogText).toContain('考试与试卷总结')
    wrapper.unmount()
  })

  it('AI 双版报告接口异常时显式提示，不再静默吞掉错误', async () => {
    const { wrapper } = await mountProfile('homeroom', '/students/S001/meetings', {
      '/api/v1/students/S001/parent-meetings': new Response('Internal Server Error', { status: 500 }),
      '/api/v1/students/S001/meetings': {
        meetings: [{
          id: 'MTG-1', transcript: '既有沟通内容', meeting_date: '2026-11-16', mode: 'mock_fallback',
          briefing: null,
        }],
      },
    })
    expect(wrapper.get('[role="alert"]').text()).toContain('AI 双版报告列表加载失败')
    expect(wrapper.text()).toContain('既有记录')
    expect(wrapper.text()).toContain('既有沟通内容')
    wrapper.unmount()
  })

  it('从原文提取只预览，课次缺失时不能写入或发布', async () => {
    const { wrapper, requests } = await mountProfile('homeroom', '/students/S001/plan?extract=1', {
      '/api/v1/students/S001/plan/extract': {
        title: '函数计划', adjustment_reason: '',
        stages: [{ name: '函数', goal: '独立画图', planned_lessons: null, acceptance_method: '小测', note: '复习' }],
      },
    })
    const modalButton = (label: string) => Array.from(document.body.querySelectorAll('button')).find(b => b.textContent?.trim() === label)!
    const input = document.body.querySelector('textarea')!
    input.value = '函数，独立画图，小测验收'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    modalButton('AI 提取计划').click()
    await flushPromises()
    expect(document.body.textContent).toContain('课次待补充')
    modalButton('填入编辑器').click()
    await flushPromises()
    expect((wrapper.get('input[type="number"]').element as HTMLInputElement).value).toBe('')
    await wrapper.findAll('button').find(b => b.text() === '暂存草稿')!.trigger('click')
    expect(requests.filter(r => r.method !== 'GET')).toEqual([{ method: 'POST', path: '/api/v1/students/S001/plan/extract' }])
    wrapper.unmount()
  })

  it('考情解读展示独立试卷来源和四类可选材料，不再显示逐题核对', async () => {
    const lesson = (source_id: string, subject: string, occurred_at: string) => ({
      source_id, kind: 'feedback', subject, occurred_at, topic: '图像', raw_note: '内部课堂原文',
    })
    const { wrapper, requests, router } = await mountProfile('homeroom', '/students/S001#coverage', {
      '/api/v1/students/S001/timeline': { items: [
        lesson('first', '数学', '2026-10-01'), lesson('second', '语文', '2026-10-01'),
        lesson('third', '数学', '2026-11-10'),
      ] },
      '/api/v1/students/S001/exams/EX-MID-1/paper-analyses': { items: [] },
      '/api/v1/students/S001/exam-alignments': [],
      '/api/v1/students/S001/exam-alignments/materials': {
        placement_tests: [], history_exams: [], teaching_plans: [], lesson_summaries: [
          { source_id: 'third', kind: 'feedback', subject: '数学', occurred_at: '2026-11-10', topic: '图像', raw_note: '内部课堂原文' },
        ], exam_date: '2026-11-10',
      },
    })
    expect(router.currentRoute.value.hash).toBe('#exams')
    await wrapper.findAll('button').find(b => b.text() === '考情解读')!.trigger('click')
    await flushPromises()
    const drawer = new DOMWrapper(document.body.querySelector('.drawer-panel')!)
    expect(drawer.text()).toContain('本次解读试卷')
    expect(drawer.text()).toContain('上传新试卷')
    expect(drawer.text()).toContain('入学检测')
    expect(drawer.text()).toContain('历史考卷 / 考试报告')
    expect(drawer.text()).toContain('教学计划（已选 0 / 0 份）')
    expect(drawer.text()).toContain('课堂总结')
    expect(drawer.text()).toContain('班主任补充说明（选填）')
    expect(drawer.text()).not.toContain('按题号拆分')
    expect(drawer.text()).not.toContain('逐题核对')
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('档案顶部显示可切换的当前阶段，并可取消流失确认', async () => {
    const { wrapper, requests } = await mountProfile('homeroom')
    expect(wrapper.find('.identity-bar').text()).toContain('已成交')
    expect(wrapper.text()).not.toContain('已建基线')
    const select = wrapper.get('select[aria-label="当前阶段"]')
    expect(select.findAll('option').map(item => item.text())).toEqual([
      '咨询中', '已测评', '体验课中', '已成交', '在读中', '已结课', '已流失',
    ])
    await select.setValue('lost')
    await flushPromises()
    expect(document.body.textContent).toContain('确认流失')
    Array.from(document.body.querySelectorAll('button')).find(item => item.textContent?.trim() === '取消')!.click()
    await flushPromises()
    expect((select.element as HTMLSelectElement).value).toBe('enrolled')
    expect(requests.every(item => item.method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('历史已出方案映射为在读中，旧谈单路由回到学生档案', async () => {
    const { wrapper, router } = await mountProfile('homeroom', '/students/S001/consultation', {
      '/api/v1/students/S001': {
        id: 'S001', name: '学生甲', stage: 'planned', status: 'planned', tasks: [], subjects: [],
      },
    })
    expect(router.currentRoute.value.hash).toBe('#enrollment')
    expect((wrapper.get('select[aria-label="当前阶段"]').element as HTMLSelectElement).value).toBe('planned')
    expect(wrapper.get('select[aria-label="当前阶段"]').text()).toContain('在读中（历史记录）')
    expect(wrapper.text()).not.toContain('编辑方案')
    expect(wrapper.text()).not.toContain('暂无推荐课程')
    wrapper.unmount()
  })

  it('普通阶段直接保存并提示，成交前必须确认', async () => {
    const student = { id: 'S001', stage: 'trial', name: '学生甲', tasks: [], subjects: [], can_manage_stage: true }
    const { wrapper, requests } = await mountProfile('homeroom', '/students/S001#enrollment', {
      '/api/v1/students/S001': student, '/api/v1/students/S001/stage': { ...student, stage: 'assessed' },
    })
    const select = wrapper.get('select[aria-label="当前阶段"]')
    await select.setValue('assessed')
    await flushPromises()
    expect(useToastStore().items.at(-1)?.message).toBe('学生阶段已更新')
    expect((select.element as HTMLSelectElement).value).toBe('assessed')
    await select.setValue('enrolled')
    expect(document.body.textContent).toContain('确认成交')
    expect(requests.filter(r => r.method === 'POST')).toHaveLength(1)
    wrapper.unmount()
  })

  it('课程顾问与班主任拥有一致的档案访问权限', async () => {
    const { wrapper, requests } = await mountProfile('consultant')
    expect(requests.some((r) => r.path === '/api/v1/students/S001/exam-matrix')).toBe(true)
    expect(requests.some((r) => r.path === '/api/v1/renewals/S001/reports')).toBe(true)
    expect(wrapper.text()).toContain('添加记录')
    expect(wrapper.text()).not.toContain('生成家长会报告')
    await wrapper.findAll('button').find(b => b.text() === '学习过程')!.trigger('click')
    await wrapper.findAll('.capsule').find(b => b.text() === '家长会')!.trigger('click')
    expect(wrapper.text()).toContain('生成家长会报告')
    wrapper.unmount()
  })
})
