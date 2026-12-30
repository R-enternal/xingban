<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import AppIcon from '@/components/AppIcon.vue';
import MemoryPanel from '@/components/MemoryPanel.vue';
import StarBuddy from '@/components/StarBuddy.vue';
import { forgetDrafts } from '@/lib/drafts';
import { request } from '@/lib/api';
import { account, previewMode } from '@/lib/context';
import { MODES } from '@/lib/modes';
import { productName, accountPrompt, adoptAccount, ensureAccount } from '@/stores/account';
import {
  busy,
  chatError,
  conversation,
  navigate,
  recoverChangedAccount,
  refreshHistory,
  sessionPath,
  setConversation,
  setOperation,
} from '@/stores/chat';

const HINTS = {
  invalid: '这个日期不存在，请核对一下。',
  future: '生日不能晚于今天。',
  range: '目前仅支持 6–18 岁，请核对生日。',
};
const DEFAULT_HINT = '请按 YYYY-MM-DD 输入，适用年龄为 6–18 岁。';

const birthday = ref('');
const guardian=ref('');
const levelStatus=ref('');
async function chooseLevel(event){
  const el=event.target;
  el.disabled=true;
  try{
    const data=await request('/api/local/level',{method:'PUT',body:{level:el.value}});
    account.value.level=data.level;
    levelStatus.value='已保存，下次学习提问生效。';
  }catch(e){levelStatus.value=e.message; el.value=account.value.level;}
  finally{el.disabled=false;}
}
function openFamily(){window.dispatchEvent(new Event('family-open'));}
const accountError = ref('');
const invalid = ref(false);
const birthdayEl = ref(null);

// 后端按出生日期决定模式（6–12 岁儿童，13–18 岁青少年），这里先在本地算一遍，用来高亮卡片和放行按钮。
function derive(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
  if (!match) return null;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) return 'invalid';
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (date > today) return 'future';
  let age = today.getFullYear() - year;
  if (today.getMonth() < month - 1 || (today.getMonth() === month - 1 && today.getDate() < day)) age -= 1;
  if (age >= 6 && age <= 12) return { mode: 'child', age };
  if (age >= 13 && age <= 18) return { mode: 'teen', age };
  return 'range';
}

const derived = computed(() => derive(birthday.value));
// null 表示还没填完，字符串表示填了但不合法，只有对象才代表算出了模式。
const resolved = computed(() => (derived.value && typeof derived.value === 'object' ? derived.value : null));
const activeMode = computed(() => resolved.value?.mode || '');
const ageText = computed(() => (resolved.value ? `${resolved.value.age} 岁` : ''));
const dirty = computed(() => birthday.value.trim() !== (account.value?.birthday || ''));
const canSave = computed(() => Boolean(activeMode.value) && dirty.value);
const hasMode = computed(() => Boolean(account.value?.age_mode));
const heading = computed(() => (hasMode.value ? '选择模式' : '先认识一下你'));
const hint = computed(() => {
  if (resolved.value) {
    const name = MODES.find((mode) => mode.key === resolved.value.mode).name;
    return `${resolved.value.age} 岁 · 将以${name}对话`;
  }
  if (!birthday.value.trim()) return DEFAULT_HINT;
  return HINTS[derived.value] || DEFAULT_HINT;
});
const hintIsWarning = computed(() => typeof derived.value === 'string');
const changesBirthday = computed(() => canSave.value && Boolean(account.value?.birthday));

// 生日一填出另一个模式，就先把整套主题切成那个模式给用户预览；离开这一页时还原成账户里保存的模式。
watch(
  [activeMode, dirty],
  () => {
    previewMode.value = dirty.value && activeMode.value ? activeMode.value : '';
  },
  { immediate: true },
);
onUnmounted(() => {
  previewMode.value = '';
});

onMounted(async () => {
  birthday.value = account.value?.birthday || '';
  if (account.value) return;
  setOperation('account');
  try {
    await ensureAccount();
    birthday.value = account.value?.birthday || '';
  } catch (error) {
    if (!(await recoverChangedAccount(error))) accountError.value = error.message;
  } finally {
    setOperation('');
  }
});

