<script setup>
import { onMounted, onUnmounted, ref } from 'vue';
import { request } from '@/lib/api';
import StarBuddy from './StarBuddy.vue';

const props = defineProps({
  requestId: { type: String, required: true },
  productName: { type: String, default: '' },
});

const phases = {
  searching: '正在联网查资料…',
  reading: '已找到资料，正在整理回答…',
  unverified: '暂时没查到可靠来源，正在整理回答…',
};
const label = ref('正在想怎么回答…');
let timer;
let stopped = false;
const started = Date.now();

async function updateProgress() {
  const elapsed = Date.now() - started;
  try {
    const { phase } = await request(`/api/local/chat/${props.requestId}/progress`);
    if (phase === 'offline') {
      if (!stopped) timer = setTimeout(() => { label.value = '还在准备回答，稍等一下…'; }, Math.max(0, 8000 - elapsed));
      return;
    }
    label.value = phases[phase] || (elapsed > 8000 ? '还在准备回答，稍等一下…' : '正在想怎么回答…');
  } catch {
    // Progress is optional. The pending chat request reports its own errors.
    return;
  }
  if (!stopped) timer = setTimeout(updateProgress, 1000);
}

onMounted(() => { timer = setTimeout(updateProgress, 650); });
onUnmounted(() => {
  stopped = true;
  clearTimeout(timer);
});
</script>

<template>
  <div class="typing" data-role="assistant">
    <div class="avatar"><StarBuddy :size="44" mood="think" /></div>
    <div class="stack">
      <p class="author">{{ productName }}</p>
      <div class="bubble" role="status">
        <span class="dot" />
        <span class="dot" />
        <span class="dot" />
        <span class="label">{{ label }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.typing {
  display: flex;
  gap: 12px;
  animation: rise 0.32s var(--ease) both;
}

.avatar {
  padding-top: 22px;
}

.author {
  margin: 0 8px 4px;
  font-size: var(--fs-tiny);
  font-weight: 600;
  color: var(--text-3);
}

.bubble {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 15px 20px;
  border: 1px solid var(--border);
  border-radius: 22px;
  border-top-left-radius: 8px;
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  animation: bounce 1.2s ease-in-out infinite;
}

.dot:nth-child(2) {
  animation-delay: 0.15s;
}

.dot:nth-child(3) {
  animation-delay: 0.3s;
}

.label {
  margin-left: 8px;
  font-size: var(--fs-small);
  color: var(--text-2);
}
</style>
