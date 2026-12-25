<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BarChart3,
  CalendarDays,
  CheckSquare,
  ChevronDown,
  GraduationCap,
  Menu,
  MessageSquareHeart,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Users,
  X,
} from 'lucide-vue-next'
import GlobalStudentSearch from './GlobalStudentSearch.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import AppBadge from '@/components/ui/AppBadge.vue'
import { isDemoRoleHeaderEnabled } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useAppDataStore } from '@/stores/appData'
import { useToastStore } from '@/stores/toast'
import {
  canAccessIntegrations,
  canAccessManagement,
} from '@/utils/permissions'
import { ALL_DEMO_ROLES, ROLE_LABEL } from '@/utils/labels'
import type { DemoRole } from '@/types/api'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const showRoleSwitcher = isDemoRoleHeaderEnabled()
const showIntegrationsNav = computed(() =>
  showRoleSwitcher || ['owner', 'campus_manager'].includes(session.me?.role ?? session.role),
)
const isStudentList = computed(() => route.name === 'students')
const showGlobalSearch = computed(() =>
  !isStudentList.value && route.name !== 'workbench' && route.name !== 'management' && route.name !== 'integrations' &&
    route.name !== 'coach' && route.name !== 'student-meetings' && route.name !== 'student-plan',
)
const desktopCollapsed = ref(false)
const mobileMenuOpen = ref(false)
const switching = ref(false)
const desktopSearchRef = ref<{ focusInput: () => void } | null>(null)
const mobileSearchRef = ref<{ focusInput: () => void } | null>(null)

const navItems = computed(() => [
  { to: '/workbench', label: '待办工作台', icon: CheckSquare },
  { to: '/students', label: '学生档案', icon: Users },
  { to: '/management', label: '运营与风控', icon: BarChart3 },
  { to: '/integrations', label: '集成状态', icon: Plug },
  { to: '/coach', label: 'AI 谈单教练', icon: MessageSquareHeart },
].filter(item => item.to !== '/integrations' || showIntegrationsNav.value))

const currentRoleLabel = computed(() => (session.me ? ROLE_LABEL[session.me.role] : ROLE_LABEL[session.role]))

function isNavActive(target: string): boolean {
  if (target === '/workbench') {
    return route.path === '/workbench' || route.path.startsWith('/lessons/')
  }
  return route.path.startsWith(target)
}

watch(
  () => route.fullPath,
  () => {
    mobileMenuOpen.value = false
  },
)

async function handleSwitchRole(nextRole: DemoRole) {
  if (switching.value || session.role === nextRole) return
  switching.value = true
  try {
    await session.switchRole(nextRole)
    appData.resetAll()
    toast.info(`已切换身份：${ROLE_LABEL[nextRole]}`, 2400)
    if (
      (nextRole === 'homeroom' || nextRole === 'consultant') &&
      route.path.startsWith('/lessons/')
    ) {
      await router.replace('/workbench')
    } else if (route.path.startsWith('/management') && !canAccessManagement(nextRole)) {
      await router.replace('/workbench')
    } else if (route.path.startsWith('/integrations') && !canAccessIntegrations(nextRole)) {
      await router.replace('/workbench')
    }
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '切换身份失败')
  } finally {
    switching.value = false
  }
}

function handleGlobalKeydown(event: KeyboardEvent) {
  if (!isStudentList.value && !showGlobalSearch.value) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    if (isStudentList.value) {
      const input = document.getElementById('student-list-search') as HTMLInputElement | null
      input?.focus()
      input?.select()
    } else if (window.innerWidth < 1024) {
      mobileSearchRef.value?.focusInput()
    } else {
      desktopSearchRef.value?.focusInput()
    }
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleGlobalKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleGlobalKeydown)
})
</script>

