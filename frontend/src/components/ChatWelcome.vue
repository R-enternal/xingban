<script setup>
import { computed, ref, watch } from 'vue';
import { request } from '@/lib/api';
import AppIcon from './AppIcon.vue';
import StarBuddy from './StarBuddy.vue';
import { account } from '@/lib/context';
import { draftText } from '@/lib/drafts';
import { SAMPLES, STARTERS } from '@/lib/starters';
import { productName } from '@/stores/account';
import { busy, conversation, sendMessage } from '@/stores/chat';

const child = computed(() => account.value?.age_mode === 'child');
const groups = computed(() => (child.value ? STARTERS.child : STARTERS.teen));
const sample = computed(() => (child.value ? SAMPLES.child : SAMPLES.teen));
import { useRoute } from 'vue-router';
const route=useRoute();
const selected = ref(route.query.topic==='mood'?2:0);
const lesson = ref(null);
const activity = ref({});
import { courses, courseLink } from '@/lib/courses';
watch([() => account.value?.age_mode, () => account.value?.draft_scope], async ([mode], _, onCleanup) => {
  activity.value = {};
  lesson.value = null;
  if (!mode) return;
  let active = true;
  onCleanup(() => {active = false;});
  try {
    const data = await request('/api/local/practice/overview');
    if (active) {
      activity.value=data.courses;
      lesson.value=data.courses.fractions;
    }
  } catch {
    // Chat must remain available even when the optional practice panel cannot load.
  }
}, { immediate:true });
const lessonLabel = computed(() => {
  const p = lesson.value;
  if (!p) return '分数加法练习室';
  if (p.due) return '今天复习 · 分数加法';
  return p.task.done ? '分数加法 · 再练一道' : '继续上次的分数练习';
});
const active = computed(() => groups.value[selected.value] ?? groups.value[0]);
watch(groups, () => {
  selected.value = route.query.topic==='mood'?2:0;
});

const greeting = computed(() => {
  const hour = new Date().getHours();
  const part = hour < 6 ? '夜深了' : hour < 12 ? '早上好' : hour < 18 ? '下午好' : '晚上好';
  return `${part}！我是${productName.value}。`;
});

// 第二句话说明“星伴怎么工作”；还没设置出生日期时，改成提醒先去设置。
const promise = computed(() => {
  if (!account.value?.age_mode) return '先告诉我你的出生日期，我才能按你的年龄来陪你聊。';
  return child.value
    ? '遇到不会的题，我会陪你一步一步想，帮你弄懂答案是怎么来的。'
    : '遇到不会的题，我会陪你理解思路，需要时给出答案，和你一起想清楚。';
});

function pick(text) {
  if (busy.value || conversation.value.readOnly) return;
  draftText.value = text;
  sendMessage();
}

// 分类一排是 tablist：按左右方向键在分类之间移动（键盘约定），回车或点击选中。
function onKeydown(event) {
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
  event.preventDefault();
  const step = event.key === 'ArrowRight' ? 1 : -1;
  selected.value = (selected.value + step + groups.value.length) % groups.value.length;
  const tabs = event.currentTarget.children;
  tabs[selected.value]?.focus();
}

// 示例对话在欢迎区最底下，展开后把它滚进可视范围，免得被输入框挡住。
function reveal(event) {
  if (!event.target.open) return;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  event.target.scrollIntoView({ block: 'nearest', behavior: reduce ? 'auto' : 'smooth' });
}
</script>

