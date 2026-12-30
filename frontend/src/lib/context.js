import { ref } from 'vue';

// 本机账户（由 /api/local/account 返回）。
export const account = ref(null);
// 账户被重置（Cookie 失效、换了账户）时“代数”+1，用来丢弃旧账户尚未返回的响应。
export const accountGeneration = ref(0);
// 本机服务是否连不上。
export const offline = ref(false);
// 模式页里还没保存的模式：填了生日就先按它预览整套主题，离开模式页时清空。
export const previewMode = ref('');