<template>
  <div class="shell" :class="{ 'is-collapsed': desktopCollapsed }">
    <!-- 桌面侧栏 -->
    <aside class="sidebar" aria-label="主导航">
      <div class="sidebar__brand">
        <span class="sidebar__logo" aria-hidden="true">
          <GraduationCap :size="18" />
        </span>
        <span class="sidebar__brand-text">学情系统</span>
      </div>

      <nav class="sidebar__nav">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ 'is-active': isNavActive(item.to) }"
          :title="item.label"
        >
          <component :is="item.icon" :size="18" class="nav-item__icon" aria-hidden="true" />
          <span class="nav-item__label">{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="sidebar__footer">
        <button
          type="button"
          class="collapse-btn"
          :aria-label="desktopCollapsed ? '展开侧栏' : '收起侧栏'"
          @click="desktopCollapsed = !desktopCollapsed"
        >
          <PanelLeftOpen v-if="desktopCollapsed" :size="17" aria-hidden="true" />
          <PanelLeftClose v-else :size="17" aria-hidden="true" />
          <span class="collapse-btn__label">收起导航</span>
        </button>
      </div>
    </aside>

    <!-- 右侧内容区 -->
    <div class="shell__main-wrap">
      <header class="topbar">
        <div class="topbar__left">
          <button
            type="button"
            class="mobile-menu-btn"
            aria-label="打开导航菜单"
            @click="mobileMenuOpen = true"
          >
            <Menu :size="20" aria-hidden="true" />
          </button>

          <RouterLink to="/workbench" class="mobile-brand">
            <GraduationCap :size="18" aria-hidden="true" />
            <span>学情系统</span>
          </RouterLink>

          <div v-if="showGlobalSearch" class="topbar__search">
            <GlobalStudentSearch ref="desktopSearchRef" />
          </div>
        </div>

        <div class="topbar__right">
          <div v-if="session.me" class="topbar__meta">
            <AppBadge v-if="showRoleSwitcher && session.me.demo" tone="warning">演示样本</AppBadge>
            <span class="meta-date tabular-nums" title="业务日期">
              <CalendarDays :size="14" aria-hidden="true" />
              {{ session.me.today }}
            </span>
          </div>

          <div
            v-if="showRoleSwitcher"
            class="role-switcher"
            :class="{ 'is-disabled': switching }"
            aria-label="开发模式模拟身份切换"
          >
            <span class="role-switcher__label">{{ currentRoleLabel }}</span>
            <ChevronDown :size="14" class="role-switcher__icon" aria-hidden="true" />
            <select
              class="role-select"
              :value="session.role"
              :disabled="switching"
              aria-label="切换 5 类模拟身份"
              @change="handleSwitchRole(($event.target as HTMLSelectElement).value as DemoRole)"
            >
              <option v-for="r in ALL_DEMO_ROLES" :key="r" :value="r">
                {{ ROLE_LABEL[r] }}
              </option>
            </select>
          </div>

          <div v-if="session.me" class="topbar__user">
            <span class="user-name">{{ session.me.name }}</span>
            <span v-if="!showRoleSwitcher" class="user-role">{{ currentRoleLabel }}</span>
          </div>
        </div>
      </header>

      <div v-if="showGlobalSearch" class="mobile-search-bar">
        <GlobalStudentSearch ref="mobileSearchRef" />
      </div>

      <main class="main-content">
        <slot />
      </main>
    </div>

    <!-- 小屏抽屉导航 (<1024px) -->
    <AppDrawer
      :open="mobileMenuOpen"
      title="学情系统"
      side="left"
      width="240px"
      @close="mobileMenuOpen = false"
    >
      <template #header-extra>
        <AppBadge v-if="showRoleSwitcher && session.me?.demo" tone="warning">演示</AppBadge>
      </template>

      <nav class="drawer-nav" aria-label="移动端主导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="drawer-nav-item"
          :class="{ 'is-active': isNavActive(item.to) }"
          @click="mobileMenuOpen = false"
        >
          <component :is="item.icon" :size="18" aria-hidden="true" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div v-if="session.me" class="drawer-meta">
        <div class="drawer-meta-row">
          <span class="text-caption">当前身份</span>
          <span>{{ session.me.name }}（{{ currentRoleLabel }}）</span>
        </div>
        <div class="drawer-meta-row">
          <span class="text-caption">校区</span>
          <span>{{ session.me.campus }}</span>
        </div>
        <div class="drawer-meta-row">
          <span class="text-caption">业务日期</span>
          <span class="tabular-nums">{{ session.me.today }}</span>
        </div>
      </div>

      <template #footer>
        <button type="button" class="drawer-close-hint" @click="mobileMenuOpen = false">
          <X :size="15" aria-hidden="true" />
          <span>关闭菜单</span>
        </button>
      </template>
    </AppDrawer>
  </div>
</template>

<style src="@/styles/modules/app-shell.css" scoped></style>
