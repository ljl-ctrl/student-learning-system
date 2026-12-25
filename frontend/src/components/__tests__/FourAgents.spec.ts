import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import IntegrationsView from '@/views/IntegrationsView.vue'
import StudentDetailView from '@/views/StudentDetailView.vue'
import StudentRecordDrawer from '@/components/student/StudentRecordDrawer.vue'
import PaperAnalysisDrawer from '@/components/student/PaperAnalysisDrawer.vue'
import AssessmentLegacyDrawer from '@/components/student/AssessmentLegacyDrawer.vue'
import DiagnosticResult from '@/components/student/DiagnosticResult.vue'
import PaperImageInput from '@/components/student/PaperImageInput.vue'
import { isValidPaperImage, preparePaperImages } from '@/utils/paperCoverage'
import { useSessionStore } from '@/stores/session'
import type { DiagnosticReportView, ExamMatrixRow, LessonSummaryDraftResponse, PaperAnalysis, StudentDetail } from '@/types/api'

const base = '/api/v1/students/S1'
const student: StudentDetail = {
  id: 'S1', name: '学生甲', grade: '初三', school: '示例中学', campus: '校区',
  owner: '老师', subjects: ['数学'], task_count: 0, tasks: [], packages: [],
  initial_summary: '', habit_changes: '', exams: [], status: 'enrolled',
}
const draft: LessonSummaryDraftResponse = {
  status: 'draft', mode: 'llm', lesson_date: '2026-11-16', subject: '数学', grade: '初三',
  needs_review: false, review_reasons: [], quote_checks: [], chapter_catalog_used: [], input_conflicts: [],
  extract: {
    meta: { extracted_date: null, extracted_subject: null, time_range: null, duration_hours: null, topic_label: '函数', lesson_type: ['new_content'] },
    one_line_summary: '学习一次函数',
    plan_linkage: {
      matched_items: [{ plan_id: 'p-fall', plan_title: '秋季数学', plan_item_id: 'i1', lesson_no: 1, topic: '一次函数', relation: 'new_taught' }],
    },
    knowledge_mastery: { mastered_or_improved: [], understood_basic: [], weak_or_unstable: [], taught_unverified: [] },
    learning_signals: { focus: 'unknown', comprehension_pace: 'unknown', homework_execution: 'unknown', habit_risks: [] },
    loop_tracking: { previous_homework_status: 'not_mentioned', previous_homework_note: '', assigned_homework: [], next_lesson_checkpoints: [] },
  },
}
const rows: ExamMatrixRow[] = ['A', 'B'].map((id, i) => ({
  exam_id: id, title: '考试' + id, exam_type: 'monthly', exam_date: '2026-11-0' + (i + 1),
  trigger_month: null, is_core: false,
  cells: { 数学: { subject: '数学', status: 'analyzed', score: 80 + i, full_score: 100, has_paper: true,
    analysis_count: 1, latest_analysis_id: 'PA-' + id, latest_report_at: null, note: '' } },
}))
const paper: PaperAnalysis = {
  id: 'PA-A', exam_id: 'A', student_id: 'S1', subject: '数学', stage: 'ongoing', status: 'draft',
  created_at: '2026-11-16', created_by: '老师', mode: 'mock_fallback', paper_text: '1. 一次函数',
  report_markdown: '# 7. 历史教学对比分析', historical_comparison: { markdown: '历史对比', evidence_refs: [] },
  archived_data: { subject: '数学', grade: '初三', exam_type: 'monthly', total_score: 100, got_score: null, difficulty: 3, weak_points: ['计算'], summary: '一般', advice: '复习' },
  evidence_refs: [],
  analysis_json: {
    paper_meta: { subject: '数学', grade: '初三', exam_type: 'monthly', total_score: 100, duration_minutes: 90, question_count: 20, difficulty: 3, discrimination: '中', discrimination_note: '待核验' },
    uncertainty_notes: ['图像需核验'], knowledge_distribution: [{ module: '函数', sub_topic: '图像', kp_name: '一次函数', score: 10, ratio_pct: 10, estimated: true }],
    overall_review: { quality: '一般', balance: '均衡', curriculum_fit: '匹配', grade_fit: '匹配' },
    focus_items: [], improvement_priorities: [],
    archived_data: { subject: '数学', grade: '初三', exam_type: 'monthly', total_score: 100, got_score: null, difficulty: 3, weak_points: ['计算'], summary: '一般', advice: '复习' },
  },
}

