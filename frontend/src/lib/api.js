import { account, accountGeneration } from './context';

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

/**
 * 调用后端接口。
 * scoped 为 true 的请求会带上账户标识头，并在返回时核对账户代数：
 * 若请求期间账户被重置，这次响应直接作废（stale_response），绝不写进新账户的界面。
 */
export async function request(path, { method = 'GET', body, scoped = true } = {}) {
  const generation = accountGeneration.value;
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (scoped && account.value?.draft_scope) headers['X-Local-Account'] = account.value.draft_scope;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 90000);
  let response;
  let payload;
  try {
    response = await fetch(path, {
      signal: controller.signal,
      method,
      cache: 'no-store',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    payload = await response.json();
  } catch (error) {
    if (controller.signal.aborted) {
      throw new ApiError(0, 'timeout', '等待时间过长，请稍后重试。');
    }
    if (error instanceof SyntaxError) throw new ApiError(response.status, 'invalid_response', '服务回复格式异常，请重试。');
    throw new ApiError(0, 'network_error', '暂时连不上本机服务。请检查服务状态，稍后再试。');
  } finally {
    clearTimeout(timeout);
  }
  if (scoped && generation !== accountGeneration.value) {
    throw new ApiError(409, 'stale_response', '本地账户已变化。');
  }
  if (response.status===423) window.dispatchEvent(new Event('family-locked'));
  if (!response.ok || payload?.code !== 200) {
    const message = typeof payload?.message === 'string' && payload.message.trim();
    throw new ApiError(response.status, payload?.error, message || '暂时没有收到可用的结果，请再试一次。');
  }
  return payload;
}
