<script setup lang="ts">
withDefaults(defineProps<{ title: string; confirmText?: string; danger?: boolean; wide?: boolean }>(), {
  confirmText: '确认',
  danger: false,
  wide: false,
})
const emit = defineEmits<{ (e: 'cancel'): void; (e: 'confirm'): void }>()
</script>

<template>
  <div class="mask" @click.self="emit('cancel')">
    <div class="modal card" :class="{ wide }" role="dialog" aria-modal="true">
      <h3>{{ title }}</h3>
      <div class="body"><slot /></div>
      <div class="foot">
        <button class="btn ghost" @click="emit('cancel')">取消</button>
        <button class="btn" :class="danger ? 'danger' : 'primary'" @click="emit('confirm')">
          {{ confirmText }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: grid;
  place-items: center;
  z-index: 50;
}
.modal {
  width: 460px;
  max-width: calc(100vw - 48px);
  padding: 22px 24px 18px;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.45);
}
.modal.wide {
  width: 820px;
}
h3 {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
}
.body {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.7;
  max-height: 320px;
  overflow-y: auto;
}
.body :deep(ul) {
  margin: 8px 0;
  padding-left: 18px;
}
.foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 18px;
}
.btn.danger {
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  color: var(--fail);
}
</style>