function pick(key) {
  if (busy.value) return;
  if (activeMode.value === key) return;
  accountError.value = key === 'child' ? '填写 6–12 岁的出生日期，就会进入儿童模式。' : '填写 13–18 岁的出生日期，就会进入青少年模式。';
  birthdayEl.value?.focus();
}

const confirmErase = ref(false);

async function manageAccount(remove) {
  if (busy.value || (remove && !confirmErase.value)) return;
  setOperation('account');
  accountError.value = '';
  try {
    if (remove) {
      await request('/api/local/account', { method: 'DELETE' });
      forgetDrafts();
      window.location.replace('/');
      return;
    }
    const { data } = await request('/api/local/account/export');
    const file = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = '学习记录.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  } catch (error) {
    if (!(await recoverChangedAccount(error))) accountError.value = error.message;
  } finally {
    setOperation('');
  }
}

async function save() {
  if (busy.value) return;
  const entered = birthday.value.trim();
  if (!activeMode.value) {
    invalid.value = true;
    accountError.value = typeof derived.value === 'string' ? HINTS[derived.value] : '请输入有效的出生日期，格式为 YYYY-MM-DD。';
    birthdayEl.value?.focus();
    return;
  }

  setOperation('save');
  accountError.value = '';
  try {
    await ensureAccount();
    const body={birthday:entered};
    if(account.value?.shared)body.guardian=guardian.value;
    guardian.value='';
    adoptAccount(await request('/api/local/account', { method: 'PUT', body }));
  } catch (error) {
    if (await recoverChangedAccount(error)) return;
    if (error.status === 422 || error.status === 400) invalid.value = true;
    accountError.value = error.message;
    birthdayEl.value?.focus({ preventScroll: true });
    return;
  } finally {
    setOperation('');
  }
  await leave(true);
}

async function leave(saved) {
  // 刚改过生日，当前会话可能已经变成只读，回对话页前重新读一遍。
  if (saved && conversation.value.id) {
    setOperation('load');
    try {
      setConversation(await request(sessionPath(conversation.value.id)));
    } catch (error) {
      if (await recoverChangedAccount(error)) return;
      chatError.value = error.message;
    } finally {
      setOperation('');
    }
  }
  accountPrompt.value = '';
  await navigate(conversation.value.id ? `/chat/${conversation.value.id}` : '/chat', true);
  void refreshHistory();
}
</script>

