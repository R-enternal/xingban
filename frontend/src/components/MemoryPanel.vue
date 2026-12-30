<script setup>
import { computed, onMounted, ref } from 'vue';
import AppIcon from '@/components/AppIcon.vue';
import { request } from '@/lib/api';

const props = defineProps({ referenceIds: { type: Array, default: null } });
const PATH = '/api/local/memories';
const KIND = { preference: '偏好', learning: '学习' };
const SOURCE = { user: '你自己说的', observed: '对话里看到的' };

const items = ref([]);
const enabled = ref(true);
const loaded = ref(false);
const busy = ref(false);
const error = ref('');
const editing = ref(null);
const confirming = ref('');

const groups = computed(() => {
  const map = new Map();
  for (const item of items.value) {
    if (!map.has(item.subject)) map.set(item.subject, []);
    map.get(item.subject).push(item);
  }
  return [...map].map(([subject, list]) => ({ subject, list }));
});

function adopt(result) {
  enabled.value = result.enabled;
  items.value = props.referenceIds
    ? result.memories.filter((item) => result.enabled && props.referenceIds.includes(item.id))
    : result.memories;
}

async function run(action) {
  busy.value = true;
  error.value = '';
  try {
    await action();
  } catch (failure) {
    error.value = failure.message;
    if (!failure.status || [401, 404, 409].includes(failure.status) || failure.status >= 500) {
      editing.value = null;
      confirming.value = '';
      loaded.value = false;
      items.value = [];
    }
  } finally {
    busy.value = false;
  }
}

function load() {
  return run(async () => {
    adopt(await request(PATH));
    loaded.value = true;
  });
}

function toggle(event) {
  const next = event.target.checked;
  event.target.checked = enabled.value;
  return run(() => request('/api/local/memory-settings', { method: 'PUT', body: { enabled: next } }).then(adopt));
}

function edit(item) {
  confirming.value = '';
  editing.value = { id: item.id, subject: item.subject, content: item.content };
}

const canSave = computed(() => Boolean(editing.value?.subject.trim() && editing.value?.content.trim()));

function saveEdit() {
  if (busy.value || !canSave.value) return;
  const current = { ...editing.value, subject: editing.value.subject.trim(), content: editing.value.content.trim() };
  return run(async () => {
    adopt(await request(`${PATH}/${current.id}`, { method: 'PUT', body: { subject: current.subject, content: current.content } }));
    editing.value = null;
  });
}

function remove(item) {
  return run(async () => {
    adopt(await request(`${PATH}/${item.id}`, { method: 'DELETE' }));
    confirming.value = '';
    if (editing.value?.id === item.id) editing.value = null;
  });
}

onMounted(load);
</script>

<template>
  <section class="memory" :class="{ inline: referenceIds }" :aria-label="referenceIds ? '本次参考的记忆' : '学习记忆'">
    <div v-if="!referenceIds" class="memory-head">
      <div>
        <h2 id="memory-title">学习记忆</h2>
        <p class="help">
          只保存你亲口说过的讲解偏好和学习情况，内容照抄你的原话，例如“喜欢用例子讲解”。关闭后对话不再使用这些记录；删除后会移除这条学习记忆，原对话仍会留在历史中。
        </p>
      </div>
      <label class="switch" :class="{ on: enabled }">
        <input type="checkbox" :checked="enabled" :disabled="busy || !loaded" @change="toggle" />
        <span class="track" aria-hidden="true"></span>
        <span>{{ enabled ? '已开启' : '已关闭' }}</span>
      </label>
    </div>

    <p v-if="error" class="notice error" role="alert"><AppIcon name="alert" :size="16" />{{ error }}</p>
    <button v-if="error && !loaded" class="btn btn-outline sm" type="button" :disabled="busy" @click="load">重新加载学习记忆</button>
    <p v-else-if="loaded && !enabled && items.length" class="notice warn" role="status">
      <AppIcon name="info" :size="16" />记忆已关闭，这些记录暂时不会用于对话，直到你重新开启。
    </p>
    <p v-if="referenceIds && loaded && !enabled" class="empty">学习记忆已关闭。</p>
    <p v-else-if="loaded && !items.length" class="empty">{{ referenceIds ? '这些记录已移除。' : '还没有保存任何学习记录。' }}</p>
    <p v-else-if="referenceIds && items.length" class="help">这里显示的是记录的当前内容。修改后下次生效，移除后原对话仍会保留。</p>

    <div v-for="group in groups" :key="group.subject" class="group">
      <h3>{{ group.subject }}</h3>
      <ul>
        <li v-for="item in group.list" :key="item.id">
          <form v-if="editing?.id === item.id" class="edit" @submit.prevent="saveEdit">
            <label>
              主题
              <input v-model="editing.subject" maxlength="24" :disabled="busy" />
            </label>
            <label>
              内容
              <input v-model="editing.content" maxlength="100" :disabled="busy" />
            </label>
            <div class="actions">
              <button class="btn btn-primary sm" type="submit" :disabled="busy || !canSave">保存</button>
              <button class="btn btn-ghost sm" type="button" :disabled="busy" @click="editing = null">取消</button>
            </div>
          </form>
          <div v-else class="entry">
            <span class="tag" :class="item.kind">{{ KIND[item.kind] }}</span>
            <span class="body">
              <span class="text">{{ item.content }}</span>
              <span class="meta">{{ SOURCE[item.source] }} · {{ item.updated_at.slice(0, 10) }}</span>
            </span>
            <span class="actions">
              <button class="btn btn-outline sm" type="button" :disabled="busy" @click="edit(item)">修改</button>
              <template v-if="confirming !== item.id">
                <button v-if="referenceIds && item.kind === 'learning'" class="btn btn-ghost sm" type="button"
                        :disabled="busy" @click="confirming = item.id">我已经会了</button>
                <button v-else class="btn btn-ghost sm" type="button" :disabled="busy" @click="confirming = item.id">删除</button>
              </template>
              <template v-else>
                <button class="btn btn-danger sm" type="button" :disabled="busy" @click="remove(item)">
                  {{ referenceIds ? '确认移除这条记忆' : '确认删除' }}
                </button>
                <button class="btn btn-ghost sm" type="button" :disabled="busy" @click="confirming = ''">取消</button>
              </template>
            </span>
          </div>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.memory {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 22px 24px 24px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--canvas);
  backdrop-filter: blur(18px);
  box-shadow: var(--shadow-sm);
}

