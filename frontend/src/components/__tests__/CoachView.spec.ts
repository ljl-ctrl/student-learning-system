import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import CoachSaveFollowupModal from '@/components/coach/CoachSaveFollowupModal.vue'
import CoachView from '@/views/CoachView.vue'
import type { CoachMeta, CoachSession, CoachStudentContext } from '@/types/coach'

const mockGetStudents = vi.fn()
const mockGetMeta = vi.fn()
const mockListSessions = vi.fn()
const mockListCases = vi.fn()
const mockGetStudentContext = vi.fn()
const mockCreateSession = vi.fn()
const mockPatchSession = vi.fn()
const mockSaveFollowup = vi.fn()

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: {
      ...actual.api,
      getStudents: (...args: unknown[]) => mockGetStudents(...args),
    },
  }
})

vi.mock('@/api/coach', () => ({
  coachApi: {
    getMeta: (...args: unknown[]) => mockGetMeta(...args),
    listSessions: (...args: unknown[]) => mockListSessions(...args),
    listCases: (...args: unknown[]) => mockListCases(...args),
    getStudentContext: (...args: unknown[]) => mockGetStudentContext(...args),
    createSession: (...args: unknown[]) => mockCreateSession(...args),
    patchSession: (...args: unknown[]) => mockPatchSession(...args),
    getSession: vi.fn(),
    deleteSession: vi.fn(),
    createCase: vi.fn(),
    deleteCase: vi.fn(),
    searchKb: vi.fn().mockResolvedValue([]),
    getKbDoc: vi.fn(),
    getLearnIndex: vi.fn().mockResolvedValue([]),
    getLearnLesson: vi.fn(),
    chatStream: vi.fn(),
    recordStream: vi.fn(),
    reviewStream: vi.fn(),
    saveFollowup: (...args: unknown[]) => mockSaveFollowup(...args),
  },
}))

const SAMPLE_META: CoachMeta = {
  prompt_versions: { base: { chars: 4161, sha256: 'abc' } },
  hints: [{ t: '家长说太贵了', q: '家长说我们比别家贵怎么办？' }],
  styles: [
    { key: 'guide', label: '引导式' },
    { key: 'explain', label: '讲解式' },
    { key: 'brief', label: '简洁式' },
  ],
  virtual_presets: [
    {
      id: 'preset_price_sensitive',
      label: '价格敏感型 · 初二妈妈',
      summary: '反复比价',
      case: {
        cs_stuName: '小雨',
        cs_grade: '初二',
        cs_role: '妈妈',
        cs_parName: '王女士',
        cs_parJob: '会计',
        cs_budget: '价格敏感，会反复比价',
        cs_situation: '数学 68 分',
        cs_concern: '怕花冤枉钱',
        cs_extra: '',
      },
    },
    {
      id: 'preset_2',
      label: '拖延观望型 · 高一爸爸',
      summary: '觉得不急',
      case: {
        cs_stuName: '子轩',
        cs_grade: '高一',
        cs_role: '爸爸',
        cs_parName: '陈先生',
        cs_parJob: '工程师',
        cs_budget: '愿意投入，但要看到效果',
        cs_situation: '期中及格线',
        cs_concern: '等期末再看',
        cs_extra: '',
      },
    },
  ],
  emotions: ['观望', '防备', '犹豫', '感兴趣', '信任', '反感'],
  assets: { kb_sections: 133, learn_consultant: 12, learn_manager: 12 },
  llm_status: { configured: true, mode: 'llm', model: 'deepseek-flash', base_url_host: 'api.deepseek.com' },
  role: 'owner',
}

const SAMPLE_CTX: CoachStudentContext = {
  student: {
    id: 'S001',
    name: '小禾',
    grade: '初二',
    school: '第一中学',
    campus: '中心校区',
    stage: 'consulting',
    stage_label: '咨询中',
    subjects: ['数学'],
    core_needs: '一次函数应用题不稳',
  },
  counts: {
    lessons: 2,
    exams: 1,
    baseline_papers: 1,
    ongoing_papers: 0,
    followups: 1,
    parent_meetings: 0,
    packages: 1,
    plans: 1,
    baseline_reports: 0,
  },
  truncated: false,
  truncated_note: '',
  brief_text: '姓名：小禾（S001）',
  suggested_case: {
    cs_stuName: '小禾',
    cs_grade: '初二',
    cs_role: '',
    cs_parName: '何女士',
    cs_parJob: '',
    cs_budget: '',
    cs_situation: '一次函数应用题不稳',
    cs_concern: '一次函数应用题不稳',
    cs_extra: '',
  },
}

