<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    side?: 'left' | 'right'
    width?: string
  }>(),
  {
    side: 'right',
    width: '520px',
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
    <div
      v-if="open"
      class="drawer-backdrop"
      :class="`drawer-backdrop--${side}`"
      role="presentation"
      @click.self="emit('close')"
    >
      <aside
        class="drawer-panel"
        :style="{ maxWidth: width }"
        role="dialog"
        aria-modal="true"
        :aria-label="title"
      >
        <div class="drawer-header">
          <div class="drawer-title-wrap">
            <h2 class="section-title">{{ title }}</h2>
            <slot name="header-extra" />
          </div>
          <button ref="closeBtnRef" type="button" class="drawer-close" aria-label="关闭抽屉" @click="emit('close')">
            <X :size="18" aria-hidden="true" />
          </button>
        </div>
        <div class="drawer-body">
          <slot />
        </div>
        <div v-if="$slots.footer" class="drawer-footer">
          <slot name="footer" />
        </div>
      </aside>
    </div>
  </Teleport>
</template>

<style scoped>
.drawer-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--z-drawer);
  display: flex;
  background-color: var(--color-surface-overlay);
}

.drawer-backdrop--right {
  justify-content: flex-end;
}

.drawer-backdrop--left {
  justify-content: flex-start;
}

.drawer-panel {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  background-color: var(--color-surface);
  box-shadow: var(--shadow-lg);
}

.drawer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  min-height: var(--topbar-height);
  padding: var(--space-3) var(--space-5);
  border-bottom: 1px solid var(--color-border-subtle);
}

.drawer-title-wrap {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.drawer-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--control-height-sm);
  height: var(--control-height-sm);
  border: none;
  border-radius: var(--radius-md);
  background-color: transparent;
  color: var(--color-text-muted);
  flex-shrink: 0;
}

.drawer-close:hover {
  background-color: var(--color-surface-muted);
  color: var(--color-text-primary);
}

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-5);
}

.drawer-footer {
  padding: var(--space-3) var(--space-5);
  border-top: 1px solid var(--color-border-subtle);
  background-color: var(--color-surface-subtle);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
}

@media (max-width: 1023px) {
  .drawer-close {
    width: var(--touch-target-min);
    height: var(--touch-target-min);
  }
}

@media (max-width: 639px) {
  .drawer-panel {
    max-width: 100% !important;
  }
}

@media print {
  .drawer-backdrop {
    display: none !important;
  }
}
</style>
