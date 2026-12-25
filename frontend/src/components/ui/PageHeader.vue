<script setup lang="ts">
import AppBadge from './AppBadge.vue'

withDefaults(
  defineProps<{
    title: string
    subtitle?: string
    badge?: string
    badgeTone?: 'neutral' | 'primary' | 'success' | 'warning' | 'danger' | 'internal' | 'parent' | 'absent'
  }>(),
  {
    subtitle: undefined,
    badge: undefined,
    badgeTone: 'neutral',
  },
)
</script>

<template>
  <header class="ui-page-header">
    <div class="ui-page-header__left">
      <div class="ui-page-header__title-row">
        <slot name="leading" />
        <h1 class="ui-page-header__title">{{ title }}</h1>
        <AppBadge v-if="badge" :tone="badgeTone" class="tabular-nums" aria-live="polite">
          {{ badge }}
        </AppBadge>
        <slot name="meta" />
      </div>
      <p v-if="subtitle || $slots.subtitle" class="ui-page-header__subtitle">
        <slot name="subtitle">{{ subtitle }}</slot>
      </p>
    </div>

    <div v-if="$slots.actions" class="ui-page-header__actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.ui-page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3) var(--space-4);
  min-height: var(--control-height-lg);
}

.ui-page-header__left {
  min-width: 0;
  flex: 1 1 280px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ui-page-header__title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.ui-page-header__title {
  margin: 0;
  font-size: var(--font-size-title);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-tight);
  color: var(--color-text-primary);
}

.ui-page-header__subtitle {
  margin: 0;
  font-size: var(--font-size-aux);
  line-height: var(--line-height-normal);
  color: var(--color-text-muted);
}

.ui-page-header__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  flex-shrink: 0;
}

@media (max-width: 640px) {
  .ui-page-header__actions {
    width: 100%;
    justify-content: flex-start;
  }
}
</style>
