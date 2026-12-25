import type { StudentQuickFilter, StudentStatus } from '@/types/api'
import { STUDENT_STATUS_LABEL } from '@/utils/labels'

export const STUDENT_STAGE_KEYS: StudentStatus[] = [
  'consulting',
  'assessed',
  'trial',
  'enrolled',
  'studying',
  'completed',
  'lost',
]

export const STUDENT_STAGES = STUDENT_STAGE_KEYS
  .map(key => ({ key, label: STUDENT_STATUS_LABEL[key] }))

export function studentQuickFilter(value: unknown): StudentQuickFilter {
  return STUDENT_STAGES.find(({ key }) => key === value)?.key ?? 'all'
}
