import { describe, expect, it } from 'vitest'
import { makeIdempotencyKey, resolveSourceLink } from '../sourceLinks'
import {
  canAccessExamReview,
  canAccessManagement,
  canAccessMeetings,
  canAccessRenewals,
  canCreateFeedback,
  canEditConsultation,
  canEditStudentProfile,
  canEnrollStudent,
  canManagePackages,
  canManageReminderRules,
} from '../permissions'
import { formatAiMode, formatPackageSource, TASK_KIND_LABEL, TIMELINE_KIND_LABEL } from '../labels'

describe('resolveSourceLink', () => {
  it('maps classroom feedback lesson IDs to lesson feedback routes', () => {
    expect(resolveSourceLink({ studentId: 'S001', sourceKind: 'feedback', sourceId: 'L001' })).toEqual({
      to: '/lessons/L001/feedback/S001',
      label: '查看课堂反馈 (L001)',
    })
  })

  it('maps exam reviews and keeps subject query', () => {
    expect(
      resolveSourceLink({
        studentId: 'S001',
        sourceKind: 'exam_review',
        sourceId: 'EX-2026-T1-MID',
        subject: '数学',
      }),
    ).toEqual({
      to: '/students/S001/exams/EX-2026-T1-MID?subject=%E6%95%B0%E5%AD%A6',
      label: '查看试卷复盘 (EX-2026-T1-MID)',
    })
    expect(
      resolveSourceLink({
        studentId: 'S009',
        sourceKind: 'exam_paper',
        sourceId: 'EX-XQ-DEMO-OCT',
      })?.to,
    ).toBe('/students/S009/exams/EX-XQ-DEMO-OCT')
  })

  it('falls back to backend /api/v1/students/... route_hint', () => {
    expect(
      resolveSourceLink({
        studentId: 'S001',
        routeHint: '/api/v1/students/S001/meetings',
      })?.to,
    ).toBe('/students/S001/meetings')
    expect(
      resolveSourceLink({
        studentId: 'S001',
        routeHint: '/api/v1/students/S001/mastery',
      })?.to,
    ).toBe('/students/S001')
  })

  it('generates safe idempotency keys within length bounds', () => {
    const key = makeIdempotencyKey('plan S001/draft')
    expect(key).toMatch(/^[a-zA-Z0-9._-]+$/)
    expect(key.length).toBeGreaterThanOrEqual(8)
    expect(key.length).toBeLessThanOrEqual(120)
  })
})

describe('permissions matrix', () => {
  it('enforces the 5-role hierarchy: owner > campus_manager > academic_lead > homeroom == consultant', () => {
    for (const role of ['owner', 'campus_manager', 'academic_lead', 'homeroom', 'consultant'] as const) {
      expect(canEnrollStudent(role)).toBe(true)
      expect(canEditStudentProfile(role)).toBe(true)
      expect(canEditConsultation(role)).toBe(true)
      expect(canCreateFeedback(role)).toBe(true)
      expect(canAccessExamReview(role)).toBe(true)
      expect(canAccessMeetings(role)).toBe(true)
      expect(canAccessRenewals(role)).toBe(true)
    }

    for (const role of ['owner', 'campus_manager', 'academic_lead'] as const) {
      expect(canManagePackages(role)).toBe(true)
      expect(canAccessManagement(role)).toBe(true)
    }

    expect(canManageReminderRules('owner')).toBe(true)
    expect(canManageReminderRules('campus_manager')).toBe(true)
    expect(canManageReminderRules('academic_lead')).toBe(false)

    for (const role of ['homeroom', 'consultant'] as const) {
      expect(canManagePackages(role)).toBe(false)
      expect(canAccessManagement(role)).toBe(false)
      expect(canManageReminderRules(role)).toBe(false)
    }
  })
})

describe('human-friendly label helpers', () => {
  it('maps technical codes into Chinese display labels', () => {
    expect(formatAiMode('mock_fallback')).toBe('本地规则生成')
    expect(formatAiMode('llm')).toBe('AI 智能生成')
    expect(formatPackageSource('seed')).toBe('演示预置')
  })

  it('maps all backend timeline and task kinds into Chinese labels', () => {
    expect(TIMELINE_KIND_LABEL.remediation).toBe('错题复测')
    expect(TIMELINE_KIND_LABEL.teaching_plan).toBe('教学计划')
    expect(TIMELINE_KIND_LABEL.exam).toBe('考试记录')
    expect(TIMELINE_KIND_LABEL.renewal_record).toBe('续课跟进')
    expect(TASK_KIND_LABEL.remediation).toBe('错题复测')
  })
})
