<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import AppIcon from '@/components/AppIcon.vue';
import StarBuddy from '@/components/StarBuddy.vue';
import ChatComposer from '@/components/ChatComposer.vue';
import ChatWelcome from '@/components/ChatWelcome.vue';
import ClearDialog from '@/components/ClearDialog.vue';
import HistoryDrawer from '@/components/HistoryDrawer.vue';
import MessageBubble from '@/components/MessageBubble.vue';
import TypingIndicator from '@/components/TypingIndicator.vue';
import { account } from '@/lib/context';
import { AGE_LABELS, productName } from '@/stores/account';
import {
  busy,
  canClear,
  chatError,
  chatTitle,
  clearSession,
  conversation,
  pendingMessage,
  progressText,
  requestComposerFocus,
  routeChanged,
  startNew,
  sending,
  serviceLabel,
  serviceStatus,
} from '@/stores/chat';
import { narrow, sidebarOpen } from '@/stores/layout';

const route = useRoute();
const router = useRouter();
const transcript = ref(null);
const openReferences = ref(null);
watch([() => conversation.value.id, sending], () => { openReferences.value = null; });
const title = ref(null);
const main = ref(null);
const historyToggle = ref(null);
const clearDialog = ref(null);

const modeLabel = computed(() => AGE_LABELS[account.value?.age_mode] || '设置模式');
// 儿童模式是白天（太阳），青少年模式是夜晚（月亮）；还没设置时用中性图标。
const modeIcon = computed(() => ({ child: 'sun', teen: 'moon-star' })[account.value?.age_mode] || 'sparkles');
const showEmpty = computed(() => !conversation.value.messages.length && !pendingMessage.value && !busy.value);

function scrollToEnd() {
  const el = transcript.value;
  if (el) el.scrollTop = conversation.value.messages.length || pendingMessage.value ? el.scrollHeight : 0;
}

function focusChat() {
  nextTick(() => {
    scrollToEnd();
    if (narrow.value) return;
    if (conversation.value.readOnly) title.value?.focus({ preventScroll: true });
    else requestComposerFocus();
  });
}

// 地址栏里的会话编号变了就加载对应会话；null 表示已经离开对话页，不能把当前会话清掉。
watch(
  () => (route.name === 'chat' ? (route.params.id ?? '') : null),
  (id) => {
    void routeChanged(id);
  },
  { immediate: true },
);

watch([() => conversation.value.messages.length, pendingMessage, busy], () => nextTick(scrollToEnd));
watch(busy, (value) => {
  if (!value) focusChat();
});
onMounted(focusChat);

/* ---------- 历史抽屉 ---------- */
const FOCUSABLE = 'button:not(:disabled), a[href], input:not(:disabled), [tabindex]:not([tabindex="-1"])';

function onKeydown(event) {
  if (!sidebarOpen.value) return;
  if (event.key === 'Escape') {
    sidebarOpen.value = false;
    return;
  }
  // 抽屉是模态的（主区域已 inert）：Tab 走到最后一个控件后绕回第一个，Shift+Tab 反之。
  if (event.key !== 'Tab') return;
  const items = [...document.querySelectorAll(`#history-panel ${FOCUSABLE}`)];
  const first = items[0];
  const last = items.at(-1);
  const current = document.activeElement;
  if (event.shiftKey && (current === first || current === document.getElementById('history-panel'))) {
    event.preventDefault();
    last?.focus();
  } else if (!event.shiftKey && current === last) {
    event.preventDefault();
    first?.focus();
  }
}

onMounted(() => document.addEventListener('keydown', onKeydown));
onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown);
  sidebarOpen.value = false;
});

// 打开时把焦点移进抽屉；关上时，如果焦点没落在主区域（比如刚点“新对话”已经进了输入框），就回到打开它的那个按钮。
watch(sidebarOpen, async (open) => {
  await nextTick();
  if (open) {
    document.getElementById('history-panel')?.focus({ preventScroll: true });
  } else if (!main.value?.contains(document.activeElement)) {
    historyToggle.value?.focus({ preventScroll: true });
  }
});

function toggleSidebar() {
  sidebarOpen.value = !sidebarOpen.value;
}

function goMode() {
  if (busy.value) return;
  void router.push('/mode');
}

function openClear() {
  if (busy.value) return;
  clearDialog.value?.open();
}
</script>

