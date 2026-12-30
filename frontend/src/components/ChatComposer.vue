<script setup>
import LocalVoice from './LocalVoice.vue';
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import AppIcon from './AppIcon.vue';
import PhotoQuestion from './PhotoQuestion.vue';
import { account } from '@/lib/context';
import { draftText } from '@/lib/drafts';
import { productName } from '@/stores/account';
import { busy, conversation, focusRequest, sendMessage, allowSearch } from '@/stores/chat';
import { onUnmounted } from 'vue';
watch(()=>conversation.value.id,()=>{allowSearch.value=false;});
onUnmounted(()=>{allowSearch.value=false;});

const input = ref(null);

// 占位文字给一个具体例子，而不是“随便问点什么”——第一次来的人往往不知道能问什么。
const placeholder = computed(() => {
  if (window.matchMedia('(max-width: 560px)').matches) return '输入你的问题';
  const name = productName.value;
  return account.value?.age_mode === 'child'
    ? `${name ? `打字告诉${name}` : '打个招呼'}，比如：恐龙为什么灭绝？`
    : `${name ? `问${name}` : '提问'}，比如：函数是什么？`;
});

function resize() {
  const el = input.value;
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  // 自动长高期间不显示滚动条，长到上限后才允许滚动。
  el.style.overflowY = el.scrollHeight > 180 ? 'auto' : 'hidden';
}

watch(draftText, () => nextTick(resize));
onMounted(resize);

// 输入法正在组词时按回车只是选字，不能当作发送。
function onKeydown(event) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    sendMessage();
  }
}

watch(focusRequest, () => input.value?.focus({ preventScroll: true }));
</script>

<template>
  <label v-if="account?.search_opt_in && !conversation.readOnly" class="search-choice">
    <input v-model="allowSearch" :disabled="busy" type="checkbox"> 本次允许联网
    <span>{{allowSearch?'按需向 Bing 发送关键词并访问来源网页':'仅这条消息生效'}}</span>
  </label>
  <form class="composer" :class="{ locked: conversation.readOnly }" @submit.prevent="sendMessage">
    <PhotoQuestion />
    <LocalVoice />
    <label class="sr-only" for="message">你的消息</label>
    <textarea
      id="message"
      ref="input"
      v-model="draftText"
      rows="1"
      maxlength="2000"
      :placeholder="placeholder"
      aria-describedby="composer-help"
      :readonly="busy || conversation.readOnly"
      @keydown="onKeydown"
    />
    <button class="send" type="submit" :disabled="busy || conversation.readOnly" aria-label="发送">
      <AppIcon name="send" :size="20" />
    </button>
  </form>
</template>

<style scoped>
.search-choice{display:flex;gap:6px;align-items:center;font-size:13px;margin:0 8px 6px;flex-wrap:wrap}
.search-choice span{font-size:12px;opacity:.85}
.composer {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 9px;
  border: 1.5px solid var(--border-strong);
  border-radius: 28px;
  background: var(--surface);
  box-shadow: var(--shadow-md);
  transition:
    border-color 0.15s var(--ease),
    box-shadow 0.15s var(--ease),
    opacity 0.15s var(--ease);
}

.composer:focus-within {
  border-color: var(--accent);
  box-shadow:
    0 0 0 4px var(--accent-soft),
    var(--shadow-md);
}

.composer.locked {
  opacity: 0.72;
}

textarea {
  flex: 1;
  min-width: 0;
  min-height: var(--control);
  max-height: 180px;
  padding: 10px 0;
  border: 0;
  outline: 0;
  resize: none;
  background: transparent;
  font-size: var(--fs-body);
  line-height: 1.55;
}

textarea::placeholder {
  color: var(--text-3);
}

.send {
  display: grid;
  place-items: center;
  flex: none;
  width: var(--control);
  height: var(--control);
  border: 0;
  border-radius: 50%;
  background: linear-gradient(180deg, var(--accent), var(--accent-2));
  color: var(--accent-ink);
  box-shadow: var(--btn-shadow);
  transition:
    transform 0.12s var(--ease),
    box-shadow 0.15s var(--ease),
    opacity 0.15s var(--ease);
}

.send:hover:not(:disabled) {
  box-shadow: var(--btn-shadow-hover);
}

.send:active:not(:disabled) {
  transform: translateY(var(--btn-press));
  box-shadow: var(--btn-shadow-active);
}

.send:disabled {
  opacity: 0.45;
}
</style>
