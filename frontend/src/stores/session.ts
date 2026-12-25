import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, isDemoRoleHeaderEnabled, setApiDemoRole } from '@/api/client'
import type { DemoRole, Me } from '@/types/api'

import { ALL_DEMO_ROLES } from '@/utils/labels'

const DEMO_ROLE_STORAGE_KEY = 'learning_demo_role'

function readInitialRole(): DemoRole {
  if (!isDemoRoleHeaderEnabled()) return 'homeroom'
  try {
    const saved = window.sessionStorage.getItem(DEMO_ROLE_STORAGE_KEY) as DemoRole | null
    if (saved && ALL_DEMO_ROLES.includes(saved)) return saved
  } catch {
    // ignore storage errors
  }
  return 'homeroom'
}

export const useSessionStore = defineStore('session', () => {
  const role = ref<DemoRole>(readInitialRole())
  const me = ref<Me | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const roleVersion = ref(0)

  const today = computed(() => me.value?.today ?? '')
  const canCreateFeedback = computed(() => me.value?.actions.includes('feedback.create') ?? false)
  const canParseFeedback = computed(() => me.value?.actions.includes('feedback.parse') ?? false)
  const canReadPackages = computed(
    () => me.value?.actions.includes('package.read') ?? false,
  )

  setApiDemoRole(role.value)

  async function loadMe() {
    loading.value = true
    error.value = null
    try {
      setApiDemoRole(role.value)
      me.value = await api.getMe()
      if (!isDemoRoleHeaderEnabled()) role.value = me.value.role
    } catch (err) {
      error.value = err instanceof Error ? err.message : '加载当前身份失败'
      throw err
    } finally {
      loading.value = false
    }
  }

  async function switchRole(nextRole: DemoRole) {
    if (role.value === nextRole && me.value) return
    const prevMe = me.value
    const prevRole = role.value
    role.value = nextRole
    setApiDemoRole(nextRole)
    try {
      await loadMe()
      try {
        window.sessionStorage.setItem(DEMO_ROLE_STORAGE_KEY, nextRole)
      } catch {
        // ignore storage errors
      }
      roleVersion.value += 1
    } catch (err) {
      // 切换失败时回滚上一身份，避免界面白屏或丢失 me
      role.value = prevRole
      me.value = prevMe
      setApiDemoRole(prevRole)
      throw err
    }
  }

  return {
    role,
    me,
    loading,
    error,
    roleVersion,
    today,
    canCreateFeedback,
    canParseFeedback,
    canReadPackages,
    loadMe,
    switchRole,
  }
})
