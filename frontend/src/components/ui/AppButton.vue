<script setup lang="ts">
import { Loader2 } from 'lucide-vue-next'

withDefaults(
  defineProps<{
    variant?: 'primary' | 'secondary' | 'soft' | 'ghost' | 'danger' | 'upload'
    size?: 'sm' | 'md' | 'lg'
    type?: 'button' | 'submit' | 'reset'
    disabled?: boolean
    loading?: boolean
    block?: boolean
    iconOnly?: boolean
  }>(),
  {
    variant: 'secondary',
    size: 'md',
    type: 'button',
    disabled: false,
    loading: false,
    block: false,
    iconOnly: false,
  },
)
</script>

<template>
  <button
    :type="type"
    :disabled="disabled || loading"
    :aria-busy="loading || undefined"
    class="app-btn"
    :class="[
      `app-btn--${variant === 'upload' ? 'soft' : variant}`,
      `app-btn--${size}`,
      {
        'app-btn--block': block,
        'app-btn--icon-only': iconOnly,
        'is-loading': loading,
      },
    ]"
  >
    <span class="app-btn__content">
      <slot />
    </span>
    <span v-if="loading" class="app-btn__spinner-wrap" aria-hidden="true">
      <Loader2 class="app-btn__spinner" :size="size === 'sm' ? 14 : 16" />
    </span>
  </button>
</template>

<style scoped>
.app-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  font-weight: var(--font-weight-medium);
  line-height: 1;
  white-space: nowrap;
  user-select: none;
  transition:
    background-color var(--transition-fast),
    background var(--transition-fast),
    border-color var(--transition-fast),
    color var(--transition-fast),
    box-shadow var(--transition-fast),
    transform var(--transition-fast);
}

.app-btn:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--color-focus-ring);
}

.app-btn:disabled {
  cursor: not-allowed;
  opacity: 0.55;
  transform: none;
  box-shadow: none;
}

.app-btn__content {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

.app-btn__content :deep(> svg.lucide) {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}

.app-btn--sm .app-btn__content :deep(> svg.lucide) {
  width: 14px;
  height: 14px;
}

.app-btn.is-loading .app-btn__content {
  visibility: hidden;
}

.app-btn__spinner-wrap {
  position: absolute;
  inset: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.app-btn--block {
  width: 100%;
}

/* === 尺寸与最小宽度 === */
.app-btn--sm {
  height: var(--control-height-sm);
  min-width: var(--control-min-width-sm);
  padding: 0 var(--space-3);
  font-size: var(--font-size-aux);
  font-weight: var(--font-weight-medium);
}

.app-btn--md {
  height: var(--control-height-md);
  min-width: var(--control-min-width-md);
  padding: 0 var(--space-4);
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
}

.app-btn--lg {
  height: var(--control-height-lg);
  min-width: var(--control-min-width-lg);
  padding: 0 var(--space-5);
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
}

.app-btn--icon-only {
  min-width: 0;
  padding: 0;
}

.app-btn--sm.app-btn--icon-only {
  width: var(--control-height-sm);
}

.app-btn--md.app-btn--icon-only {
  width: var(--control-height-md);
}

.app-btn--lg.app-btn--icon-only {
  width: var(--control-height-lg);
}

/* === 5 级视觉层级 === */
.app-btn--primary {
  background: var(--color-primary-gradient);
  color: var(--color-text-inverse);
  box-shadow: var(--shadow-btn-primary);
}

.app-btn--primary:hover:not(:disabled) {
  background: var(--color-primary-gradient-hover);
  box-shadow: var(--shadow-btn-primary-hover);
  transform: translateY(-1px);
}

.app-btn--primary:active:not(:disabled) {
  background: var(--color-primary-active);
  box-shadow: var(--shadow-sm);
  transform: translateY(0);
}

.app-btn--secondary {
  background-color: var(--color-surface);
  border-color: var(--color-border-strong);
  color: var(--color-text-secondary);
  box-shadow: var(--shadow-sm);
}

.app-btn--secondary:hover:not(:disabled) {
  background-color: #F1F5F9;
  border-color: #94A3B8;
  color: var(--color-text-primary);
}

.app-btn--secondary:active:not(:disabled) {
  background-color: var(--color-surface-muted);
  box-shadow: none;
}

.app-btn--soft {
  background-color: var(--color-primary-soft);
  border-color: var(--color-primary-soft-border);
  color: var(--color-primary-soft-text);
  box-shadow: none;
}

.app-btn--soft:hover:not(:disabled) {
  background-color: var(--color-primary-soft-hover);
  border-color: var(--color-primary-border);
  color: var(--color-primary-hover);
}

.app-btn--soft:active:not(:disabled) {
  background-color: #CFE0F7;
}

.app-btn--ghost {
  background-color: transparent;
  border-color: transparent;
  color: #475569;
  box-shadow: none;
}

.app-btn--ghost:hover:not(:disabled) {
  background-color: var(--color-surface-muted);
  color: var(--color-text-primary);
}

.app-btn--ghost:active:not(:disabled) {
  background-color: var(--color-border);
}

.app-btn--danger {
  background-color: var(--color-danger-soft);
  border-color: var(--color-danger-border);
  color: var(--color-danger);
  box-shadow: none;
}

.app-btn--danger:hover:not(:disabled) {
  background-color: var(--color-danger);
  border-color: var(--color-danger);
  color: var(--color-text-inverse);
}

.app-btn--danger:active:not(:disabled) {
  filter: brightness(0.92);
}

.app-btn__spinner {
  animation: app-spin 0.8s linear infinite;
}

@media (max-width: 1023px) {
  .app-btn--sm,
  .app-btn--md {
    min-height: var(--touch-target-min);
  }
  .app-btn--sm.app-btn--icon-only,
  .app-btn--md.app-btn--icon-only {
    min-width: var(--touch-target-min);
  }
}

@keyframes app-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
