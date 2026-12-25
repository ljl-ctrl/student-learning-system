<script setup lang="ts">
import { computed } from 'vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

const props = defineProps<{ content: string }>()

const renderedHtml = computed(() => {
  const raw = String(props.content || '')
  const html = marked.parse(raw, { async: false, breaks: true, gfm: true }) as string
  return DOMPurify.sanitize(html)
})
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -->
  <div class="coach-md" v-html="renderedHtml" />
</template>

<style scoped>
.coach-md {
  font-size: var(--font-size-body);
  line-height: var(--line-height-relaxed);
  color: var(--color-text-primary);
  overflow-wrap: anywhere;
}

.coach-md :deep(h1),
.coach-md :deep(h2),
.coach-md :deep(h3) {
  font-size: 15px;
  font-weight: var(--font-weight-semibold);
  margin: 12px 0 6px;
  color: var(--color-text-primary);
}

.coach-md :deep(h1:first-child),
.coach-md :deep(h2:first-child),
.coach-md :deep(h3:first-child),
.coach-md :deep(p:first-child) {
  margin-top: 0;
}

.coach-md :deep(p) {
  margin: 0 0 8px;
}

.coach-md :deep(p:last-child) {
  margin-bottom: 0;
}

.coach-md :deep(ul),
.coach-md :deep(ol) {
  margin: 6px 0 10px;
  padding-left: 20px;
}

.coach-md :deep(li) {
  margin-bottom: 4px;
}

.coach-md :deep(strong) {
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.coach-md :deep(blockquote) {
  margin: 8px 0;
  padding: 6px 12px;
  border-left: 3px solid var(--color-primary-border);
  background: var(--color-primary-soft);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  color: var(--color-text-secondary);
}

.coach-md :deep(code) {
  font-family: var(--font-family-mono);
  font-size: 12.5px;
  padding: 1px 5px;
  border-radius: var(--radius-xs);
  background: var(--color-surface-muted);
}
</style>