.memory.inline {
  padding: 12px;
  gap: 10px;
  box-shadow: none;
  overflow-wrap: anywhere;
}

.memory-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.memory-head > div {
  display: grid;
  gap: 6px;
}

h2 {
  margin: 0;
  font-size: var(--fs-body);
}

.help {
  max-width: 52ch;
  margin: 0;
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-3);
}

.switch {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 8px;
  font-size: var(--fs-small);
  font-weight: 700;
  color: var(--text-2);
  cursor: pointer;
}

.switch input {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
}

.switch .track {
  position: relative;
  width: 46px;
  height: 26px;
  border-radius: 13px;
  background: var(--border-strong);
  transition: background-color 0.2s var(--ease);
}

.switch .track::after {
  content: '';
  position: absolute;
  top: 3px;
  left: 3px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  transition: transform 0.2s var(--ease);
}

.switch.on .track {
  background: var(--mint);
}

.switch.on .track::after {
  transform: translateX(20px);
}

.switch input:focus-visible + .track {
  box-shadow: 0 0 0 4px var(--accent-soft);
}

.switch input:disabled ~ * {
  opacity: 0.6;
}

.empty {
  margin: 0;
  font-size: var(--fs-small);
  color: var(--text-3);
}

.group {
  display: grid;
  gap: 8px;
}

h3 {
  margin: 0;
  font-size: var(--fs-small);
  color: var(--text-2);
}

ul {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

li {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}

.entry,
.edit {
  display: flex;
  align-items: center;
  gap: 12px;
}

.inline .entry { flex-wrap: wrap; }
.inline .edit input { min-width: 0; }
.inline .edit label { width: 100%; min-width: 0; }

.edit {
  flex-wrap: wrap;
}

.edit label {
  display: grid;
  gap: 4px;
  font-size: var(--fs-tiny);
  font-weight: 700;
  color: var(--text-2);
}

.edit input {
  width: 100%;
  min-width: 200px;
  height: 40px;
  padding: 0 12px;
  border: 1.5px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--text);
  font-size: var(--fs-small);
  letter-spacing: normal;
}

.edit input:focus {
  outline: 0;
  border-color: var(--accent);
  box-shadow: 0 0 0 4px var(--accent-soft);
}

.tag {
  flex: none;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: var(--fs-tiny);
  font-weight: 700;
}

.tag.preference {
  background: var(--lilac-soft);
  color: var(--lilac-ink);
}

.tag.learning {
  background: var(--sky-soft);
  color: var(--sky-ink);
}

.body {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.text {
  font-size: var(--fs-small);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.meta {
  font-size: var(--fs-tiny);
  color: var(--text-3);
}

.actions {
  display: flex;
  flex: none;
  gap: 8px;
}

.btn.sm {
  min-height: 36px;
  padding: 0 14px;
  border-radius: var(--radius-sm);
  font-size: var(--fs-tiny);
}

@media (max-width: 640px) {
  .memory-head,
  .entry {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
