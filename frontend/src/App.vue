<script setup>
import { onMounted, watchEffect, ref } from 'vue';
import FamilyPanel from '@/components/FamilyPanel.vue';
import { request } from '@/lib/api';
import { forgetDrafts } from '@/lib/drafts';

const family=ref(null), showFamily=ref(false), failed=ref(false);
function changed(){
  forgetDrafts();
  document.documentElement.style.visibility='hidden';
  location.reload();
}
window.addEventListener('storage', e=>{if(e.key==='xingban.profile.change') changed();});
window.addEventListener('pageshow', e=>{if(e.persisted) changed();});
window.addEventListener('family-open', ()=>showFamily.value=true);
window.addEventListener('family-locked', changed);
async function check(){
  try{
    const info=await request('/api/local/family',{scoped:false});
    if(family.value && (family.value.active!==info.active || family.value.enrolled!==info.enrolled)) return changed();
    family.value=info;
    if(info.enrolled && !info.active) showFamily.value=true;
  }catch{failed.value=true;}
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden && family.value) check();});
import { useRouter } from 'vue-router';
import { account, offline, previewMode } from '@/lib/context';
import { bootstrap, chatError } from '@/stores/chat';

const router = useRouter();
const themeColorMeta = document.querySelector('meta[name="theme-color"]');
const THEME_COLORS = { child: '#9fd3ff', teen: '#141a44' };

// 产品名来自账户接口；年龄模式写到 <html data-age-mode> 上，由 CSS 切换整套“白天 / 夜晚”主题。
// 模式页还没保存的选择（previewMode）优先，用来当场预览换模式后的样子。
watchEffect(() => {
  const name = account.value?.product_name;
  if (name) document.title = name;
  const mode = previewMode.value || account.value?.age_mode || '';
  document.documentElement.dataset.ageMode = mode;
  themeColorMeta?.setAttribute('content', THEME_COLORS[mode] || THEME_COLORS.child);
});

// 直接打开 #/home、#/mode 或某个会话地址时也要先建立账户、拉历史。
onMounted(async () => {
  await check();
  if (!family.value || (family.value.enrolled && !family.value.active)) return;
  if (family.value.enrolled) setInterval(check,30000);
  await router.isReady();
  if (router.currentRoute.value.name === 'entry') return;
  try {
    await bootstrap();
  } catch (error) {
    if (!error.status) offline.value = true;
    if (!router.currentRoute.value.params.id) chatError.value = error.message;
  }
});
</script>

<template>
  <div class="scene" aria-hidden="true">
    <div class="sun" />
    <div class="cloud c1" />
    <div class="cloud c2" />
    <div class="cloud c3" />
    <div class="aurora a" />
    <div class="aurora b" />
    <div class="stars s1" />
    <div class="stars s2" />
    <div class="stars s3" />
  </div>
  <p v-if="failed" role="alert">无法确认本机档案。若刚升级，请先关闭旧服务，再从星伴文件夹重新启动。<button @click="changed">重新连接</button></p>
  <FamilyPanel v-if="family && showFamily" :state="family" @close="showFamily=false" />
  <router-view v-if="family && !failed && (!family.enrolled || family.active)" v-slot="{ Component }">
    <Transition name="page" mode="out-in">
      <component :is="Component" />
    </Transition>
  </router-view>
</template>

<style scoped>
/* 背景分两层各自写死渐变，切主题时用透明度交叉淡入（渐变本身没法平滑过渡） */
.scene {
  position: fixed;
  inset: 0;
  z-index: -1;
  overflow: hidden;
  pointer-events: none;
}

.scene::before,
.scene::after {
  content: '';
  position: absolute;
  inset: 0;
  /* 两层渐变都压到最底下，云、极光、星星这些真实元素才能画在渐变上面 */
  z-index: -1;
  transition: opacity 0.6s var(--ease);
}

