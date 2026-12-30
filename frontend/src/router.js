import { createRouter, createWebHashHistory } from 'vue-router';

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'entry', component: () => import('./views/EntryView.vue') },
    { path: '/home', name: 'home', component: () => import('./views/HomeView.vue') },
    { path: '/practice', name: 'practice', component: () => import('./views/PracticeView.vue') },
    { path: '/mode', name: 'mode', component: () => import('./views/ModeView.vue') },
    { path: '/chat/:id?', name: 'chat', component: () => import('./views/ChatView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  // 换页回到顶部；浏览器前进/后退时恢复原来的位置。
  scrollBehavior(_to, _from, saved) {
    return saved ?? { top: 0 };
  },
});
