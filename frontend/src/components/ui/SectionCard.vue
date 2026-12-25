<script setup lang="ts">
withDefaults(
  defineProps<{
    title?: string
    description?: string
    compact?: boolean
    flush?: boolean
  }>(),
  {
    title: undefined,
    description: undefined,
    compact: false,
    flush: false,
  },
)
</script>

<template>
  <section
    class="section-card"
    :class="{ 'section-card--compact': compact, 'section-card--flush': flush }"
  >
    <header v-if="title || $slots.title || $slots.actions" class="section-card__head">
      <div class="section-card__heading">
        <slot name="title">
          <h2 class="section-title">{{ title }}</h2>
        </slot>
        <p v-if="description || $slots.description" class="section-card__desc">
          <slot name="description">{{ description }}</slot>
        </p>
      </div>
      <div v-if="$slots.actions" class="section-card__actions">
        <slot name="actions" />
      </div>
    </header>

    <slot />

    <footer v-if="$slots.footer" class="section-card__footer">
      <slot name="footer" />
    </footer>
  </section>
</template>

<style scoped>
.section-card {
  background-color: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  min-width: 0;
}

.section-card--compact {
  padding: var(--space-4);
  gap: var(--space-3);
}

.section-card--flush {
  padding: 0;
  gap: 0;
  overflow: hidden;
}

.section-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.section-card__heading {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.section-card__desc {
  margin: 0;
  font-size: var(--font-size-caption);
  color: var(--color-text-muted);
}

.section-card__actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  flex-shrink: 0;
}

.section-card__footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
  padding-top: var(--space-1);
}

@media (max-width: 640px) {
  .section-card:not(.section-card--flush) {
    padding: var(--space-4);
  }
}
</style>
