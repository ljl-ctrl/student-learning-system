<template>
  <div class="page-shell">
    <slot />
  </div>
</template>

<style scoped>
.page-shell {
  width: 100%;
  max-width: calc(var(--page-max-width) + var(--page-gutter-wide) * 2);
  margin-inline: auto;
  padding: var(--space-5) var(--page-gutter-wide) var(--space-8);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  min-width: 0;
}

@media (max-width: 1023px) {
  .page-shell {
    padding: var(--space-3) var(--page-gutter-mobile) var(--space-8);
    gap: var(--space-3);
  }
}

@media print {
  .page-shell {
    max-width: none;
    padding: 0;
  }
}
</style>
