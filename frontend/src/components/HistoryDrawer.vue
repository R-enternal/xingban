<script setup>
import { computed, nextTick } from 'vue';
import { useRouter } from 'vue-router';
import AppIcon from './AppIcon.vue';
import StarBuddy from './StarBuddy.vue';
import { account } from '@/lib/context';
import { relativeTime } from '@/lib/time';
import { busy, conversation, historyError, historyItems, requestComposerFocus, startNew } from '@/stores/chat';
import { sidebarOpen } from '@/stores/layout';

const router = useRouter();
const productName = computed(() => account.value?.product_name || document.title);

function close() {
  sidebarOpen.value = false;
}

function select(id) {
  if (busy.value) return;
  close();
  if (id === conversation.value.id) {
    requestComposerFocus();
    return;
  }
  void router.push(`/chat/${id}`);
}

function goHome() {
  if (busy.value) return;
  void router.push('/home');
}

async function newChat() {
  if (busy.value) return;
  startNew();
  close();
  // 抽屉开着时主区域是 inert 的，输入框此刻拿不到焦点；等收起之后再请求一次。
  await nextTick();
  requestComposerFocus();
}
</script>

<template>
  <aside
    id="history-panel"
    class="drawer"
    :class="{ open: sidebarOpen }"
    :inert="!sidebarOpen || undefined"
    role="dialog"
    aria-modal="true"
    aria-label="对话历史"
    tabindex="-1"
  >
    <div class="head">
      <button class="brand" type="button" :disabled="busy" @click="goHome">
        <StarBuddy :size="36" />
        <span>{{ productName }}</span>
      </button>
      <button class="icon-btn" type="button" aria-label="收起对话历史" @click="close">
        <AppIcon name="x" :size="20" />
      </button>
    </div>

    <button class="btn btn-primary new-chat" type="button" :disabled="busy" @click="newChat">
      <AppIcon name="plus" :size="18" />新对话
    </button>

    <p class="section-title">对话历史</p>
    <p v-if="historyError" class="note error" role="alert">{{ historyError }}</p>
    <div v-else-if="!historyItems.length" class="note empty">
      <StarBuddy :size="64" mood="happy" />
      <p>这里还空着。<br />发一条消息，对话就会出现在这里。</p>
    </div>
    <ul v-else class="list">
      <li v-for="item in historyItems" :key="item.session_id">
        <button
          type="button"
          class="item"
          :class="{ active: item.session_id === conversation.id }"
          :aria-current="item.session_id === conversation.id ? 'true' : undefined"
          :disabled="busy"
          @click="select(item.session_id)"
        >
          <span class="title">{{ item.title }}</span>
          <span class="meta">
            <span v-if="item.read_only" class="tag">只读</span>
            <time>{{ relativeTime(item.updated_at) }}</time>
          </span>
        </button>
      </li>
    </ul>

    <p class="foot"><AppIcon name="lock" :size="14" />生日和记录保存在本机。云端模式会向模型服务发送对话和相关学习记忆，联网搜索会向搜索服务发送关键词。</p>
  </aside>
</template>

<style scoped>
/* 收起时整块向左移出窗口并被裁掉；可访问性和焦点顺序交给 inert 属性管理（见模板），
   不用 visibility：它的过渡会让“打开后立刻把焦点移进来”落空 */
.drawer {
  position: absolute;
  inset: 0 auto 0 0;
  z-index: 30;
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: min(82%, 320px);
  padding: 16px 14px 14px;
  background: var(--drawer-bg);
  backdrop-filter: blur(24px);
  box-shadow: var(--shadow-lg);
  outline: none;
  transform: translateX(-104%);
  transition: transform 0.28s var(--ease);
}

.drawer.open {
  transform: none;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 0 2px 2px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  min-height: var(--control);
  padding: 4px;
  border: 0;
  border-radius: 14px;
  background: none;
  font-size: 18px;
  font-weight: 800;
  letter-spacing: 0.02em;
}

.brand:disabled {
  opacity: 1;
}

.brand span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.new-chat {
  width: 100%;
}

.section-title {
  padding: 8px 10px 0;
  font-size: var(--fs-tiny);
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--text-3);
}

.note {
  padding: 6px 10px;
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-3);
}

.note.error {
  color: var(--danger-ink);
}

.note.empty {
  display: grid;
  justify-items: start;
  gap: 8px;
  padding: 14px 10px;
  border-radius: var(--radius-md);
  background: var(--surface-2);
}

.list {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  overflow-y: auto;
}

.item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  min-height: var(--control);
  padding: 9px 14px;
  border: 1.5px solid transparent;
  border-radius: 14px;
  background: transparent;
  text-align: left;
  transition:
    background-color 0.15s var(--ease),
    border-color 0.15s var(--ease);
}

.item:hover:not(:disabled) {
  background: var(--surface-2);
}

.item.active {
  border-color: var(--accent-border);
  background: var(--accent-soft);
}

.item.active .title {
  color: var(--accent-soft-ink);
}

.title {
  overflow: hidden;
  font-size: var(--fs-small);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--fs-tiny);
  color: var(--text-3);
}

.tag {
  padding: 0 7px;
  border-radius: 7px;
  background: var(--surface-3);
  color: var(--text-2);
  font-weight: 600;
}

.foot {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 12px 10px 2px;
  border-top: 1px solid var(--border);
  font-size: var(--fs-tiny);
  color: var(--text-3);
}
</style>