<template>
  <div class="frame">
    <div class="chat">
      <HistoryDrawer />
      <div v-if="sidebarOpen" class="scrim" @click="sidebarOpen = false" />

      <main ref="main" class="main" :inert="sidebarOpen || undefined">
        <header class="topbar">
          <button
            ref="historyToggle"
            class="icon-btn"
            type="button"
            :aria-expanded="sidebarOpen"
            aria-controls="history-panel"
            aria-label="打开对话历史"
            @click="toggleSidebar"
          >
            <AppIcon name="history" :size="22" />
          </button>
          <div class="ident">
            <StarBuddy :size="40" :mood="sending ? 'think' : 'idle'" />
            <h1 id="chat-title" ref="title" class="title" tabindex="-1">{{ chatTitle }}</h1>
          </div>
          <div class="actions">
            <router-link v-if="account?.age_mode && !busy && !conversation.readOnly" class="mode-chip practice-entry" to="/practice" aria-label="数学与英语练习">
              <AppIcon name="calculator" :size="17" />练习
            </router-link>
            <button class="mode-chip" type="button" :disabled="busy" title="查看或更改年龄模式" @click="goMode">
              <AppIcon :name="modeIcon" :size="16" />
              {{ modeLabel }}
            </button>
            <button v-if="canClear" class="icon-btn" type="button" :disabled="busy" title="清空对话" aria-label="清空对话" @click="openClear">
              <AppIcon name="trash" :size="20" />
            </button>
          </div>
        </header>

        <section ref="transcript" class="transcript" aria-labelledby="chat-title">
          <ChatWelcome v-if="showEmpty" />
          <div v-else class="message-list" role="log" aria-label="聊天消息" aria-live="polite">
            <MessageBubble
              v-for="(message, index) in conversation.messages"
              :key="message.run_id || index"
              :run-id="message.run_id"
              :feedback="message.feedback"
              :expanded="openReferences === index"
              @toggle-references="openReferences = openReferences === index ? null : index"
              :role="message.role"
              :content="message.content"
              :product-name="productName"
              :sources="message.sources"
              :details="message.details"
              :can-retry="index === conversation.messages.length - 1 && !conversation.readOnly"
            />
            <MessageBubble v-if="pendingMessage" role="user" :content="pendingMessage.content" :product-name="productName" />
            <TypingIndicator v-if="sending" :request-id="pendingMessage.requestId" :product-name="productName" />
          </div>
        </section>

        <div class="composer-wrap">
          <p v-if="conversation.readOnly" class="notice info" role="status">
            <AppIcon name="info" :size="16" />这段历史对话为只读。
            <button class="btn btn-outline sm" type="button" :disabled="busy" @click="startNew">开始新对话</button>
          </p>
          <p v-if="chatError" class="notice error" role="alert"><AppIcon name="alert" :size="16" />{{ chatError }}</p>
          <p v-else-if="progressText && !sending" class="progress" role="status">{{ progressText }}</p>
          <ChatComposer />
          <div id="composer-help" class="meta">
            <span class="hint"><AppIcon name="shield" :size="13" />请别分享姓名、学校、住址或联系方式</span>
            <span v-if="serviceLabel" class="status" :data-mode="serviceStatus" role="status">{{ serviceLabel }}</span>
          </div>
        </div>
      </main>

      <ClearDialog ref="clearDialog" @confirm="clearSession" />
    </div>
  </div>
</template>

<style scoped>
/* 对话窗口像一块悬浮在天空里的玻璃：桌面端居中并留边，手机上铺满全屏。
   留边用内边距而不是外边距——外边距会穿过 #app 向上合并，把文档撑高、让页面能滚动 */
.frame {
  height: 100dvh;
  padding: 16px;
}

.chat {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  width: min(100%, 940px);
  height: 100%;
  margin: 0 auto;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--canvas);
  box-shadow: var(--shadow-lg);
  backdrop-filter: blur(28px) saturate(1.3);
}

.scrim {
  position: absolute;
  inset: 0;
  z-index: 20;
  background: var(--scrim);
}

.main {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.topbar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 72px;
  padding: 0 14px 0 10px;
  border-bottom: 1px solid var(--border);
}

.ident {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
}

.title {
  min-width: 0;
  overflow: hidden;
  font-size: 17px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.title:focus {
  outline: none;
}

.actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.mode-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: var(--control);
  padding: 0 16px 0 12px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-2);
  color: var(--text-2);
  font-size: var(--fs-small);
  font-weight: 700;
  transition:
    box-shadow 0.15s var(--ease),
    color 0.15s var(--ease),
    opacity 0.15s var(--ease);
}

.practice-entry { background:var(--lilac-soft);color:var(--lilac-ink);text-decoration:none; }
@media (max-width:520px) {
  .actions .mode-chip { padding:0 9px; gap:3px; font-size:13px; }
  .ident > :first-child { display:none; }
}
.mode-chip:hover:not(:disabled) {
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.mode-chip:disabled {
  opacity: 0.6;
}

.transcript {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
}

.message-list {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  gap: 18px;
  min-height: 100%;
  max-width: 800px;
  margin: 0 auto;
  padding: 24px clamp(14px, 3vw, 28px) 12px;
}

.composer-wrap {
  flex: none;
  display: grid;
  gap: 8px;
  width: min(100%, 800px);
  margin: 0 auto;
  padding: 8px clamp(14px, 3vw, 28px) 14px;
}

.progress {
  padding: 4px 6px;
  font-size: var(--fs-small);
  color: var(--text-3);
}

.meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 8px 0;
  font-size: var(--fs-tiny);
  color: var(--text-3);
}

.hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.status::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.status[data-mode='mock'] {
  color: var(--accent-soft-ink);
}

.status[data-mode='offline'],
.status[data-mode='cloud-unconfigured'] {
  color: var(--danger-ink);
}

@media (max-width: 720px) {
  .frame {
    padding: 0;
  }

  .chat {
    width: 100%;
    border: 0;
    border-radius: 0;
  }

  .topbar {
    height: 64px;
    padding-right: 6px;
  }

  .meta {
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
  }
}
</style>
