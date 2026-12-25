<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterView } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import AppToastHost from '@/components/ui/AppToastHost.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { useSessionStore } from '@/stores/session'

const session = useSessionStore()
const initFailed = ref(false)

async function init() {
  initFailed.value = false
  try {
    await session.loadMe()
  } catch {
    initFailed.value = true
  }
}

onMounted(() => {
  init()
})
</script>

<template>
  <AppShell>
    <div v-if="initFailed && !session.me" class="surface-card init-error-card">
      <StatePanel
        mode="error"
        title="无法加载当前用户信息"
        :description="session.error || '请稍后重试。'"
        retry-label="重新连接"
        @retry="init"
      />
    </div>
    <RouterView v-else :key="`${session.roleVersion}`" />
  </AppShell>
  <AppToastHost />
</template>

<style scoped>
.init-error-card {
  max-width: 560px;
  margin: var(--space-8) auto;
}
</style>
