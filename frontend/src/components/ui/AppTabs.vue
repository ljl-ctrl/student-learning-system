<script setup lang="ts" generic="T extends string">
export interface TabItem<K extends string = string> {
  key: K
  label: string
  count?: number
  disabled?: boolean
}

withDefaults(
  defineProps<{
    items: TabItem<T>[]
    modelValue: T
    variant?: 'underline' | 'segmented'
    ariaLabel?: string
    itemClass?: string
  }>(),
  {
    variant: 'underline',
    ariaLabel: undefined,
    itemClass: undefined,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: T]
  change: [value: T]
}>()

function select(key: T, disabled?: boolean) {
  if (disabled) return
  emit('update:modelValue', key)
  emit('change', key)
}
</script>

<template>
  <nav
    class="app-tabs"
    :class="`app-tabs--${variant}`"
    role="tablist"
    :aria-label="ariaLabel"
  >
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      role="tab"
      :disabled="item.disabled"
      :aria-selected="modelValue === item.key"
      class="app-tabs__item"
      :class="[itemClass, { 'is-active': modelValue === item.key }]"
      @click="select(item.key, item.disabled)"
    >
      <span>{{ item.label }}</span>
      <span v-if="item.count != null" class="app-tabs__count tabular-nums">{{ item.count }}</span>
    </button>
  </nav>
</template>

<style scoped>
.app-tabs {
  display: flex;
  align-items: center;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
}

.app-tabs__item {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 0;
  background: transparent;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition:
    color var(--transition-fast),
    background-color var(--transition-fast),
    border-color var(--transition-fast),
    box-shadow var(--transition-fast);
}

.app-tabs__item:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--color-focus-ring);
}

.app-tabs__item:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.app-tabs__count {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  padding: 1px 6px;
  border-radius: var(--radius-pill);
  background-color: var(--color-surface-muted);
  color: var(--color-text-muted);
}

/* === 一级底线指示条 === */
.app-tabs--underline {
  gap: var(--space-1);
  border-bottom: 1px solid var(--color-border);
  min-height: 44px;
}

.app-tabs--underline .app-tabs__item {
  height: 44px;
  padding: 0 var(--space-4);
  margin-bottom: -1px;
  border-bottom: 2px solid transparent;
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}

.app-tabs--underline .app-tabs__item:hover:not(:disabled) {
  color: var(--color-text-primary);
  background-color: var(--color-surface-hover);
}

.app-tabs--underline .app-tabs__item.is-active {
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
  border-bottom-color: var(--color-primary);
}

.app-tabs--underline .app-tabs__item.is-active .app-tabs__count {
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
}

/* === 二级分段式 Tab === */
.app-tabs--segmented {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border-radius: var(--radius-md);
  background-color: var(--color-surface-muted);
  border: 1px solid var(--color-border-subtle);
}

.app-tabs--segmented .app-tabs__item {
  height: 30px;
  padding: 0 var(--space-3);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-aux);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}

.app-tabs--segmented .app-tabs__item:hover:not(:disabled) {
  color: var(--color-text-primary);
  background-color: rgba(255, 255, 255, 0.55);
}

.app-tabs--segmented .app-tabs__item.is-active {
  background-color: var(--color-surface);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
  box-shadow: var(--shadow-sm);
}

.app-tabs--segmented .app-tabs__item.is-active .app-tabs__count {
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
}

@media (max-width: 640px) {
  .app-tabs--underline .app-tabs__item {
    min-height: var(--touch-target-min);
    padding-inline: var(--space-3);
  }
  .app-tabs--segmented .app-tabs__item {
    min-height: 36px;
  }
}
</style>
