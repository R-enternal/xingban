import { ref } from 'vue';

// 窄屏下不自动把焦点放进输入框，避免手机键盘一进来就弹出来。
export const narrow = ref(false);
// 历史抽屉是否展开。它现在在所有宽度下都是覆盖式抽屉，所以默认收起。
export const sidebarOpen = ref(false);

if (typeof window !== 'undefined' && 'matchMedia' in window) {
  const query = window.matchMedia('(max-width: 900px)');
  narrow.value = query.matches;
  query.addEventListener('change', (event) => {
    narrow.value = event.matches;
  });
}
