import type { DemoRole } from '@/types/api'

/**
 * 全站 5 类内部角色的集中能力判定，权限严格由大到小：
 * owner（大老板，全校区全部权限）
 * > campus_manager（校区老板，本校区全部权限）
 * > academic_lead（教务负责人，仅次于校区老板）
 * > homeroom（班主任） == consultant（课程顾问，两者权限一致）
 * 真正鉴权始终以后端接口校验为准，这里只控制界面入口与提示文案。
 */
export const ALL_ROLES: DemoRole[] = ['owner', 'campus_manager', 'academic_lead', 'homeroom', 'consultant']
export const MANAGER_ROLES: DemoRole[] = ['owner', 'campus_manager', 'academic_lead']
export const OWNER_LEVEL_ROLES: DemoRole[] = ['owner', 'campus_manager']

export const OPS_ROLES: DemoRole[] = MANAGER_ROLES
export const ENROLL_ROLES: DemoRole[] = ALL_ROLES
export const ACADEMIC_WRITE_ROLES: DemoRole[] = ALL_ROLES
export const EXAM_REVIEW_ROLES: DemoRole[] = ALL_ROLES
export const MEETING_ROLES: DemoRole[] = ALL_ROLES
export const RENEWAL_ROLES: DemoRole[] = ALL_ROLES
export const CONSULTATION_WRITE_ROLES: DemoRole[] = ALL_ROLES
export const PLAN_WRITE_ROLES: DemoRole[] = ALL_ROLES

export function canEnrollStudent(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canEditStudentProfile(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canAddFollowup(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canCreateFeedback(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canEditAssessment(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canArchiveAssessment(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canEditConsultation(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canWritePlan(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canManageExams(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canManageReminderRules(role: DemoRole): boolean {
  return OWNER_LEVEL_ROLES.includes(role)
}

export function canAccessExamReview(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canAccessMeetings(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canAccessRenewals(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}

export function canManagePackages(role: DemoRole): boolean {
  return MANAGER_ROLES.includes(role)
}

export function canAccessManagement(role: DemoRole): boolean {
  return MANAGER_ROLES.includes(role)
}

export function canAccessIntegrations(role: DemoRole): boolean {
  return MANAGER_ROLES.includes(role)
}

export function canAccessCoach(role: DemoRole): boolean {
  return ALL_ROLES.includes(role)
}
