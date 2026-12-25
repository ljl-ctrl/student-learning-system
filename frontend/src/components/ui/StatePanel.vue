<script setup lang="ts">
import { AlertCircle, Inbox, Loader2, RefreshCw } from 'lucide-vue-next'
import AppButton from './AppButton.vue'

withDefaults(
  defineProps<{
    mode: 'loading' | 'empty' | 'error'
    title?: string
    description?: string
    retryLabel?: string
  }>(),
  {
    retryLabel: '重试',
  },
)

const emit = defineEmits<{
  retry: []
}>()
</script>

<template>
  <div class="state-panel" :class="`state-panel--${mode}`">
    <Loader2 v-if="mode === 'loading'" class="state-icon is-spinning" :size="24" aria-hidden="true" />
    <AlertCircle v-else-if="mode === 'error'" class="state-icon" :size="24" aria-hidden="true" />
    <Inbox v-else class="state-icon" :size="24" aria-hidden="true" />

    <p class="state-title">
      {{ title || (mode === 'loading' ? '正在加载数据…' : mode === 'error' ? '加载失败' : '暂无记录') }}
    </p>
    <p v-if="description" class="state-desc">{{ description }}</p>

    <div v-if="mode === 'error'" class="state-actions">
      <AppButton variant="secondary" size="sm" @click="emit('retry')">
        <RefreshCw :size="14" aria-hidden="true" />
        {{ retryLabel }}
      </AppButton>
    </div>
    <div v-if="$slots.action" class="state-actions">
      <slot name="action" />
    </div>
  </div>
</template>

<style scoped>
.state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: var(--space-8) var(--space-4);
  gap: var(--space-2);
  color: var(--color-text-muted);
}

.state-panel--error .state-icon {
  color: var(--color-danger);
}

.state-panel--loading .state-icon {
  color: var(--color-primary);
}

.state-title {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-primary);
}

.state-desc {
  max-width: 44ch;
  font-size: var(--font-size-aux);
  color: var(--color-text-muted);
}

.state-actions {
  margin-top: var(--space-2);
}

.is-spinning {
  animation: state-spin 0.9s linear infinite;
}

@keyframes state-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