/* 白天：天蓝到暖白 */
.scene::before {
  background: linear-gradient(180deg, #9fd3ff, #ddf0ff 46%, #fff4dc);
}

/* 夜晚：深蓝到暗紫 */
.scene::after {
  background: linear-gradient(180deg, #0a0d24, #141a44 50%, #2a1e62);
  opacity: 0;
}

html[data-age-mode='teen'] .scene::after {
  opacity: 1;
}

.sun {
  position: absolute;
  top: -24vmax;
  right: -16vmax;
  width: 68vmax;
  height: 68vmax;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255, 214, 110, 0.85), rgba(255, 214, 110, 0) 62%);
  transition: opacity 0.6s var(--ease);
}

.cloud {
  position: absolute;
  left: 0;
  width: 240px;
  height: 76px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.66);
  filter: blur(0.5px);
  animation: drift linear infinite;
  transition: opacity 0.6s var(--ease);
}

.cloud::before,
.cloud::after {
  content: '';
  position: absolute;
  border-radius: 50%;
  background: inherit;
}

.cloud::before {
  width: 110px;
  height: 110px;
  left: 42px;
  top: -56px;
}

.cloud::after {
  width: 76px;
  height: 76px;
  right: 38px;
  top: -36px;
}

.c1 {
  top: 12%;
  animation-duration: 95s;
  animation-delay: -30s;
}

.c2 {
  top: 30%;
  opacity: 0.5;
  transform: scale(0.7);
  animation-duration: 130s;
  animation-delay: -85s;
}

.c3 {
  top: 66%;
  opacity: 0.42;
  transform: scale(0.55);
  animation-duration: 160s;
  animation-delay: -120s;
}

html[data-age-mode='teen'] .sun,
html[data-age-mode='teen'] .cloud {
  opacity: 0;
}

.aurora {
  position: absolute;
  width: 72vmax;
  height: 72vmax;
  border-radius: 50%;
  filter: blur(50px);
  opacity: 0;
  transition: opacity 0.9s var(--ease);
}

.aurora.a {
  top: -30vmax;
  left: -18vmax;
  background: radial-gradient(circle, rgba(108, 77, 246, 0.55), transparent 60%);
}

.aurora.b {
  right: -24vmax;
  bottom: -34vmax;
  background: radial-gradient(circle, rgba(227, 184, 255, 0.32), transparent 60%);
}

html[data-age-mode='teen'] .aurora {
  opacity: 1;
}

/* 星空：每层是一个 2px 的点，靠 box-shadow 复制出满屏；闪烁画在 ::before 上，
   元素自己的 opacity 留给“切主题时淡入淡出”，两者互不打架 */
.stars {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 2px;
  opacity: 0;
  transition: opacity 0.9s var(--ease);
}

.stars::before {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: #fff;
  box-shadow: inherit;
  animation: twinkle ease-in-out infinite;
}

html[data-age-mode='teen'] .stars {
  opacity: 1;
}

