import { ref } from 'vue';
import { account } from './context';

const DRAFTS_KEY = 'local-chat.drafts';

// 输入框里的文字。草稿同时记在内存和 sessionStorage 里，刷新页面后还能找回。
export const draftText = ref('');
let drafts = {};

// 草稿按“模式 + 账户”隔离，换了账户就读不到上一个账户的草稿。
export function draftScope() {
  return account.value?.draft_scope ? `${account.value.mode}:${account.value.draft_scope}` : '';
}

export function storedDraft(key) {
  return Object.hasOwn(drafts, key) ? drafts[key] : undefined;
}

/**
 * 保存某个会话的草稿。requestId 跟着文字走：只要文字没变，重发时复用同一个编号，
 * 后端据此返回上一次的结果而不是重复写一条消息。
 */
export function rememberDraft(text, requestId, key) {
  if (text) drafts[key] = { text, requestId };
  else delete drafts[key];
  const scope = draftScope();
  if (!scope) return;
  try {
    sessionStorage.setItem(DRAFTS_KEY, JSON.stringify({ scope, drafts }));
  } catch {
    // 浏览器禁用存储时，草稿仍留在内存里。
  }
}

export function restoreDrafts(scope) {
  if (!scope) return;
  try {
    const saved = JSON.parse(sessionStorage.getItem(DRAFTS_KEY));
    if (saved?.scope === scope && saved?.drafts && typeof saved.drafts === 'object') drafts = saved.drafts;
    else if (saved) sessionStorage.removeItem(DRAFTS_KEY);
  } catch {
    // 读不出来就当没有草稿。
  }
}

export function forgetDrafts() {
  drafts = {};
  try {
    sessionStorage.removeItem(DRAFTS_KEY);
  } catch {
    // 同上。
  }
}