function setup(fixtures: Record<string, unknown>) {
  const pinia = createPinia()
  const session = useSessionStore(pinia)
  session.role = 'homeroom'
  session.me = { id: 'H1', role: 'homeroom', name: '老师', campus: '校区', today: '2026-11-16', demo: true, actions: ['feedback.create', 'followup.create'] }
  const requests: { method: string; path: string; body: unknown }[] = []
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const path = url.split('?')[0]
    const method = init.method ?? 'GET'
    requests.push({ method, path, body: init.body ? JSON.parse(String(init.body)) : undefined })
    return Response.json(fixtures[path] ?? {}, { status: path in fixtures ? 200 : 404 })
  })
  return { pinia, requests }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('四个 Agent 前端联调', () => {
  it('流式提交老师标注，刷新后只显示一条报告并链接到 HTML 与 PDF', async () => {
    const report = { ...paper, mode: 'llm', pdf_available: true, pdf_download_url: '/report/pdf?download=true',
      html_url: '/report/html', pdf_url: '/report/pdf?download=false',
      preview_images: [{ page: 1, url: '/one.png' }, { page: 2, url: '/two.png' }] }
    const { pinia } = setup({})
    let saved = false
    let notes = ''
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit = {}) => {
      if (init.method !== 'POST') return Response.json({ items: saved ? [report] : [] })
      notes = JSON.parse(String(init.body)).wrong_notes
      expect(new Headers(init.headers).get('Accept')).toBe('text/event-stream')
      saved = true
      const data = new TextEncoder().encode(': heartbeat\n\nevent: progress\ndata: "正在生成"\n\nevent: done\ndata: ' + JSON.stringify(report) + '\n\n')
      return new Response(new ReadableStream({ start(c) {
        for (let i = 0; i < data.length; i += 5) c.enqueue(data.slice(i, i + 5))
        c.close()
      } }), { headers: { 'Content-Type': 'text/event-stream' } })
    })
    const open = () => mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    const view = open()
    await flushPromises()
    await view.get('input[placeholder*="110/150"]').setValue('110/150，错题 8、18、19')
    await view.get('textarea[placeholder*="粘贴试卷"]').setValue('数学三模')
    await view.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')!.trigger('click')
    await flushPromises()
    expect(notes).toBe('110/150，错题 8、18、19')
    expect(view.findAll('.paper-report-row')).toHaveLength(1)
    view.unmount()
    const history = open()
    await flushPromises()
    const row = history.get('.paper-report-row')
    expect(row.get('a[download]').attributes('href')).toBe(report.pdf_download_url)
    const htmlBtn = row.get('.paper-report-row__actions button.paper-report-link--primary')
    expect(htmlBtn.text()).toBe('查看 HTML')
    expect(row.find('a[target="_blank"]').exists()).toBe(false)
    expect(row.find('.paper-report-row__title button.paper-report-row__name').exists()).toBe(true)
    expect(history.findAll('.paper-report-row')).toHaveLength(1)
    expect(history.find('.pdf-stage').exists()).toBe(false)
    expect(history.text()).not.toMatch(/查看大图|下一页|查看历史报告/)
    history.unmount()
  })

  it('报告按版本去重并折叠，删除当前版本后展示下一份', async () => {
    const path = base + '/exams/A/paper-analyses'
    const latest: PaperAnalysis = {
      ...paper, status: 'confirmed', source_name: '三模考试数学试卷', got_score: 105, total_score: 150,
      lost_score: 45, archived_data: { ...paper.archived_data, difficulty: 3.8, weak_points: ['数列', '导数', '概率', '圆锥曲线'] },
      analysis_json: { ...paper.analysis_json!, focus_items: ['1', '2', '3', '4', '5'].map(q_no => ({ q_no, kp_name: '数列', loss_reason: '', missing_prereq: '', is_wrong_marked: true })) },
    }
    const older: PaperAnalysis = { ...paper, id: 'PA-old', created_at: '2026-11-14', source_name: '旧草稿', analysis_json: null }
    const { pinia, requests } = setup({ [path]: { items: [older, latest, latest] }, [path + '/PA-A']: {} })
    const confirmDelete = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const wrapper = mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    expect(wrapper.findAll('.paper-report-row')).toHaveLength(1)
    const current = wrapper.get('.paper-report-row')
    expect(current.text()).toContain('三模考试数学试卷')
    expect(current.text()).toContain('2026-11-16')
    expect(current.text()).toContain('已确认归档')
    expect(current.text()).toContain('得分 105 / 150（70%） · 失分 45 分 / 错 5 题 · 难度 3.8')
    expect(current.get('.paper-report-row__points').text()).toBe('数列 · 导数 · 概率')
    expect(current.get('.paper-report-row__unavailable').attributes('title')).toBe('这份报告没有可查看的 HTML 版本')
    expect(current.get('.paper-report-row__unavailable button').attributes('disabled')).toBeDefined()
    const toggle = wrapper.get('button[aria-expanded="false"]')
    expect(toggle.text()).toBe('查看历史报告（1 份）')
    await toggle.trigger('click')
    expect(wrapper.findAll('.paper-report-row')).toHaveLength(2)
    expect(wrapper.findAll('.paper-report-row')[1].text()).toContain('旧草稿')
    await wrapper.get('.paper-report-row').findAll('button').find(button => button.text() === '删除')!.trigger('click')
    await flushPromises()
    expect(confirmDelete).toHaveBeenCalledOnce()
    expect(requests.at(-1)).toMatchObject({ method: 'DELETE', path: path + '/PA-A' })
    expect(wrapper.findAll('.paper-report-row')).toHaveLength(1)
    expect(wrapper.get('.paper-report-row').text()).toContain('旧草稿')
    expect(wrapper.text()).not.toContain('查看历史报告')
    wrapper.unmount()
  })

  it('停止流式生成会中止请求并保留重试按钮', async () => {
    const { pinia } = setup({})
    let signal: AbortSignal | undefined
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit = {}) => {
      if (init.method !== 'POST') return Response.json({ items: [] })
      signal = init.signal!
      return new Promise((_resolve, reject) => signal!.addEventListener('abort', () => reject(new Error('abort'))))
    })
    const view = mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    await view.get('textarea[placeholder*="粘贴试卷"]').setValue('数学三模')
    await view.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')!.trigger('click')
    await view.findAll('button').find(b => b.text() === '停止生成')!.trigger('click')
    await flushPromises()
    expect(signal?.aborted).toBe(true)
    expect(view.text()).toContain('已停止生成')
    expect(view.text()).toContain('重试')
    view.unmount()
  })

  it('AI 超时弹窗显示真实原因，重试保留试卷输入', async () => {
    const { pinia, requests } = setup({ [base + '/exams/A/paper-analyses']: { items: [] } })
    const originalFetch = globalThis.fetch
    let attempts = 0
    vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
      if (url === base + '/exams/A/paper-analysis') {
        requests.push({ method: 'POST', path: url, body: JSON.parse(String(init.body)) })
        if (++attempts === 1) return Response.json({ code: 'LLM_GATEWAY_ERROR', message: '模型响应超时（90s）' }, { status: 504 })
        return Response.json(paper)
      }
      return originalFetch(url, init)
    })
    const wrapper = mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    await wrapper.get('textarea[placeholder*="粘贴试卷"]').setValue('1. 一次函数')
    await wrapper.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('模型响应超时（90s）')
    await wrapper.findAll('button').find(b => b.text() === '重试')!.trigger('click')
    await flushPromises()
    const posts = requests.filter(r => r.method === 'POST')
    expect(posts).toHaveLength(2)
    expect(posts[0].body).toMatchObject({ paper_text: '1. 一次函数' })
    expect(posts[1].body).toEqual(posts[0].body)
    expect(attempts).toBe(2)
    expect(wrapper.text()).toContain('草稿待确认')
    wrapper.unmount()
  })

  it('PDF 原件随试卷请求上传且不限制 20MB 或页数提示', async () => {
    const { pinia, requests } = setup({
      [base + '/exams/A/paper-analyses']: { items: [] },
      [base + '/exams/A/paper-analysis']: paper,
    })
    const wrapper = mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    expect(wrapper.text()).not.toContain('最多 8 张')
    expect(wrapper.text()).not.toContain('20MB')
    const largePdf = new File(['%PDF-1.4'], 'large.pdf', { type: 'application/pdf' })
    Object.defineProperty(largePdf, 'size', { value: 20 * 1024 * 1024 + 1 })
    const largePrepared = await preparePaperImages([largePdf])
    expect(largePrepared.messages.join('')).not.toContain('请压缩')
    expect(largePrepared.pdfBase64).toBe(btoa('%PDF-1.4'))
    const file = new File(['%PDF-1.4'], 'paper.pdf', { type: 'application/pdf' })
    const prepared = await preparePaperImages([file])
    expect(prepared.pdfBase64, prepared.messages.join('')).toBe(btoa('%PDF-1.4'))
    wrapper.getComponent(PaperImageInput).vm.$emit('update:pdfBase64', prepared.pdfBase64!)
    await flushPromises()
    expect(wrapper.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')?.attributes('disabled')).toBeUndefined()
    await wrapper.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')!.trigger('click')
    await flushPromises()
    const post = requests.find(r => r.method === 'POST')
    expect(post?.body).toMatchObject({ pdf_base64: btoa('%PDF-1.4') })
    expect(post?.body).not.toHaveProperty('images')
    wrapper.unmount()
  })

  it('概览直达诊断报告，无内部教师简报，且完整渲染新版 v3 模块与 PDF 预览', async () => {
    const report: DiagnosticReportView = {
      id: 'DR1', student_id: 'S1', status: 'confirmed', mode: 'llm',
      created_at: '2026-11-16', created_by: '老师', is_baseline: true,
      subject_labels: ['高中数学'], summary_excerpt: '诊断摘要', personality_color: 'blue',
      personality_counts: { blue: 7, green: 1 }, personality_hint: '蓝绿偏稳健',
      radar_scores: { 学习态度与钻研: 4.5, 计划性与执行力: 4.5, 归因方式与抗挫折: 4.0, 记忆策略与效率: 4.0, 创造力与任务执行: 3.5, 课堂参与与求知: 3.0, 团队协作与沟通: 4.0, 学习环境偏好: 4.5 },
      pdf_available: true,
      pdf_url: '/api/v1/students/S1/assessments/diagnostic-reports/DR1/pdf?download=0',
      pdf_download_url: '/api/v1/students/S1/assessments/diagnostic-reports/DR1/pdf?download=1',
      preview_images: [
        { page: 1, url: '/api/v1/students/S1/assessments/diagnostic-reports/DR1/pages/1.png', width: 800, height: 1130 },
        { page: 2, url: '/api/v1/students/S1/assessments/diagnostic-reports/DR1/pages/2.png', width: 800, height: 1130 },
      ],
      template_version: 'v3',
      report_html: '',
      report_json: {
        module1_cover: { persona_tag: '潜力待发型', report_title: '高中数学个性化学习诊断报告', tag_interpretation: '基本盘稳固', data_scope_note: '区分长期基线与单次试卷' },
        module2_overview: { subject_diagnoses: [{ subject: '高中数学', headline: '73.3%', detail: '基础稳固' }], core_problem_title: '核心问题总结', core_problem_summary: '高分段漏分' },
        module3_paper_summary: {
          paper_title: '三模数学卷', parsed_note: '已解析 4 页', total_score_label: '150分', duration_label: '120分钟',
          question_count_label: '19题', question_breakdown: '单选8·多选3·填空3·解答5', difficulty_score: 3.8, difficulty_label: '中等偏难',
          ratio_note: '基础45%·中档35%·难题20%', discrimination_label: '高区分度', discrimination_note: '压轴拉开差距',
          question_types: [{ type_name: '单项选择题', count_and_score: '8题×5分', ratio_pct: 26.7, modules_and_features: '覆盖基础与压轴' }],
        },
        module4_subject_diagnosis: {
          subjects: [{
            subject: '高中数学',
            habits: [{ habit: '课后复习', status: '定期复习', tone: 'green', impact: '基本盘稳' }],
            knowledge_points: { good: ['平面向量'], mid: ['数列'], bad: ['圆锥曲线'], not_learned: [], good_note: '稳固', mid_note: '可提', bad_note: '重点突破' },
            highlight_finding: '计算基础好',
            personality_cross_analysis: [{ trait: '反思分析型', evidence_items: ['第1题选C'], learning_behavior: '先分析再动笔', strength_or_issue: '稳健但慢' }],
            overall_link: '植入限时规则后提分快',
          }],
        },
        module5_deep_analysis: {
          section_subtitle: '关键薄弱点',
          weak_cards: [{ index_label: '①', title: '圆锥曲线', freq_tag: '常出错', freq_tone: 'red', bias_tag: '✅ 一致', bias_tone: 'green', tested_content: '联立韦达', student_issue: '化简卡壳', core_attribution: '方法问题' }],
          bias_summary: '自评准确',
        },
        module6_cross_validation: {
          cross_checks: [
            { dimension: '习惯 ⇄ 知识点', finding: '一致', status_tag: '✅ 高度一致', tone: 'green' },
            { dimension: '知识点 ⇄ 错题', finding: '重合', status_tag: '✅ 高度一致', tone: 'green' },
            { dimension: '习惯 ⇄ 错题', finding: '知行落差', status_tag: '⚠️ 行为偏差', tone: 'amber' },
          ],
          bias_note: '缺少周度闭环',
          core_attribution_formula: '方法问题 > 习惯问题 > 认知问题',
          core_attribution_analysis: '常规题稳，压轴缺少模板',
          correction_path: '先固化建系模板',
        },
        module7_improvement_plan: {
          route_subtitle: '110 → 128+',
          strategies: [{ plan_type: '短期突破型', tone: 'green', timeline: '1-3周', focus_area: '立体几何', current_rate: '73%', target_rate: '92%', gap_and_difficulty: '+6分 低', strategy: '固化建系模板' }],
          quadrants: [
            { key: 'gap', title: '补短板', subtitle: '一对一优先', hit: true, description: '突破压轴' },
            { key: 'efficiency', title: '提效率', subtitle: '专题串讲', hit: false, description: '选填提速' },
            { key: 'sprint', title: '做冲刺', subtitle: '模考复盘', hit: true, description: '高三节奏' },
            { key: 'management', title: '抓管理', subtitle: '周验收', hit: false, description: '错题抽查' },
          ],
          course_combo_title: '补短板 + 专题强化',
          course_combo_detail: '每周 2 节一对一',
          behavior_corrections: [{ item: '错题闭环', action: '周末重刷', frequency: '每周1次', expected_effect: '错率降70%', three_party_split: '学生重做' }],
          parent_actions: ['保障安静环境'],
          student_actions: ['选填限时练'],
          org_actions: ['周度变式复测'],
          expected_outcomes: [{ subject: '高中数学', score_shift: '110 → 128+', path: '三阶段推进' }],
          confidence_note: '形成良性循环',
        },
      },
    }
    const { pinia } = setup({
      [base]: student, [base + '/timeline']: { items: [] },
      [base + '/assessments/diagnostic-reports']: [
        { ...report, id: 'DR2', status: 'draft', created_at: '2026-11-17', is_baseline: false }, report, report,
      ],
      [base + '/exam-matrix']: { rows, pending_todos: [] },
    })
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/students/:id', component: StudentDetailView }, { path: '/students/:id/consultation', component: { template: '<div />' } }] })
    await router.push('/students/S1')
    const wrapper = mount(StudentDetailView, { global: { plugins: [pinia, router], stubs: { teleport: true } } })
    await flushPromises()
    expect(wrapper.text()).toContain('已测评')
    expect(wrapper.text()).not.toContain('内部教师简报')
    await wrapper.findAll('button').find(b => b.text() === '查看完整测评报告')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('内部教师简报')
    await wrapper.findAll('button').find(b => b.text() === 'HTML 预览')!.trigger('click')
    const result = wrapper.getComponent(DiagnosticResult)
    const sections = result.findAll('section')
    expect(sections).toHaveLength(7)
    expect(result.text()).toContain('潜力待发型')
    expect(result.text()).toContain('方法问题 > 习惯问题 > 认知问题')
    expect(wrapper.text()).toContain('下载 PDF')
    expect(wrapper.text()).toContain('新窗口打开')
    await wrapper.get('[aria-label="关闭报告预览"]').trigger('click')
    await wrapper.findAll('button').find(b => b.text().includes('谈单与入学'))!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.pdf-stage').exists()).toBe(false)
    expect(wrapper.find('.three-mod-grid').exists()).toBe(false)
    expect(wrapper.findAll('.diagnostic-row')).toHaveLength(2)
    expect(wrapper.findAll('.diagnostic-row')[1].text()).toContain('已生成')
    expect(wrapper.findAll('.diagnostic-row')[0].text()).toContain('已生成 · 待复核')
    await wrapper.get('.diagnostic-row button').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain('第 1 / 2 页')
    expect(wrapper.text()).toContain('下载 PDF')
    expect(wrapper.text()).not.toContain('内部教师简报')
    await wrapper.findAll('button').find(b => b.text().includes('下一页'))!.trigger('click')
    expect(wrapper.text()).toContain('第 2 / 2 页')
    wrapper.unmount()
  })
  it('集成状态显示三档路由、统计和脱敏字段', async () => {
    const llm = { configured: true, mode: 'llm', model: 'deepseek', base_url_host: 'api.example.com', api_key: 'SECRET-KEY' }
    const metrics = { total_calls: 12, ok_count: 6, fallback_count: 3, unconfigured_count: 2, error_count: 1, avg_latency_ms: 321, total_prompt_tokens: 1000, total_completion_tokens: 500 }
    const { pinia, requests } = setup({ '/api/v1/integrations/status': {
      llm_status: llm, tiers: ['fast_text', 'reasoning', 'vision'].map(tier => ({ ...llm, tier, using_default_fallback: tier === 'vision' })),
      usage_summary: { ...metrics, by_agent: { class_feedback: metrics } },
      export: 'not_integrated', reconciliation: 'not_integrated', voice: 'not_integrated', ocr: 'mock_fallback',
    } })
    const session = useSessionStore(pinia)
    session.role = 'owner'
    session.me = { ...session.me!, role: 'owner' }
    const wrapper = mount(IntegrationsView, { global: { plugins: [pinia] } })
    await flushPromises()
    for (const label of ['fast_text', 'reasoning', 'vision', '回退默认配置', '近期调用统计', '课后微信反馈', '321 ms', '1000', '500']) expect(wrapper.text()).toContain(label)
    expect(wrapper.html()).not.toContain('SECRET-KEY')
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('课堂总结解析保存后在结构化卡片显示所属教学计划', async () => {
    const { pinia, requests } = setup({
      [base]: student, [base + '/timeline']: { items: [{
        source_id: 'LS1', kind: 'feedback', subject: '数学', occurred_at: '2026-11-16',
        text: '课堂原始总结', summary: draft.extract.one_line_summary, lesson_extract: draft.extract,
      }, {
        source_id: 'FB1', kind: 'feedback', subject: '数学', occurred_at: '2026-11-15', revision: 1,
        text: '📚2026年12月19日课堂小结\n⚖️授课科目：物理',
      }] },
      [base + '/exam-matrix']: { rows, pending_todos: [] },
      [base + '/assessments/diagnostic-reports']: [],
      [base + '/lesson-summaries/draft']: draft, [base + '/lesson-summaries/confirm']: { completed_plan_items: 1 },
      '/api/v1/renewals/S1/reports': [], '/api/v1/renewals/S1/records': [],
    })
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/students/:id', component: StudentDetailView }, { path: '/students/:id/consultation', component: { template: '<div />' } }] })
    await router.push('/students/S1#teaching')
    const wrapper = mount(StudentDetailView, { global: { plugins: [pinia, router] } })
    await flushPromises()
    expect(wrapper.findAll('.capsule').map(b => b.text())).toEqual(['全部记录', '教学计划', '课堂总结', '考试与试卷', '家长会'])
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    await wrapper.get('textarea[placeholder*="微信"]').setValue('课堂原始总结')
    await wrapper.findAll('button').find(b => b.text() === '解析并保存课堂档案')!.trigger('click')
    await flushPromises()
    const posts = requests.filter(r => r.method === 'POST')
    expect(posts.map(r => r.path)).toEqual([base + '/lesson-summaries/draft', base + '/lesson-summaries/confirm'])
    expect(posts[0].body).toEqual({ subject: '数学', lesson_date: '2026-11-16', raw_text: '课堂原始总结' })
    expect(posts[1].body).toMatchObject({ extract: draft.extract })
    expect(wrapper.get('.lesson-summary__match').text()).toMatch(/\[秋季数学\]\s*#1\s*一次函数/)
    const card = wrapper.get('.lesson-summary')
    expect(card.text()).not.toContain('模型 JSON')
    expect(card.find('input[type="checkbox"]').exists()).toBe(false)
    expect(card.findAll('tbody tr')).toHaveLength(1)
    expect(card.get('tbody tr').text()).toContain('暂无可分级的知识点观察')
    expect(card.get('.lesson-summary__source').isVisible()).toBe(false)
    await card.findAll('button').find(button => button.text() === '查看老师原始总结')!.trigger('click')
    expect(card.get('.lesson-summary__source').text()).toBe('课堂原始总结')
    const historical = wrapper.findAll('.lesson-summary')[1]
    expect(historical.get('.lesson-summary__toggle').attributes('aria-expanded')).toBe('false')
    expect(historical.get('[role="alert"]').text()).toContain('一键修正为 2026-12-19 · 物理')
    wrapper.unmount()
  })

  it('读取四类学情材料并按当前试卷生成考情解读', async () => {
    const report = {
      student_id: 'S1', exam_id: 'A', subject: '数学', exam_date: rows[0].exam_date,
      paper_analysis_id: 'PA-A', verified_ok: true, created_at: '2026-11-16',
      pdf_available: true, pdf_url: '/a.pdf', pdf_download_url: '/download.pdf',
      preview_images: [{ page: 1, url: '/a.png' }],
      result_json: { parent_lead: '考情摘要', takeaways: [], parent_closing: '' },
      materials_snapshot: {},
    }
    const { pinia, requests } = setup({
      [base + '/exams/A/paper-analyses']: { items: [paper] },
      [base + '/exam-alignments/materials']: {
        placement_tests: [], history_exams: [], lesson_summaries: [], exam_date: rows[0].exam_date,
        teaching_plans: [
          { id: 'p-fall', title: '秋季数学', subject: '数学', teacher_name: '王老师', term: '2026秋', plan_status: 'terminated', completed_sessions: 2, total_sessions: 2, items: [], item_ids: [] },
          { id: 'p-spring', title: '春季数学', subject: '数学', teacher_name: '陈老师', term: '2027春', plan_status: 'active', completed_sessions: 1, total_sessions: 5, items: [], item_ids: [] },
        ],
      },
      [base + '/exam-alignments']: [
        { ...report, exam_id: 'B', pdf_url: '/wrong.pdf' },
        { ...report, paper_analysis_id: 'PA-C', pdf_url: '/wrong.pdf' },
        { ...report, verified_ok: false, pdf_url: '/wrong.pdf' }, report,
      ],
      [base + '/exam-alignments/generate']: { ...report, pdf_url: '/updated.pdf' },
    })
    const wrapper = mount(PaperAnalysisDrawer, {
      props: { studentId: 'S1', open: true, exam: rows[0], cell: rows[0].cells.数学, initialMode: 'alignment' },
      global: { plugins: [pinia], stubs: { teleport: true } },
    })
    await flushPromises()
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    expect(wrapper.text()).toContain('参考学情材料')
    expect(wrapper.text()).toContain('本次解读试卷')
    expect(wrapper.text()).toContain('秋季数学 · 数学 · 王老师 · 2026秋 · 已完成 2/2 次')
    expect(wrapper.text()).toContain('已中止')
    await wrapper.get('input[value=p-fall]').setValue(true)
    await wrapper.findAll('button').find(b => b.text() === '重新生成考情解读')!.trigger('click')
    await flushPromises()
    expect(requests.at(-1)?.body).toMatchObject({
      exam_id: 'A', paper_analysis_id: 'PA-A', subject: '数学', exam_date: rows[0].exam_date,
      selected_materials: { teachingPlanIds: ['p-spring', 'p-fall'] },
    })
    expect(wrapper.text()).toContain('已生成 HTML')
    await wrapper.get('.paper-switch button').trigger('click')
    expect(wrapper.get('input[type="file"]').isVisible()).toBe(true)
    wrapper.unmount()
  })

  it('体验课直接保存记录，不生成反馈草稿', async () => {
    const { pinia, requests } = setup({ [base + '/followups']: {} })
    const wrapper = mount(StudentRecordDrawer, { props: { open: true, mode: 'trial', detail: student }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    expect(requests).toHaveLength(0)
    expect(wrapper.text()).not.toContain('生成体验课反馈草稿')
    await wrapper.get('textarea[required]').setValue('体验课表现')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(requests[0]).toMatchObject({ method: 'POST', path: base + '/followups', body: { kind: 'trial', subject: '数学' } })
    expect(requests[0].body).not.toHaveProperty('parent_card')
    expect(requests[0].body).not.toHaveProperty('structured_tags')
    wrapper.unmount()
  })

  it('期中试卷显式生成 ongoing 草稿，结构化展示并确认归档', async () => {
    const { pinia, requests } = setup({
      [base + '/exams/A/paper-analyses']: { items: [] },
      [base + '/exams/A/paper-analysis']: paper,
      [base + '/exams/A/paper-analyses/PA-A/confirm']: { ...paper, status: 'confirmed' },
    })
    const wrapper = mount(PaperAnalysisDrawer, { props: { open: true, studentId: 'S1', exam: rows[0], cell: rows[0].cells.数学 }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    await wrapper.get('textarea[placeholder*="粘贴试卷"]').setValue('1. 一次函数')
    await wrapper.findAll('button').find(b => b.text() === '生成《试卷分析报告》草稿')!.trigger('click')
    await flushPromises()
    expect(requests.find(r => r.method === 'POST')).toMatchObject({ path: base + '/exams/A/paper-analysis', body: { stage: 'ongoing', paper_text: '1. 一次函数' } })
    expect(wrapper.text()).toContain('草稿待确认')
    expect(wrapper.get('.paper-report-row').text()).toContain('难度 3')
    expect(wrapper.get('.paper-report-row').text()).toContain('计算')
    expect(wrapper.text()).not.toContain('知识点分值分布')
    expect(wrapper.text()).not.toContain('历史教学对比分析')
    await wrapper.findAll('button').find(b => b.text() === '确认归档')!.trigger('click')
    await flushPromises()
    expect(requests.find(r => r.path.endsWith('/confirm'))?.method).toBe('POST')
    expect(wrapper.text()).toContain('已确认归档')
    wrapper.unmount()
  })

  it('入学测评支持暂存草稿、卷面控制/训练快捷标签及不阻塞生成报告', async () => {
    localStorage.clear()
    const subject = { subjectId: 'senior-math', subjectName: '高中数学', gradeGroups: [] }
    const baseline = { ...paper, exam_id: null, stage: 'baseline' }
    const { pinia, requests } = setup({
      '/api/v1/catalog/legacy-assessment': { subjects: [subject], subject, habits: [], mastery: [], personality: [] },
      [base + '/assessments/paper-analyses']: { items: [] },
      [base + '/assessments/paper-analysis']: baseline,
      [base + '/assessments/paper-analyses/PA-A/confirm']: { ...baseline, status: 'confirmed' },
      [base + '/assessments/diagnostic-report']: { id: 'D1', status: 'draft' },
      [base + '/assessments/draft']: { id: 'DRAFT', status: 'draft' },
    })
    const wrapper = mount(AssessmentLegacyDrawer, { props: { open: true, detail: student }, global: { plugins: [pinia], stubs: { teleport: true } } })
    await flushPromises()
    expect(requests.every(r => r.method === 'GET')).toBe(true)
    await wrapper.findAll('button').find(b => b.text().includes('2. 学科分析'))!.trigger('click')
    await wrapper.findAll('button').find(b => b.text() === '粗心错误')!.trigger('click')
    await wrapper.findAll('button').find(b => b.text() === '每周 2~3 份')!.trigger('click')
    await wrapper.get('textarea[placeholder*="试卷错题"]').setValue('1. 一次函数')
    await wrapper.findAll('button').find(b => b.text() === '暂存草稿（下次接着填）')!.trigger('click')
    expect(localStorage.getItem('assessment_draft:S1')).toContain('粗心错误')
    await wrapper.findAll('button').find(b => b.text() === '解析入学试卷')!.trigger('click')
    await flushPromises()
    expect(requests.find(r => r.method === 'POST')).toMatchObject({ path: base + '/assessments/paper-analysis', body: { stage: 'baseline', subject: '数学' } })
    expect(wrapper.text()).toContain('已解析试卷')
    expect(wrapper.text()).toContain('已识别错题号')
    expect(wrapper.text()).toContain('查看解析详情')
    expect(wrapper.text()).not.toContain('知识点分值分布')
    expect(wrapper.find('iframe').exists()).toBe(false)
    const generate = () => wrapper.findAll('button').find(b => b.text().includes('生成入学测评报告'))!
    // 解析为草稿状态时仍不置灰生成按钮
    expect(generate().attributes('disabled')).toBeUndefined()
    await generate().trigger('click')
    await flushPromises()
    expect(requests.find(r => r.path.endsWith('/diagnostic-report'))?.body).toMatchObject({
      subject_ability: {
        subjects: [{ sheet_ctrl: { other: ['粗心错误'] }, sheet_train: { amount: '每周 2~3 份' } }],
        entrance_papers: [{ analysis_id: 'PA-A' }],
      },
    })
    expect(localStorage.getItem('assessment_draft:S1')).toBeNull()
    wrapper.unmount()
  })

  it('图片预处理保留全部张数与原图分辨率，校验 JPEG data URL 格式', async () => {
    const bitmap = { width: 3200, height: 2400, close: vi.fn() }
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue(bitmap))
    const context = { fillRect: vi.fn(), drawImage: vi.fn(), fillStyle: '' }
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context as unknown as CanvasRenderingContext2D)
    const encode = vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockReturnValue('data:image/jpeg;base64,AAAA')
    const files = Array.from({ length: 9 }, (_, i) => new File(['x'], i + '.jpg'))
    const result = await preparePaperImages(files)
    expect(result.images).toHaveLength(9)
    expect(result.messages.join('')).not.toContain('截断')
    expect(context.drawImage).toHaveBeenCalledWith(bitmap, 0, 0, 3200, 2400)
    expect(encode).toHaveBeenCalledWith('image/jpeg', 0.9)
    expect(bitmap.close).toHaveBeenCalledTimes(9)
    expect(isValidPaperImage('data:image/jpeg;base64,AAAA')).toBe(true)
    expect(isValidPaperImage('data:image/jpeg;base64,' + 'AAAA'.repeat(1398102))).toBe(true)
    expect(isValidPaperImage('data:text/html;base64,AAAA')).toBe(false)
  })
})
