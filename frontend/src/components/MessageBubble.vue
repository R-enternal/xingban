<script setup>
import LocalVoice from './LocalVoice.vue';
import { computed } from 'vue';
import MemoryPanel from './MemoryPanel.vue';
import MathText from './MathText.vue';
import { courses } from '@/lib/courses';
import ReplyActions from './ReplyActions.vue';
import { busy, sendMessage } from '@/stores/chat';
import StarBuddy from './StarBuddy.vue';

defineEmits(['toggle-references']);

const props = defineProps({
  role: { type: String, required: true },
  content: { type: String, required: true },
  productName: { type: String, default: '' },
  sources: { type: Array, default: () => [] },
  details: { type: Object, default: null },
  canRetry: { type: Boolean, default: false },
  expanded: { type: Boolean, default: false },
  runId: String,
  feedback: String,
});

// The service lists only pages a search returned; anything that is not a web address is dropped here once more.
const links = computed(() =>
  (props.sources || []).filter((source) => typeof source?.url === 'string' && /^https?:\/\//i.test(source.url)).slice(0, 5),
);
</script>

<template>
  <div class="message" :class="role" :data-role="role">
    <div v-if="role === 'assistant'" class="avatar"><StarBuddy :size="44" /></div>
    <div class="stack">
      <p class="author">{{ role === 'user' ? '你' : productName }}</p>
      <p v-if="details?.search_notice" class="verification" role="note">{{ details.search_notice }}</p>
      <div class="bubble"><MathText v-if="role === 'assistant'" :text="content"/><template v-else>{{ content }}</template></div>
      <p v-if="details?.without_memory" class="memory-note">这次回答已跳过学习记忆</p>
      <LocalVoice v-if="role==='assistant' && canRetry" :text="content" />
      <ul v-if="links.length" class="sources" aria-label="参考来源">
        <li v-for="(source, index) in links" :key="source.url">
          <span class="label">来源 {{ index + 1 }}</span>
          <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title || source.url }}</a>
        </li>
      </ul>
      <div v-if="details?.memory_ids?.length" class="references">
        <button class="btn btn-ghost sm" type="button" :aria-expanded="expanded" @click="$emit('toggle-references')">
          {{ expanded ? '收起记忆' : '本次参考的记忆 · ' + details.memory_ids.length }}
        </button>
        <button v-if="canRetry" class="btn btn-outline sm" type="button" :disabled="busy"
                @click="sendMessage({ withoutMemory: true })">这次不用记忆，重新回答</button>
        <MemoryPanel v-if="expanded" :reference-ids="details.memory_ids" />
      </div>
      <router-link v-if="canRetry && !busy && details?.course && courses[details.course]" class="btn btn-outline sm"
        :to="{path:'/practice',query:{course:details.course,source:runId}}">自己试一道 · {{ courses[details.course].name }} →</router-link>
      <ReplyActions v-if="role === 'assistant'" :run-id="runId" :feedback="feedback" :last="canRetry"/>
    </div>
  </div>
</template>

<style scoped>
.verification, .memory-note {
  margin: 6px 4px;
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-2);
}
.verification {
  padding: 6px 10px;
  border-left: 3px solid var(--accent);
  background: var(--surface);
}
.references {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.references > section { width: 100%; min-width: 0; }
.references > button { white-space: normal; }

.message {
  display: flex;
  gap: 12px;
  animation: rise 0.32s var(--ease) both;
}

.message.user {
  flex-direction: row-reverse;
}

.avatar {
  padding-top: 22px;
}

.stack {
  min-width: 0;
  max-width: min(84%, 600px);
}

.author {
  margin: 0 8px 4px;
  font-size: var(--fs-tiny);
  font-weight: 600;
  color: var(--text-3);
}

.message.user .author {
  text-align: right;
}

.bubble {
  padding: 14px 20px;
  border-radius: 22px;
  font-size: var(--fs-bubble);
  line-height: 1.75;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.assistant .bubble {
  border: 1px solid var(--border);
  border-top-left-radius: 8px;
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.user .bubble {
  border-top-right-radius: 8px;
  background: var(--user-bubble);
  color: var(--user-ink);
}

.sources {
  display: grid;
  gap: 4px;
  margin: 8px 4px 0;
  padding: 0;
  list-style: none;
  font-size: var(--fs-tiny);
  line-height: 1.5;
}

.sources li {
  display: flex;
  gap: 8px;
  min-width: 0;
}

.sources .label {
  flex: none;
  font-weight: 700;
  color: var(--text-3);
}

.sources a {
  min-width: 0;
  color: var(--text);
  text-decoration: underline;
  overflow-wrap: anywhere;
}

.sources a:hover,
.sources a:focus-visible {
  text-decoration: underline;
}

@media (max-width: 600px) {
  .message {
    gap: 8px;
  }

  .stack {
    max-width: 88%;
  }

  .bubble {
    padding: 12px 16px;
  }
}
</style>
