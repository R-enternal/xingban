<script setup>
import { onMounted, ref } from 'vue';
import AppIcon from '@/components/AppIcon.vue';
import StarBuddy from '@/components/StarBuddy.vue';
import { productName } from '@/stores/account';
import { bootstrap, navigate } from '@/stores/chat';
import { account } from '@/lib/context';

const failed = ref(false);
const message = ref('');

// 打开页面时先确认本机账户，有年龄模式的老用户直接进对话，新用户进首页。
async function enter() {
  failed.value = false;
  try {
    await bootstrap();
  } catch (error) {
    failed.value = true;
    message.value = error.message;
    return;
  }
  await navigate(account.value?.age_mode ? '/chat' : '/home', true);
}

onMounted(enter);
</script>

<template>
  <main class="entry">
    <div class="box">
      <StarBuddy :size="148" mood="happy" float />
      <p class="name">{{ productName }}</p>
      <template v-if="failed">
        <p class="notice error" role="alert"><AppIcon name="alert" :size="16" />{{ message }}</p>
        <button class="btn btn-outline" type="button" @click="enter"><AppIcon name="refresh" :size="16" />重试</button>
      </template>
      <p v-else class="loading" role="status" aria-label="正在打开">
        <span class="dot" /><span class="dot" /><span class="dot" />
      </p>
    </div>
  </main>
</template>

<style scoped>
.entry {
  display: grid;
  place-items: center;
  min-height: 100dvh;
  padding: 24px;
}

.box {
  display: grid;
  justify-items: center;
  gap: 14px;
  text-align: center;
}

.name {
  font-size: 28px;
  font-weight: 800;
  letter-spacing: 0.06em;
}

.loading {
  display: inline-flex;
  gap: 6px;
  margin-top: 2px;
}

.dot {
  width: 9px;
  height: 9px;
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
</style>
