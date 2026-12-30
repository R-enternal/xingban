import { createApp } from 'vue';
import App from './App.vue';
import { router } from './router';
import { blockNavigation } from './stores/chat';
import './styles/base.css';

// 旧版前端的会话地址形如 #chat/<id>，统一改成路由认识的 #/chat/<id>。
const legacy = /^#chat\/([0-9a-f-]{36})$/i.exec(location.hash);
if (legacy) history.replaceState(null, '', `${location.pathname}${location.search}#/chat/${legacy[1]}`);

// 请求进行中不允许切换页面，避免回复到达时地址栏指向别处。
router.beforeEach(() => {
  if (blockNavigation.value) return false;
});

createApp(App).use(router).mount('#app');
