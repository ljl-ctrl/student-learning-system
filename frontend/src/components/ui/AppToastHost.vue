<script setup lang="ts">
import { AlertCircle, CheckCircle2, Info, TriangleAlert, X } from 'lucide-vue-next'
import { useToastStore } from '@/stores/toast'

const toastStore = useToastStore()

function iconFor(tone: string) {
  if (tone === 'success') return CheckCircle2
  if (tone === 'warning') return TriangleAlert
  if (tone === 'danger') return AlertCircle
  return Info
}
</script>

<template>
  <Teleport to="body">
    <div class="toast-stack" role="region" aria-label="系统通知" aria-live="polite">
      <TransitionGroup name="toast-slide">
        <div
          v-for="item in toastStore.items"
          :key="item.id"
          class="toast-item"
          :class="`toast-item--${item.tone}`"
          role="status"
        >
          <component :is="iconFor(item.tone)" :size="18" class="toast-icon" aria-hidden="true" />
          <div class="toast-text">{{ item.message }}</div>
          <button
            type="button"
            class="toast-close"
            aria-label="关闭提示"
            @click="toastStore.remove(item.id)"
          >
            <X :size="14" aria-hidden="true" />
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-stack {
  position: fixed;
  bottom: var(--space-5);
  right: var(--space-5);
  z-index: var(--z-toast);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  max-width: min(400px, calc(100vw - 24px));
  pointer-events: none;
}

@media (max-width: 1023px) {
  .toast-stack {
    top: calc(var(--topbar-height) + var(--space-2));
    bottom: auto;
    right: var(--space-3);
    left: var(--space-3);
    max-width: none;
  }
}

.toast-item {
  pointer-events: auto;
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text-primary);
  box-shadow: var(--shadow-md);
  font-size: var(--font-size-aux);
  line-height: var(--line-height-normal);
}

.toast-item--success {
  border-color: var(--color-success-border);
  background-color: var(--color-success-soft);
  color: var(--color-success);
}

.toast-item--warning {
  border-color: var(--color-warning-border);
  background-color: var(--color-warning-soft);
  color: var(--color-warning);
}

.toast-item--danger {
  border-color: var(--color-danger-border);
  background-color: var(--color-danger-soft);
  color: var(--color-danger);
}

.toast-item--info {
  border-color: var(--color-info-border);
  background-color: var(--color-info-soft);
  color: var(--color-info);
}

.toast-icon {
  flex-shrink: 0;
  margin-top: 1px;
}

.toast-text {
  flex: 1;
  color: var(--color-text-primary);
}

.toast-close {
  border: none;
  background: transparent;
  color: var(--color-text-muted);
  padding: 2px;
  border-radius: var(--radius-xs);
  display: inline-flex;
  align-items: center;
}

.toast-close:hover {
  background-color: var(--color-surface-muted);
  color: var(--color-text-primary);
}

.toast-slide-enter-active,
.toast-slide-leave-active {
  transition: opacity var(--transition-base), transform var(--transition-base);
}

.toast-slide-enter-from,
.toast-slide-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

@media print {
  .toast-stack {
    display: none !important;
  }
}
</style>