<template>
  <main class="mode-page">
    <header class="head">
      <button class="icon-btn" type="button" :disabled="busy" aria-label="返回对话" @click="leave(false)">
        <AppIcon name="arrow-left" />
      </button>
      <div class="brand"><StarBuddy :size="38" /><span>{{ productName }}</span></div>
    </header>

    <div class="panel">
      <div class="intro">
        <StarBuddy :size="128" mood="happy" float class="intro-buddy" />
        <div>
          <h1>{{ heading }}</h1>
          <p class="lead">告诉我你的出生日期，我会按你的年龄换一种聊天方式。表达方式、解释深度和安全规则都会不一样。</p>
        </div>
      </div>

      <p v-if="accountPrompt" class="notice warn" role="status"><AppIcon name="info" :size="16" />{{ accountPrompt }}</p>

      <div class="cards" role="radiogroup" aria-label="年龄模式">
        <button
          v-for="mode in MODES"
          :key="mode.key"
          class="card"
          :class="[mode.key, { active: activeMode === mode.key }]"
          type="button"
          role="radio"
          :aria-checked="activeMode === mode.key"
          :disabled="busy"
          @click="pick(mode.key)"
        >
          <span class="preview"><StarBuddy :size="84" :mood="mode.key === 'child' ? 'happy' : 'idle'" /></span>
          <span class="card-body">
            <span class="card-name">{{ mode.name }}</span>
            <span class="range">{{ mode.range }}</span>
            <span class="points" role="list">
              <span v-for="point in mode.points" :key="point" role="listitem"><AppIcon name="check" :size="14" />{{ point }}</span>
            </span>
          </span>
          <span class="check"><AppIcon name="check" :size="15" /></span>
        </button>
      </div>

      <form class="birthday" novalidate @submit.prevent="save">
        <label v-if="account?.shared">监护人口令（确认生日）<input v-model="guardian" type="password" autocomplete="off" maxlength="12" inputmode="numeric"></label>
        <div class="field">
          <label for="birthday">出生日期</label>
          <div class="row">
            <AppIcon name="calendar" :size="20" class="calendar" />
            <input
              id="birthday"
              ref="birthdayEl"
              v-model="birthday"
              type="text"
              inputmode="text"
              maxlength="10"
              placeholder="YYYY-MM-DD"
              autocomplete="bday"
              aria-describedby="birthday-help"
              :aria-invalid="invalid ? 'true' : undefined"
              :disabled="busy"
              @input="invalid = false; accountError = ''"
            />
            <span v-if="activeMode" class="age">{{ ageText }}</span>
          </div>
        </div>
        <p id="birthday-help" class="help" :class="{ warn: hintIsWarning }">{{ hint }}</p>
        <p v-if="accountError" class="notice error" role="alert"><AppIcon name="alert" :size="16" />{{ accountError }}</p>
        <p v-if="changesBirthday" class="help">保存新生日后，即使年龄模式相同，之前的对话也只能查看。你可以随时开始新对话。</p>

        <div class="actions">
          <button v-if="canSave || !hasMode" class="btn btn-primary btn-lg" type="submit" :disabled="busy || !canSave">
            {{ hasMode ? '保存并返回对话' : '保存并开始对话' }}
          </button>
          <button v-if="hasMode" class="btn btn-outline btn-lg" type="button" :disabled="busy" @click="leave(false)">返回对话</button>
        </div>
      </form>

      <label v-if="account" class="level">讲解难度
        <select :value="account.level" @change="chooseLevel">
          <option value="">跟随年龄</option><option value="primary1">小学低年级</option>
          <option value="primary2">小学中年级</option><option value="primary3">小学高年级</option>
          <option value="middle">初中</option><option value="high">高中</option>
        </select><small role="status">{{ levelStatus || '只影响讲解，不改变安全保护。' }}</small>
      </label>
      <button type="button" class="btn btn-outline" @click="openFamily">家庭档案与学习汇总</button>
      <MemoryPanel v-if="hasMode" />
      <section v-if="account" class="account-data" aria-labelledby="account-data-title">
        <h2 id="account-data-title">本机账户与数据</h2>
        <p class="help">本机数据库没有加密。这个账户靠浏览器 Cookie 识别。清除 Cookie 或更换浏览器后，原来的记录可能无法找回。导出的文件包含生日、对话和学习记忆，请妥善保管。</p>
        <div class="actions">
          <button type="button" class="btn btn-outline" :disabled="busy" @click="manageAccount(false)">导出我的数据</button>
          <button v-if="account.shared" class="btn btn-ghost" @click="openFamily">由监护人删除档案</button>
          <button v-else-if="!confirmErase" type="button" class="btn btn-ghost" :disabled="busy" @click="confirmErase = true">删除本机账户</button>
          <template v-else>
            <p class="help" role="alert">这会永久删除本账户在云端模式和演示模式下的本机对话、生日和学习记忆。已导出的文件与外部服务记录需单独管理。</p>
            <button type="button" class="btn btn-outline" :disabled="busy" @click="confirmErase = false">取消</button>
            <button type="button" class="btn btn-danger" :disabled="busy" @click="manageAccount(true)">确认永久删除</button>
          </template>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.level{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:16px 0}
.level select{padding:9px;border-radius:12px;color:#272c62;background:white;border:1px solid #d7dbed}
.account-data {
  padding: 20px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface);
}
.account-data h2 { font-size: 1.05rem; margin: 0 0 8px; }
.account-data .actions { flex-wrap: wrap; }
.account-data .help { line-height: 1.65; }

.mode-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
  width: min(100%, 880px);
  min-height: 100dvh;
  margin: 0 auto;
  padding: 20px clamp(16px, 4vw, 32px) 48px;
}

.head {
  display: flex;
  align-items: center;
  gap: 14px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 21px;
  font-weight: 800;
  letter-spacing: 0.02em;
}

.panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  gap: 18px;
  margin-top: 24px;
}

