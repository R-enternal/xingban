import { computed, ref } from 'vue';
import { router } from '@/router';
import { account, accountGeneration, offline } from '@/lib/context';
import { ApiError, request } from '@/lib/api';
import { draftText, forgetDrafts, rememberDraft, storedDraft } from '@/lib/drafts';
import { isUuid4 } from '@/lib/uuid';
import { accountPrompt, birthdayPrompt, ensureAccount, refreshAccount } from './account';

const LEGACY_SESSION_KEY = 'xingban.session';
const PROGRESS = { send: '星伴正在思考…', clear: '正在清空对话…', load: '正在恢复对话…' };

// 同一时刻只允许一个进行中的操作（send / clear / load / account / save），期间所有控件禁用。
const operation = ref('');
export const busy = computed(() => Boolean(operation.value));
export const progressText = computed(() => PROGRESS[operation.value] || '');
export const sending = computed(() => operation.value === 'send');
const navigationOverride = ref(false);
export const blockNavigation = computed(() => busy.value && !navigationOverride.value);

export const conversation = ref(blankConversation());
export const historyItems = ref([]);
export const historyError = ref('');
export const chatError = ref('');
export const allowSearch = ref(false);
// 发送途中先显示的用户消息；失败时直接移除。
export const pendingMessage = ref(null);
export const focusRequest = ref(0);

let historyVersion = 0;
let recoveringAccount = false;
let bootstrapPromise = null;

export const serviceStatus = computed(() => {
  if (offline.value) return 'offline';
  if (account.value?.mode === 'cloud' && !account.value.configured) return 'cloud-unconfigured';
  return account.value?.mode || '';
});
export const serviceLabel = computed(
  () => ({ offline: '服务暂不可用', 'cloud-unconfigured': '百炼待配置', mock: '离线模拟' })[serviceStatus.value] || '',
);

export const chatTitle = computed(() => {
  const selected = historyItems.value.find((item) => item.session_id === conversation.value.id);
  const firstLine = conversation.value.messages.find((message) => message.role === 'user')?.content.trim();
  return selected?.title || firstLine?.slice(0, 80) || '对话';
});

export const canClear = computed(
  () => Boolean(conversation.value.id) && conversation.value.messages.length > 0 && !conversation.value.readOnly,
);

export function setOperation(value) {
  operation.value = value;
}

export function requestComposerFocus() {
  focusRequest.value += 1;
}

export function sessionPath(id) {
  return `/api/local/session/${encodeURIComponent(id)}`;
}

function blankConversation() {
  return { id: null, messages: [], readOnly: false };
}

const draftKey = () => conversation.value.id || 'new';

// 程序自己改地址时要绕过“进行中禁止切换”的守卫。
export async function navigate(to, replace = false) {
  navigationOverride.value = true;
  try {
    await (replace ? router.replace(to) : router.push(to));
  } finally {
    navigationOverride.value = false;
  }
}

export function setConversation(result) {
  conversation.value = result
    ? {
        id: result.session_id,
        messages: result.messages.map((message) => ({ ...message, sources: message.sources || undefined })),
        readOnly: result.read_only,
      }
    : blankConversation();
  draftText.value = storedDraft(draftKey())?.text || '';
  chatError.value = '';
}

export async function refreshHistory() {
  const version = ++historyVersion;
  try {
    const result = await request('/api/local/sessions');
    if (version !== historyVersion) return;
    historyItems.value = result.sessions;
    historyError.value = '';
  } catch (error) {
    if (version !== historyVersion) return;
    if (await recoverChangedAccount(error)) return;
    historyError.value = error.message;
  }
}

// 旧版前端把会话编号存在 localStorage，第一次打开时认领到当前账户名下。
async function importLegacy() {
  let id;
  try {
    id = localStorage.getItem(LEGACY_SESSION_KEY);
  } catch {
    return;
  }
  if (!isUuid4(id)) return;
  try {
    await request('/api/local/import', { method: 'POST', body: { session_id: id } });
  } catch (error) {
    await recoverChangedAccount(error);
    return;
  }
  try {
    if (localStorage.getItem(LEGACY_SESSION_KEY) === id) localStorage.removeItem(LEGACY_SESSION_KEY);
  } catch {
    // 同一账户重复认领是幂等的。
  }
}

export function bootstrap() {
  if (!bootstrapPromise) {
    bootstrapPromise = (async () => {
      await ensureAccount();
      await importLegacy();
      await refreshHistory();
    })().catch((error) => {
      bootstrapPromise = null;
      throw error;
    });
  }
  return bootstrapPromise;
}

/**
 * Cookie 失效或换了账户后的自愈：清空一切本地状态，重新打开账户。
 * 返回 true 表示错误已被这里处理，调用方不必再提示。
 */
export async function recoverChangedAccount(error) {
  if (error.code === 'stale_response') return true;
  if (error.code !== 'account_changed' && error.code !== 'account_required') return false;
  if (recoveringAccount) {
    chatError.value = '暂时无法打开本机账户。请确认浏览器允许本机 Cookie，再刷新页面。';
    return true;
  }
  recoveringAccount = true;
  accountGeneration.value += 1;
  account.value = null;
  historyVersion += 1;
  historyItems.value = [];
  forgetDrafts();
  draftText.value = '';
  setConversation();
  await navigate('/chat', true);
  chatError.value = error.message;
  try {
    await ensureAccount();
    await refreshHistory();
  } catch {
    offline.value = true;
  } finally {
    recoveringAccount = false;
  }
  return true;
}

function enterNewConversation() {
  // 只读会话里敲的字带到新对话里，不让它丢。
  const carry = conversation.value.readOnly && !storedDraft('new') ? draftText.value : '';
  if (carry) {
    rememberDraft(carry, undefined, 'new');
    rememberDraft('', undefined, draftKey());
  }
  if (conversation.value.id) setConversation();
}

