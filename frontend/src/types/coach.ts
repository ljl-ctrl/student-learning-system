export type CoachMode = 'consult' | 'record' | 'train'
export type CoachStyle = 'guide' | 'explain' | 'brief'
export type CoachTargetMode = 'real' | 'virtual'
export type CoachViewState = 'train' | 'coach'
export type CoachRecordKind = 'outbound' | 'meeting'
export type CoachChatAction = 'chat' | 'summon' | 'resume'
export type CoachLearnTrack = 'consultant' | 'manager'
export type CoachSaveTargetType = 'followup' | 'renewal'

export interface CoachEmotion {
  label: '观望' | '防备' | '犹豫' | '感兴趣' | '信任' | '反感'
  raw: string
}

export interface CoachKbRef {
  id: string
  no?: number
  title: string
  chapter: string
  section?: string
  minutes?: number
  score: number
  excerpt: string
}

export interface CoachKbDoc extends CoachKbRef {
  content: string
}

export interface CoachLearnItem {
  no: number
  disp?: number
  batch?: number
  title: string
  summary?: string
  chars?: number
  minutes?: number
  file: string
}

export interface CoachLearnLesson extends CoachLearnItem {
  content?: string
  sections?: { title?: string; heading?: string; body?: string; text?: string; content?: string; items?: string[] }[]
  blocks?: { type?: string; text?: string; items?: string[] }[]
}

export interface CoachCaseData {
  cs_stuName: string
  cs_grade: string
  cs_role: string
  cs_parName: string
  cs_parJob: string
  cs_budget: string
  cs_situation: string
  cs_concern: string
  cs_extra: string
}

export interface CoachVirtualPreset {
  id: string
  label: string
  summary: string
  case: CoachCaseData
}

export interface CoachSavedCase {
  id: string
  owner_id: string
  campus: string
  name: string
  case: CoachCaseData
  created_at: string
  updated_at: string
}

export interface CoachHint {
  t: string
  q: string
}

export interface CoachMeta {
  prompt_versions: Record<string, { chars: number; sha256: string }>
  hints: CoachHint[]
  styles: { key: CoachStyle; label: string }[]
  virtual_presets: CoachVirtualPreset[]
  emotions: CoachEmotion['label'][]
  assets: {
    kb_sections: number
    learn_consultant: number
    learn_manager: number
  }
  llm_status: {
    configured: boolean
    mode: string
    model: string
    base_url_host: string
  }
  role: string
}

export interface CoachMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  view_state?: CoachViewState
  emotion?: CoachEmotion | null
  kb_refs?: CoachKbRef[]
  created_at?: string
}

export interface CoachSession {
  id: string
  owner_id: string
  campus: string
  title: string
  mode: CoachMode
  style: CoachStyle
  target_mode: CoachTargetMode
  student_id: string | null
  student_name: string
  case: Partial<CoachCaseData>
  view_state: CoachViewState
  pinned: boolean
  use_kb: boolean
  messages: CoachMessage[]
  created_at: string
  updated_at: string
}

export interface CoachStudentContext {
  student: {
    id: string
    name: string
    grade: string
    school: string
    campus: string
    stage: string
    stage_label: string
    subjects: string[]
    core_needs: string
  }
  counts: {
    lessons: number
    exams: number
    baseline_papers: number
    ongoing_papers: number
    followups: number
    parent_meetings: number
    packages: number
    plans: number
    baseline_reports: number
  }
  truncated: boolean
  truncated_note: string
  brief_text: string
  suggested_case: CoachCaseData
}

export interface CoachStreamMetaPayload {
  session_id: string
  mode: CoachMode
  view_state: CoachViewState
  kb_refs: CoachKbRef[]
  model: string
}

export interface CoachStreamDonePayload {
  session_id: string
  message: CoachMessage
  emotion: CoachEmotion | null
  kb_refs: CoachKbRef[]
  session: CoachSession
}