<template>
  <div class="welcome">
    <div class="hello">
      <StarBuddy :size="136" mood="happy" float class="hello-buddy" />
      <div class="bubble">
        <p class="hello-title">{{ greeting }}</p>
        <p class="hello-text">{{ promise }}</p>
      </div>
    </div>

    <div class="starters">
      <router-link v-if="account?.age_mode" class="lesson" to="/practice">
        <span class="mark" aria-hidden="true"><i/><i/></span>
        <span><strong>{{ lessonLabel }}</strong><small v-if="lesson">独立做对 {{lesson.independent}} 道 · 错题 {{lesson.mistakes.length}} 道</small><small v-else>看图通分，自己试一道 · 可接着上次练</small></span>
        <AppIcon name="arrow-right" :size="20" />
      </router-link>
      <nav v-if="account?.age_mode" class="course-strip" aria-label="更多练习">
        <router-link v-for="id in ['equations','grammar','words']" :key="id" :to="courseLink(id)">
          <strong>{{courses[id].name}}</strong>
          <small>{{ activity[id]?.due ? '今天复习' : activity[id] ? '独立做对 '+activity[id].independent+' 道' : '开始练习 ↗' }}</small>
        </router-link>
      </nav>
      <div class="tabs" role="tablist" aria-label="从这里开始" @keydown="onKeydown">
        <button
          v-for="(group, index) in groups"
          :id="`starter-tab-${group.key}`"
          :key="group.key"
          class="tab"
          :class="[group.tone, { active: index === selected }]"
          type="button"
          role="tab"
          :aria-selected="index === selected"
          :tabindex="index === selected ? 0 : -1"
          aria-controls="starter-prompts"
          :disabled="busy"
          @click="selected = index"
        >
          <span class="tab-icon"><AppIcon :name="group.icon" :size="22" /></span>
          <span class="tab-text">{{ group.title }}</span>
        </button>
      </div>

      <Transition name="swap" mode="out-in">
        <div
          :key="active.key"
          id="starter-prompts"
          class="prompts"
          role="tabpanel"
          :aria-labelledby="`starter-tab-${active.key}`"
        >
          <p class="caption">{{ active.hint }}</p>
          <button
            v-for="text in active.prompts"
            :key="text"
            class="prompt"
            :class="active.tone"
            type="button"
            :disabled="busy"
            @click="pick(text)"
          >
            <span>{{ text }}</span>
            <AppIcon name="send" :size="18" />
          </button>
        </div>
      </Transition>
    </div>

    <details class="example" @toggle="reveal">
      <summary><AppIcon name="lightbulb" :size="18" />看看{{ productName }}会怎么回答</summary>
      <div class="talk">
        <p class="say user"><span class="who">你</span>{{ sample.question }}</p>
        <p class="say buddy"><StarBuddy :size="34" /><span>{{ sample.answer }}</span></p>
      </div>
    </details>
  </div>
</template>

<style scoped>
.course-strip {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;}
.course-strip a {padding:12px;border:1px solid var(--border);background:var(--surface);border-radius:16px;font-size:var(--fs-small);box-shadow:var(--shadow-sm);}
.course-strip a:hover {border-color:var(--lilac);}
.course-strip small {display:block;color:var(--text-2);font-size:var(--fs-tiny);}
@media(max-width:500px){.course-strip a{padding:8px 4px;text-align:center;font-size:13px;}}
.lesson {
  display:flex; align-items:center; gap:16px; padding:15px 20px;
  background:linear-gradient(115deg,var(--lilac-soft),var(--surface) 75%);
  border:1px solid var(--border); border-radius:22px; color:var(--lilac-ink);
  text-decoration:none; box-shadow:var(--shadow-sm);
}
.lesson:hover { border-color:var(--lilac); }
.lesson small { display:block; font-size:var(--fs-tiny); color:var(--text-2); }
.lesson span:nth-child(2) { flex:1; }
.mark { display:flex; align-items:center; }
.mark i { width:38px; height:38px; border-radius:50%; background:conic-gradient(var(--lilac) 66.66%,var(--surface) 0); transform:rotate(-45deg); }
.mark i + i { width:30px; height:30px; margin:16px 0 0 -13px; background:conic-gradient(var(--accent) 25%,var(--surface) 0); transform:none; box-shadow:var(--shadow-sm); }
.coral {
  --tone: var(--coral);
  --tone-soft: var(--coral-soft);
  --tone-ink: var(--coral-ink);
}

.sky {
  --tone: var(--sky);
  --tone-soft: var(--sky-soft);
  --tone-ink: var(--sky-ink);
}

.lilac {
  --tone: var(--lilac);
  --tone-soft: var(--lilac-soft);
  --tone-ink: var(--lilac-ink);
}

.mint {
  --tone: var(--mint);
  --tone-soft: var(--mint-soft);
  --tone-ink: var(--mint-ink);
}

.welcome {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  min-height: 100%;
  padding: 28px 4px 20px;
}

.hello {
  display: flex;
  align-items: center;
  gap: 22px;
  width: min(100%, 600px);
}

.bubble {
  position: relative;
  flex: 1;
  min-width: 0;
  padding: 18px 22px;
  border: 1px solid var(--border);
  border-radius: 24px;
  border-top-left-radius: 8px;
  background: var(--surface);
  box-shadow: var(--shadow-md);
}

.hello-title {
  font-size: 22px;
  font-weight: 800;
  line-height: 1.35;
}

.hello-text {
  margin-top: 6px;
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-2);
}