/** 地址栏里的会话编号变了：有编号就加载，没有就是新对话。传 null 表示已离开对话页。 */
export async function routeChanged(id) {
  if (id === null) return;
  if (!id) {
    enterNewConversation();
    return;
  }
  if (conversation.value.id === id) return;
  // 路由守卫正常会拦住这种情况；万一漏进来，也不能让加载操作打断进行中的请求。
  if (busy.value) {
    await navigate(conversation.value.id ? `/chat/${conversation.value.id}` : '/chat', true);
    return;
  }
  setOperation('load');
  chatError.value = '';
  try {
    await ensureAccount();
    setConversation(await request(sessionPath(id)));
    offline.value = false;
  } catch (error) {
    if (await recoverChangedAccount(error)) return;
    chatError.value = error.message;
    if (!error.status) offline.value = true;
  } finally {
    setOperation('');
  }
  // 没加载成功就把地址改回去，不让地址栏指向一个界面里没有的会话。
  if (conversation.value.id !== id) {
    await navigate(conversation.value.id ? `/chat/${conversation.value.id}` : '/chat', true);
  }
}

export function startNew() {
  if (busy.value) return;
  const route = router.currentRoute.value;
  if (route.name === 'chat' && !route.params.id) {
    chatError.value = '';
    requestComposerFocus();
    return;
  }
  void navigate('/chat');
}

async function handleSendError(error) {
  if (await recoverChangedAccount(error)) return;
  if (error.code === 'age_policy_changed') {
    conversation.value.readOnly = Boolean(conversation.value.id);
    if (!conversation.value.id) rememberDraft(draftText.value, undefined, draftKey());
    try {
      await refreshAccount();
    } catch (refreshError) {
      if (await recoverChangedAccount(refreshError)) return;
    }
    void refreshHistory();
  } else if (error.code === 'birthday_required' || error.code === 'age_out_of_range') {
    try {
      await refreshAccount();
    } catch (refreshError) {
      if (await recoverChangedAccount(refreshError)) return;
    }
    accountPrompt.value = birthdayPrompt();
    await navigate('/mode');
    return;
  }
  if (!error.status) offline.value = true;
  chatError.value = error.message;
}

let followupRetry = null;
export async function sendMessage({ withoutMemory = false, followup = '' } = {}) {
  if (busy.value || conversation.value.readOnly) return;
  const lastQuestion = conversation.value.messages.at(-2);
  if (withoutMemory && lastQuestion?.role !== 'user') return;
  const draft = withoutMemory ? lastQuestion.content : followup || draftText.value;
  const content = draft.trim();
  if (!content) {
    chatError.value = '请先输入消息。';
    requestComposerFocus();
    return;
  }

  chatError.value = '';
  setOperation('account');
  try {
    const hadAccount = Boolean(account.value);
    await ensureAccount();
    if (hadAccount && !account.value.age_mode) await refreshAccount();
  } catch (error) {
    if (!(await recoverChangedAccount(error))) {
      if (!error.status) offline.value = true;
      chatError.value = error.message;
    }
    setOperation('');
    return;
  }
  if (!account.value.age_mode) {
    rememberDraft(draft, undefined, draftKey());
    setOperation('');
    accountPrompt.value = birthdayPrompt();
    await navigate('/mode');
    return;
  }

  const key = draftKey();
  const saved = storedDraft(key);
  const preserve = Boolean(withoutMemory || followup);
  const retryKey = JSON.stringify([account.value.draft_scope, key, conversation.value.messages.length, content, withoutMemory]);
  const requestId = preserve
    ? (followupRetry?.key === retryKey ? followupRetry.id : crypto.randomUUID())
    : (saved?.text === draft && saved?.requestId ? saved.requestId : crypto.randomUUID());
  if (preserve) followupRetry = { key: retryKey, id: requestId };
  else rememberDraft(draft, requestId, key);
  const wasNew = !router.currentRoute.value.params.id;
  const online=allowSearch.value && !preserve;
  allowSearch.value=false;
  pendingMessage.value = { role: 'user', content, requestId };
  setOperation('send');
  try {
    const result = await request('/api/local/chat', {
      method: 'POST',
      body: { session_id: conversation.value.id || undefined, request_id: requestId, message: content, without_memory: withoutMemory, allow_search:online },
    });
    if (!isUuid4(result.session_id) || typeof result.reply !== 'string' || !result.reply.trim()) {
      throw new ApiError(200, 'invalid_reply', '收到的回复不完整，请再试一次。');
    }
    conversation.value.id = result.session_id;
    conversation.value.messages.push(
      { role: 'user', content },
      { role: 'assistant', content: result.reply, run_id: result.run_id, sources: result.sources || undefined, details: result.details },
    );
    followupRetry = null;
    if (!preserve) {
      draftText.value = '';
      rememberDraft('', undefined, key);
    }
    offline.value = false;
    if (wasNew) await navigate(`/chat/${result.session_id}`, true);
    void refreshHistory();
  } catch (error) {
    await handleSendError(error);
  } finally {
    pendingMessage.value = null;
    setOperation('');
  }
}

export async function clearSession() {
  if (busy.value || !canClear.value) return;
  setOperation('clear');
  chatError.value = '';
  try {
    const id = conversation.value.id;
    const result = await request(`${sessionPath(id)}/messages`, { method: 'DELETE' });
    rememberDraft('', undefined, id);
    setConversation(result);
    offline.value = false;
    void refreshHistory();
  } catch (error) {
    await handleSendError(error);
  } finally {
    setOperation('');
  }
}
