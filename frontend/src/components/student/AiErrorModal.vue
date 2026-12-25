<script setup lang="ts">
import AppModal from '@/components/ui/AppModal.vue'
import AppButton from '@/components/ui/AppButton.vue'

defineProps<{ failure: { message: string; retry: () => unknown } | null }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <AppModal :open="!!failure" title="AI 调用失败" @close="emit('close')">
    <p role="alert">{{ failure?.message }}</p>
    <template #footer>
      <AppButton variant="secondary" @click="emit('close')">关闭</AppButton>
      <AppButton variant="primary" @click="failure?.retry(); emit('close')">重试</AppButton>
    </template>
  </AppModal>
</template>
