<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    width?: string
  }>(),
  {
    width: '480px',
  },
)

const emit = defineEmits<{
  close: []
}>()

const closeBtnRef = ref<HTMLButtonElement | null>(null)
let prevFocused: HTMLElement | null = null
let lockHeld = false

function lockBody() {
  if (lockHeld) return
  const count = Number(document.body.dataset.scrollLocks || '0') + 1
  document.body.dataset.scrollLocks = String(count)
  document.body.style.overflow = 'hidden'
  lockHeld = true
}

function unlockBody() {
  if (!lockHeld) return
  const count = Math.max(0, Number(document.body.dataset.scrollLocks || '1') - 1)
  document.body.dataset.scrollLocks = String(count)
  if (count === 0) document.body.style.overflow = ''
  lockHeld = false
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) {
    emit('close')
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      prevFocused = document.activeElement as HTMLElement | null
      document.addEventListener('keydown', onKeydown)
      lockBody()
      await nextTick()
      closeBtnRef.value?.focus()
    } else {
      document.removeEventListener('keydown', onKeydown)
      unlockBody()
      prevFocused?.focus?.()
      prevFocused = null
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  unlockBody()
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="modal-backdrop" role="presentation" @click.self="emit('close')">
      <div
        class="modal-panel"
        :style="{ maxWidth: width }"
        role="dialog"
        aria-modal="true"
        :aria-label="title"
      >
        <div class="modal-header">
          <h2 class="section-title">{{ title }}</h2>
          <button ref="closeBtnRef" type="button" class="modal-close" aria-label="关闭弹窗" @click="emit('close')">
            <X :size="18" aria-hidden="true" />
          </button>
        </div>
        <div class="modal-body">
          <slot />
        </div>
        <div v-if="$slots.footer" class="modal-footer">
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-4);
  background-color: var(--color-surface-overlay);
}

.modal-panel {
  width: 100%;
  max-height: calc(100vh - 32px);
  display: flex;
  flex-direction: column;
  background-color: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-lg);
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--color-border-subtle);
}

.modal-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--control-height-sm);
  height: var(--control-height-sm);
  border: none;
  border-radius: var(--radius-md);
  background-color: transparent;
  color: var(--color-text-muted);
}

.modal-close:hover {
  background-color: var(--color-surface-muted);
  color: var(--color-text-primary);
}

.modal-body {
  padding: var(--space-5);
  overflow-y: auto;
  color: var(--color-text-secondary);
  line-height: var(--line-height-relaxed);
}

.modal-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  border-top: 1px solid var(--color-border-subtle);
  background-color: var(--color-surface-subtle);
  border-radius: 0 0 var(--radius-xl) var(--radius-xl);
}

@media (max-width: 1023px) {
  .modal-close {
    width: var(--touch-target-min);
    height: var(--touch-target-min);
  }
}

@media print {
  .modal-backdrop {
    display: none !important;
  }
}
</style>