const DRILL_SESSION: CoachSession = {
  id: 'cs_1',
  owner_id: 'owner',
  campus: '',
  title: '陪练 · 小禾',
  mode: 'train',
  style: 'guide',
  target_mode: 'real',
  student_id: 'S001',
  student_name: '小禾',
  case: SAMPLE_CTX.suggested_case,
  view_state: 'train',
  pinned: false,
  use_kb: true,
  messages: [
    { id: 'm1', role: 'user', content: '家长您好，先聊聊孩子情况。' },
    { id: 'm2', role: 'assistant', content: '我觉得价格有点高。\n【情绪：犹豫】', view_state: 'train', emotion: { label: '犹豫', raw: '【情绪：犹豫】' } },
  ],
  created_at: '2026-12-25T10:00:00+08:00',
  updated_at: '2026-12-25T10:01:00+08:00',
}

describe('CoachView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockGetMeta.mockResolvedValue(SAMPLE_META)
    mockListSessions.mockResolvedValue([DRILL_SESSION])
    mockListCases.mockResolvedValue([])
    mockGetStudents.mockResolvedValue({
      items: [{ id: 'S001', name: '小禾', grade: '初二', school: '第一中学', campus: '中心校区', stage: 'consulting', subjects: ['数学'], owner: '班主任A' }],
      total: 1,
    })
    mockGetStudentContext.mockResolvedValue(SAMPLE_CTX)
    mockPatchSession.mockImplementation(async (_id, patch) => ({ ...DRILL_SESSION, ...patch }))
    mockCreateSession.mockResolvedValue(DRILL_SESSION)
    mockSaveFollowup.mockResolvedValue({ ok: true, target_type: 'followup', student_id: 'S001', record: {} })
  })

  it('loads real student context read-only, displays emotion badge, and never auto-writes followups', async () => {
    const wrapper = mount(CoachView)
    await flushPromises()

    expect(wrapper.text()).toContain('AI 谈单教练 Jonny')
    expect(wrapper.text()).toContain('133 篇知识库')
    expect(wrapper.text()).toContain('只读已连接')
    expect(wrapper.text()).toContain('当前情绪：犹豫')
    expect(mockSaveFollowup).not.toHaveBeenCalled()

    // Toggle to virtual preset mode in analysis tab
    const analysisTab = wrapper.findAll('[role="tab"]').find((el) => el.text().includes('分析诊断'))
    expect(analysisTab).toBeTruthy()
    await analysisTab!.trigger('click')
    expect(wrapper.text()).toContain('问诊分析')
    expect(wrapper.text()).toContain('录音文字稿复盘')
  })

  it('smart-preselects followup vs renewal in CoachSaveFollowupModal based on student stage', async () => {
    const modalConsult = mount(CoachSaveFollowupModal, {
      props: {
        open: false,
        initialContent: '谈单要点',
        studentContext: SAMPLE_CTX,
        saving: false,
      },
      global: { stubs: { Teleport: true } },
    })
    await modalConsult.setProps({ open: true })
    await flushPromises()
    expect((modalConsult.find('input[value="followup"]').element as HTMLInputElement).checked).toBe(true)

    const enrolledCtx: CoachStudentContext = {
      ...SAMPLE_CTX,
      student: { ...SAMPLE_CTX.student, stage: 'enrolled', stage_label: '已成交' },
    }
    const modalEnrolled = mount(CoachSaveFollowupModal, {
      props: {
        open: false,
        initialContent: '续课要点',
        studentContext: enrolledCtx,
        saving: false,
      },
      global: { stubs: { Teleport: true } },
    })
    await modalEnrolled.setProps({ open: true })
    await flushPromises()
    expect((modalEnrolled.find('input[value="renewal"]').element as HTMLInputElement).checked).toBe(true)
  })
})
