<script setup>
import { ref } from 'vue';
import StarBuddy from './StarBuddy.vue';

const emit = defineEmits(['confirm']);
const dialog = ref(null);

function open() {
  dialog.value.returnValue = '';
  dialog.value.showModal();
}

function onClose() {
  if (dialog.value.returnValue === 'clear') emit('confirm');
}

defineExpose({ open });
</script>

<template>
  <dialog ref="dialog" class="dialog" aria-labelledby="clear-title" aria-describedby="clear-description" @close="onClose">
    <form method="dialog" class="card">
      <StarBuddy :size="84" mood="think" class="buddy" />
      <h2 id="clear-title">清空这段对话？</h2>
      <p id="clear-description">这段对话的消息会被删除，之后无法恢复。</p>
      <div class="actions">
        <button class="btn btn-outline" value="cancel" autofocus>取消</button>
        <button class="btn btn-danger" value="clear">确认清空</button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
.dialog {
  width: min(92vw, 420px);
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--surface);
  color: var(--text);
  box-shadow: var(--shadow-lg);
}

.dialog::backdrop {
  background: var(--scrim);
  backdrop-filter: blur(4px);
}

.card {
  display: grid;
  justify-items: center;
  gap: 8px;
  padding: 28px 26px 24px;
  text-align: center;
}

.buddy {
  margin-bottom: 6px;
}

h2 {
  font-size: 22px;
  font-weight: 800;
  line-height: 1.3;
}

p {
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-2);
}

.actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  width: 100%;
  margin-top: 16px;
}

.actions .btn {
  width: 100%;
}
</style>