.starters {
  display: grid;
  gap: 14px;
  width: min(100%, 640px);
}

.tabs {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

/* 分类卡：图标在上、标题在下，四个一排；窄屏下标题允许折成两行，不截断 */
.tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-width: 0;
  min-height: 96px;
  padding: 12px 6px 10px;
  border: 1.5px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--text);
  text-align: center;
  transition:
    transform 0.15s var(--ease),
    box-shadow 0.15s var(--ease),
    background-color 0.15s var(--ease),
    border-color 0.15s var(--ease),
    opacity 0.15s var(--ease);
}

.tab:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: var(--shadow-sm);
}

.tab.active {
  border-color: var(--tone);
  background: var(--tone-soft);
  color: var(--tone-ink);
  transform: translateY(-2px);
  box-shadow: var(--shadow-sm);
}

.tab:disabled {
  opacity: 0.6;
}

.tab-icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 46px;
  height: 46px;
  border-radius: 15px;
  background: var(--tone);
  color: var(--on-tone);
  transition: transform 0.15s var(--ease);
}

.tab.active .tab-icon {
  transform: scale(1.06);
}

.tab-text {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-size: var(--fs-small);
  font-weight: 700;
  line-height: 1.25;
  text-wrap: balance;
}

.caption {
  padding: 0 10px;
  font-size: var(--fs-tiny);
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-3);
}

.prompts {
  display: grid;
  gap: 8px;
}

.prompt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  min-height: calc(var(--control) + 14px);
  padding: 10px 14px 10px 22px;
  border: 1.5px solid var(--border);
  border-radius: 999px;
  background: var(--surface);
  color: var(--text);
  font-size: var(--fs-body);
  font-weight: 600;
  text-align: left;
  box-shadow: var(--shadow-sm);
  transition:
    transform 0.15s var(--ease),
    box-shadow 0.15s var(--ease),
    border-color 0.15s var(--ease),
    opacity 0.15s var(--ease);
}

.prompt:hover:not(:disabled) {
  border-color: var(--tone);
  transform: translateY(-1px);
  box-shadow:
    0 0 0 3px var(--tone-soft),
    var(--shadow-md);
}

.prompt:active:not(:disabled) {
  transform: translateY(0);
}

.prompt:disabled {
  opacity: 0.6;
}

.prompt svg {
  flex: none;
  color: var(--tone);
}

.example {
  width: min(100%, 640px);
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-lg);
}

.example summary {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: var(--control);
  padding: 0 18px;
  font-size: var(--fs-small);
  font-weight: 600;
  color: var(--text-2);
  list-style: none;
  cursor: pointer;
}

.example summary::-webkit-details-marker {
  display: none;
}

.example summary:hover {
  color: var(--text);
}

.talk {
  display: grid;
  gap: 12px;
  padding: 2px 18px 18px;
}

.say {
  display: flex;
  gap: 10px;
  max-width: 88%;
  padding: 10px 16px;
  font-size: var(--fs-small);
  line-height: 1.6;
}

.say.user {
  justify-self: end;
  flex-direction: column;
  gap: 2px;
  border-radius: 18px;
  border-bottom-right-radius: 6px;
  background: var(--user-bubble);
  color: var(--user-ink);
}

.say.buddy {
  align-items: flex-start;
  border: 1px solid var(--border);
  border-radius: 18px;
  border-top-left-radius: 6px;
  background: var(--surface);
}

.who {
  font-size: var(--fs-tiny);
  font-weight: 700;
  opacity: 0.7;
}

.swap-enter-active {
  transition:
    opacity 0.22s var(--ease),
    transform 0.22s var(--ease);
}

.swap-leave-active {
  transition: opacity 0.1s ease;
}

.swap-enter-from {
  opacity: 0;
  transform: translateY(8px);
}

.swap-leave-to {
  opacity: 0;
}

@media (max-width: 640px) {
  .welcome {
    justify-content: flex-start;
    gap: 24px;
    padding-top: 20px;
  }

  .hello {
    gap: 8px;
    text-align: left;
  }

  .hello-buddy { width:72px; height:72px; flex:none; }
  .bubble { min-width:0; padding:12px 14px; }
  .lesson { padding:12px 14px; gap:10px; }

  .hello-title {
    font-size: 20px;
  }

  .tab {
    min-height: 0;
    padding: 10px 4px 8px;
  }

  .tab-icon {
    width: 40px;
    height: 40px;
    border-radius: 13px;
  }
}
</style>
