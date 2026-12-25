<script setup lang="ts">
withDefaults(
  defineProps<{
    tone?: 'neutral' | 'primary' | 'success' | 'warning' | 'danger' | 'internal' | 'parent' | 'absent'
  }>(),
  {
    tone: 'neutral',
  },
)
</script>

<template>
  <span class="app-badge" :class="`app-badge--${tone}`">
    <slot />
  </span>
</template>

<style scoped>
.app-badge {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  padding: 2px var(--space-2);
  border-radius: var(--radius-pill);
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: 1.4;
  white-space: nowrap;
  border: 1px solid transparent;
}

.app-badge--neutral {
  background-color: var(--color-surface-muted);
  color: var(--color-text-secondary);
  border-color: var(--color-border-subtle);
}

.app-badge--primary {
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  border-color: var(--color-primary-border);
}

.app-badge--success {
  background-color: var(--color-success-soft);
  color: var(--color-success);
  border-color: var(--color-success-border);
}

.app-badge--warning {
  background-color: var(--color-warning-soft);
  color: var(--color-warning);
  border-color: var(--color-warning-border);
}

.app-badge--danger {
  background-color: var(--color-danger-soft);
  color: var(--color-danger);
  border-color: var(--color-danger-border);
}

.app-badge--internal {
  background-color: var(--color-internal-badge-bg);
  color: var(--color-internal-badge-text);
  border-color: var(--color-border-internal);
}

.app-badge--parent {
  background-color: var(--color-parent-badge-bg);
  color: var(--color-parent-badge-text);
  border-color: var(--color-border-parent);
}

.app-badge--absent {
  background-color: var(--color-absent-soft);
  color: var(--color-absent);
  border-color: var(--color-absent-border);
}
</style>