.s1::before {
  box-shadow:
    45.3vw 55.3vh 0 0 rgba(255, 255, 255, 0.7),
    91.6vw 46.2vh 0 0 rgba(255, 255, 255, 0.7),
    50.8vw 58vh 0 0 rgba(255, 255, 255, 0.7),
    19.1vw 50.7vh 0 0 rgba(255, 255, 255, 0.7),
    62.7vw 77.9vh 0 0 rgba(255, 255, 255, 0.7),
    10.2vw 30.4vh 0 0 rgba(255, 255, 255, 0.7),
    9.9vw 79.5vh 0 0 rgba(255, 255, 255, 0.7),
    69vw 5.1vh 0 0 rgba(255, 255, 255, 0.7),
    97.3vw 94.6vh 0 0 rgba(255, 255, 255, 0.7),
    65.1vw 60.7vh 0 0 rgba(255, 255, 255, 0.7),
    16.4vw 2.5vh 0 0 rgba(255, 255, 255, 0.7),
    52.8vw 6.8vh 0 0 rgba(255, 255, 255, 0.7),
    19.6vw 24.5vh 0 0 rgba(255, 255, 255, 0.7),
    3.9vw 46vh 0 0 rgba(255, 255, 255, 0.7),
    44.2vw 82.7vh 0 0 rgba(255, 255, 255, 0.7),
    51.9vw 63.1vh 0 0 rgba(255, 255, 255, 0.7),
    50vw 65.3vh 0 0 rgba(255, 255, 255, 0.7),
    45.8vw 28vh 0 0 rgba(255, 255, 255, 0.7),
    98.8vw 97.6vh 0 0 rgba(255, 255, 255, 0.7),
    83.3vw 69.7vh 0 0 rgba(255, 255, 255, 0.7),
    31.9vw 23.3vh 0 0 rgba(255, 255, 255, 0.7),
    29.3vw 7.8vh 0 0 rgba(255, 255, 255, 0.7),
    76.1vw 39.8vh 0 0 rgba(255, 255, 255, 0.7),
    84vw 38.5vh 0 0 rgba(255, 255, 255, 0.7),
    94.9vw 83.2vh 0 0 rgba(255, 255, 255, 0.7),
    1.1vw 21.3vh 0 0 rgba(255, 255, 255, 0.7);
  animation-duration: 5s;
}

.s2::before {
  box-shadow:
    90.2vw 46.6vh 0 0.7px rgba(255, 255, 255, 0.9),
    97.1vw 39.6vh 0 0.7px rgba(255, 255, 255, 0.9),
    8.2vw 62.1vh 0 0.7px rgba(255, 255, 255, 0.9),
    77.3vw 27.2vh 0 0.7px rgba(255, 255, 255, 0.9),
    9.5vw 33.3vh 0 0.7px rgba(255, 255, 255, 0.9),
    95.5vw 74.5vh 0 0.7px rgba(255, 255, 255, 0.9),
    12.6vw 24.9vh 0 0.7px rgba(255, 255, 255, 0.9),
    10.9vw 6.8vh 0 0.7px rgba(255, 255, 255, 0.9),
    79.1vw 18.2vh 0 0.7px rgba(255, 255, 255, 0.9),
    55.8vw 44.4vh 0 0.7px rgba(255, 255, 255, 0.9),
    19.7vw 72vh 0 0.7px rgba(255, 255, 255, 0.9),
    13.8vw 63.4vh 0 0.7px rgba(255, 255, 255, 0.9),
    12.4vw 41.8vh 0 0.7px rgba(255, 255, 255, 0.9),
    21.9vw 27.2vh 0 0.7px rgba(255, 255, 255, 0.9);
  animation-duration: 3.6s;
  animation-delay: -1.2s;
}

.s3::before {
  box-shadow:
    96.2vw 78.9vh 0 1.5px #fff,
    30.8vw 86.8vh 0 1.5px #fff,
    21.6vw 39.2vh 0 1.5px #fff,
    84.7vw 63.3vh 0 1.5px #fff,
    10.8vw 97vh 0 1.5px #fff,
    21.9vw 26.1vh 0 1.5px #fff,
    76.7vw 32.9vh 0 1.5px #fff,
    30vw 8.1vh 0 1.5px #fff;
  animation-duration: 4.4s;
  animation-delay: -2.4s;
}

.page-enter-active {
  transition:
    opacity 0.4s var(--ease),
    transform 0.4s var(--ease);
}

.page-leave-active {
  transition: opacity 0.14s ease;
}

.page-enter-from {
  opacity: 0;
  transform: translateY(12px);
}

.page-leave-to {
  opacity: 0;
}

@keyframes drift {
  from {
    translate: -320px 0;
  }
  to {
    translate: 110vw 0;
  }
}

@keyframes twinkle {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.4;
  }
}
</style>
