import { describe, expect, it } from 'vitest'
import {
  classifyDueGroup,
  createEmptyEvidence,
  generateIdempotencyKey,
  groupTasksByDue,
  hasEventWeaknessOrRisk,
  validateDualFeedback,
} from '../feedback'
import type { Task, TimelineEvent } from '@/types/api'

describe('feedback utilities', () => {
  it('classifies due dates strictly against provided /me today value', () => {
    expect(classifyDueGroup('2026-11-15', '2026-11-16')).toBe('overdue')
    expect(classifyDueGroup('2026-11-16', '2026-11-16')).toBe('today')
    expect(classifyDueGroup('2026-11-17', '2026-11-16')).toBe('upcoming')
  })

  it('keeps paper reminders out of deadline groups', () => {
    const tasks: Task[] = [
      { id: '1', kind: 'collect_paper', student_id: 'S1', name: 'A', subject: '数学', reason: 'r1', due_on: '2026-11-15', object_id: 'EX1', action: '查看' },
      { id: '2', kind: 'feedback', student_id: 'S2', name: 'B', subject: '数学', reason: 'r2', due_on: '2026-11-16', object_id: 'L1', action: '写反馈' },
      { id: '3', kind: 'renewal', student_id: 'S3', name: 'C', subject: '数学', reason: 'r3', due_on: '2026-11-17', object_id: 'P1', action: '看课包' },
    ]
    const grouped = groupTasksByDue(tasks, '2026-11-16')
    expect(grouped.overdue).toEqual([])
    expect(grouped.papers.map((t) => t.id)).toEqual(['1'])
    expect(grouped.today.map((t) => t.id)).toEqual(['2'])
    expect(grouped.upcoming.map((t) => t.id)).toEqual(['3'])
  })

  it('generates valid idempotency keys matching OpenAPI contract regex', () => {
    const key = generateIdempotencyKey('L001', 'S001')
    expect(key.length).toBeGreaterThanOrEqual(8)
    expect(key.length).toBeLessThanOrEqual(128)
    expect(key).toMatch(/^[a-zA-Z0-9._-]+$/)
  })

  it('detects explicit timeline risks', () => {
    const event: TimelineEvent = {
      kind: 'feedback',
      occurred_at: '2026-11-16T10:00:00+08:00',
      source_id: 'FB-1',
      revision: 1,
      text: 'raw',
      next_action: '',
      internal_evidence: {
        ...createEmptyEvidence(),
        risk_flags: ['需复测'],
      },
    }
    expect(hasEventWeaknessOrRisk(event)).toBe(true)
  })

  it('validates dual-track submission payloads accurately', () => {
    expect(validateDualFeedback('', '家长您好')).toContain('原始课堂总结')

    expect(validateDualFeedback('有内容', '   ')).toContain('家长')
    expect(validateDualFeedback('有内容', '家长您好！')).toBeNull()
  })
})