.intro {
  display: flex;
  align-items: center;
  gap: 22px;
}

h1 {
  font-size: clamp(28px, 4vw, 40px);
  font-weight: 800;
  line-height: 1.25;
}

.lead {
  max-width: 46em;
  margin-top: 10px;
  font-size: var(--fs-small);
  line-height: 1.65;
  color: var(--text-2);
}

.cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.card {
  position: relative;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 0;
  border: 2px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--surface);
  color: var(--text);
  text-align: left;
  box-shadow: var(--shadow-sm);
  transition:
    border-color 0.15s var(--ease),
    box-shadow 0.15s var(--ease),
    transform 0.15s var(--ease);
}

.card:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: var(--shadow-md);
}

.card.active {
  border-color: var(--accent);
  box-shadow:
    0 0 0 4px var(--accent-soft),
    var(--shadow-md);
}

/* 两张卡片顶部的预览条直接展示各自模式的天空 */
.card.child .preview {
  background: linear-gradient(180deg, #9fd3ff, #e6f4ff);
}

.card.teen .preview {
  background: linear-gradient(180deg, #0a0d24, #261c5a);
  --buddy-halo: 1;
  --spark: #e9deff;
}

.preview {
  display: grid;
  place-items: center;
  height: 150px;
}

.card-body {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 18px 20px 20px;
}

.card-name {
  font-size: 22px;
  font-weight: 800;
  line-height: 1.3;
}

.range {
  padding: 1px 12px;
  border-radius: 999px;
  background: var(--surface-2);
  font-size: var(--fs-tiny);
  font-weight: 700;
  color: var(--text-2);
}

.points {
  display: grid;
  gap: 5px;
  margin-top: 6px;
  font-size: var(--fs-small);
  line-height: 1.5;
  color: var(--text-2);
}

.points [role='listitem'] {
  display: flex;
  align-items: center;
  gap: 8px;
}

.points svg {
  flex: none;
  color: var(--text-3);
}

.check {
  position: absolute;
  top: 14px;
  right: 14px;
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--accent);
  color: var(--accent-ink);
  box-shadow: var(--shadow-sm);
  opacity: 0;
  transform: scale(0.6);
  transition:
    opacity 0.15s var(--ease),
    transform 0.2s var(--ease);
}

.card.active .check {
  opacity: 1;
  transform: none;
}

.birthday {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 22px 24px 24px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--canvas);
  backdrop-filter: blur(18px);
  box-shadow: var(--shadow-sm);
}

.field {
  display: grid;
  gap: 8px;
}

.birthday label {
  font-size: var(--fs-small);
  font-weight: 700;
  color: var(--text-2);
}

.row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.calendar {
  color: var(--text-3);
}

input {
  width: 220px;
  height: calc(var(--control) + 8px);
  padding: 0 16px;
  border: 1.5px solid var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  font-size: var(--fs-body);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.06em;
  transition:
    border-color 0.15s var(--ease),
    box-shadow 0.15s var(--ease);
}

input::placeholder {
  color: var(--text-3);
  letter-spacing: 0.02em;
}

input:focus {
  outline: 0;
  border-color: var(--accent);
  box-shadow: 0 0 0 4px var(--accent-soft);
}

input[aria-invalid='true'] {
  border-color: var(--danger);
  box-shadow: 0 0 0 4px var(--danger-soft);
}

.age {
  padding: 2px 12px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-soft-ink);
  font-size: var(--fs-small);
  font-weight: 700;
  animation: rise 0.2s var(--ease) both;
}

.help {
  font-size: var(--fs-small);
  color: var(--text-3);
}

.help.warn {
  color: var(--danger-ink);
}

.actions {
  display: flex;
  gap: 12px;
  margin-top: 12px;
}

@media (max-width: 680px) {
  .cards {
    grid-template-columns: 1fr;
  }

  .preview {
    height: 110px;
  }

  .intro {
    flex-direction: column;
    align-items: flex-start;
    gap: 12px;
  }

  .actions,
  .actions .btn {
    width: 100%;
  }

  input {
    flex: 1;
    min-width: 0;
    width: auto;
  }
}
</style>
