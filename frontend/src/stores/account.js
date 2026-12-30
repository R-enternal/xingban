import { computed, ref } from 'vue';
import { account, accountGeneration, offline } from '@/lib/context';
import { ApiError, request } from '@/lib/api';
import { draftScope, draftText, rememberDraft, restoreDrafts, storedDraft } from '@/lib/drafts';

export const AGE_LABELS = { child: '儿童模式', teen: '青少年模式' };

// 账户接口返回前先显示后端填在 <title> 里的产品名，保证任何地方都不写死名字。
export const productName = computed(() => account.value?.product_name || (document.title === '__PRODUCT_NAME__' ? '' : document.title));

// 跳到模式页时带过去的一句提示（例如“请先填写出生日期”）。
export const accountPrompt = ref('');
let accountRequest = null;

export function adoptAccount(result) {
  const previous = account.value;
  account.value = result;
  if (!previous) {
    // 第一次拿到账户：恢复这个账户的草稿，但不覆盖用户已经敲进去的字。
    const unsaved = draftText.value;
    restoreDrafts(draftScope());
    if (unsaved) {
      const previousDraft = storedDraft('new');
      rememberDraft(unsaved, previousDraft?.text === unsaved ? previousDraft.requestId : undefined, 'new');
    } else {
      draftText.value = storedDraft('new')?.text || '';
    }
  }
  offline.value = false;
}

export function ensureAccount() {
  if (account.value) return Promise.resolve(account.value);
  // 多处同时要账户时只发一次请求。
  if (!accountRequest) {
    accountRequest = request('/api/local/account', { scoped: false })
      .then((result) => {
        adoptAccount(result);
        return result;
      })
      .finally(() => {
        accountRequest = null;
      });
  }
  return accountRequest;
}

export async function refreshAccount() {
  const generation = accountGeneration.value;
  const updated = await request('/api/local/account', { scoped: false });
  if (generation !== accountGeneration.value) throw new ApiError(409, 'stale_response', '本地账户已变化。');
  if (account.value?.draft_scope && account.value.draft_scope !== updated.draft_scope) {
    throw new ApiError(409, 'account_changed', '本机账户已变化，请重新开始对话。');
  }
  adoptAccount(updated);
}

export function birthdayPrompt() {
  return account.value?.birthday
    ? '当前出生日期对应的年龄不在 6–18 岁范围内。请填写正确的出生日期，再返回发送。'
    : '请先填写出生日期。保存后，你可以回来发送这条消息。';
}
