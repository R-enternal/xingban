<script setup>
import { computed, ref, watch } from 'vue';
import { courses, courseLink } from '@/lib/courses';
import { request } from '@/lib/api';
import { useRouter } from 'vue-router';
import AppIcon from '@/components/AppIcon.vue';
import StarBuddy from '@/components/StarBuddy.vue';
import { account } from '@/lib/context';
import { MODES } from '@/lib/modes';
import { AGE_LABELS, productName } from '@/stores/account';

const router = useRouter();
function openFamily(){ window.dispatchEvent(new Event('family-open')); }
const ageMode = computed(() => account.value?.age_mode);
const tracks=ref({});
watch([ageMode,()=>account.value?.draft_scope],async ([mode],_,cleanup)=>{
  tracks.value={};
  if(!mode)return;
  let active=true;
  cleanup(()=>{active=false;});
  try{
    const data=await request('/api/local/practice/overview');
    if(active)tracks.value=data.courses;
  }catch{ /* Still offer the course catalog if recent progress is unavailable. */ }
},{immediate:true});

const features = [
  {
    icon: 'book',
    tone: 'coral',
    title: '启发式引导',
    text: '讲清答案和思路，引导你独立思考',
    sample: '你先想想：如果每份一样大，该怎么分？',
  },
  {
    icon: 'heart',
    tone: 'lilac',
    title: '情绪陪伴',
    text: '考砸了、有压力，都可以说给我听',
    sample: '听起来你有点难过，想说说发生了什么吗？',
  },
  {
    icon: 'sparkles',
    tone: 'sky',
    title: '年龄自适应',
    text: '儿童与青少年模式，表达方式各不相同',
    sample: '',
  },
];

function enter() {
  void router.push(ageMode.value ? '/chat' : '/mode');
}
</script>

<template>
  <main class="home">
    <header class="top">
      <div class="brand"><StarBuddy :size="42" /><span>{{ productName }}</span></div>
      <button class="mode-link" type="button" @click="openFamily">家庭档案</button>
      <router-link v-if="ageMode" class="mode-link" to="/mode">
        <AppIcon :name="ageMode === 'child' ? 'sun' : 'moon-star'" :size="16" />
        当前为 {{ AGE_LABELS[ageMode] }} · 更改
      </router-link>
    </header>

    <section class="hero">
      <div class="copy">
        <p class="eyebrow">面向 6–18 岁的 AI 学习陪伴助手</p>
        <h1>学习路上，<br />有一颗星陪着你</h1>
        <p class="lead">遇到不会的题，{{ productName }}陪你理解思路，需要时给出答案；心里有事，也可以说给它听。</p>
        <button class="btn btn-primary btn-lg cta" type="button" @click="enter">
          {{ ageMode ? '进入对话' : '开始对话' }}
          <AppIcon name="arrow-right" :size="20" />
        </button>
        <router-link v-if="ageMode" class="btn btn-outline" to="/practice"><AppIcon name="calculator" :size="18" /> 数学与英语练习</router-link>
        <p class="privacy"><AppIcon name="lock" :size="15" />生日和记录保存在本机。云端模式会向模型服务发送对话和相关学习记忆，联网搜索会向搜索服务发送关键词。</p>
      </div>

      <div class="stage" aria-hidden="true">
        <div class="halo" />
        <StarBuddy :size="300" mood="happy" float class="hero-buddy" />
        <p class="bubble ask"><span class="who">你</span>二分之一表示什么？</p>
        <p class="bubble say">
          <span class="who">{{ productName }}</span>想象把一张纸平均分成两份，每份一样大。如果每份大小不同，还能这样表示吗？
        </p>
        <span class="chip c1"><AppIcon name="book" :size="16" />讲故事</span>
        <span class="chip c2"><AppIcon name="calculator" :size="16" />讲题</span>
        <span class="chip c3"><AppIcon name="heart" :size="16" />聊心情</span>
      </div>
    </section>

    <section class="section">
      <template v-if="ageMode">
        <h2>今天想练什么？</h2>
        <div class="subjects">
          <article v-for="(course,id) in courses" :key="id">
            <router-link :to="courseLink(id)">
              <small>{{course.subject}} · {{tracks[id]?.due?'今天复习':tracks[id]?.task && !tracks[id].task.done?'继续上次':'试一道题'}} ↗</small>
              <h3>{{course.name}}</h3>
              <p>{{tracks[id]?'独立做对 '+tracks[id].independent+' 道':course.intro}}</p>
            </router-link>
            <router-link v-if="tracks[id]?.mistakes.length" class="btn btn-ghost" :to="{path:'/practice',query:{course:id,review:'mistakes'}}">回顾错题 · {{tracks[id].mistakes.length}}</router-link>
          </article>
        </div>
        <router-link class="btn btn-outline" to="/chat">问新题</router-link>
        <router-link class="btn btn-ghost" to="/chat?topic=mood">聊聊心情</router-link>
      </template>
      <h2>{{ productName }}能陪你做什么</h2>
      <ul class="features">
        <li v-for="feature in features" :key="feature.icon" :class="feature.tone">
          <span class="tile"><AppIcon :name="feature.icon" :size="26" /></span>
          <h3>{{ feature.title }}</h3>
          <p>{{ feature.text }}</p>
          <blockquote v-if="feature.sample">{{ feature.sample }}</blockquote>
          <span v-else class="modes">
            <span class="mode-pill"><AppIcon name="sun" :size="14" />儿童模式</span>
            <span class="mode-pill"><AppIcon name="moon-star" :size="14" />青少年模式</span>
          </span>
        </li>
      </ul>
    </section>

    <section class="section">
      <h2>白天与夜晚，同一个{{ productName }}</h2>
      <p class="section-lead">模式由出生日期决定。不同年龄段的表达方式、解释深度和安全规则都不一样。</p>
      <div class="worlds">
        <article v-for="mode in MODES" :key="mode.key" class="world" :class="mode.key">
          <div class="preview"><StarBuddy :size="80" :mood="mode.key === 'child' ? 'happy' : 'idle'" /></div>
          <div class="info">
            <h3>{{ mode.name }}</h3>
            <span class="range">{{ mode.range }}</span>
            <span class="points" role="list">
              <span v-for="point in mode.points" :key="point" role="listitem"><AppIcon name="check" :size="14" />{{ point }}</span>
            </span>
          </div>
        </article>
      </div>
      <button v-if="!ageMode" class="btn btn-outline" type="button" @click="enter">设置出生日期<AppIcon name="arrow-right" :size="18" /></button>
    </section>

    <footer class="foot"><AppIcon name="lock" :size="14" />生日和记录保存在本机。云端模式会向模型服务发送对话和相关学习记忆，联网搜索会向搜索服务发送关键词。</footer>
  </main>
</template>

<style scoped>
.subjects{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:14px;margin:24px auto;text-align:left}
.subjects article{border-radius:24px;background:var(--surface);padding:20px;border:1px solid var(--border-strong)}
.subjects a{color:inherit;text-decoration:none;display:block}
.subjects small{letter-spacing:.08em}
.subjects h3{margin:10px 0}
.subjects + a{margin:0 0 36px}
@media(max-width:550px){.top{flex-wrap:wrap;height:auto!important;padding:12px 0}.top .mode-link{font-size:12px;padding:6px}}
.coral {
  --tone: var(--coral);
  --tone-soft: var(--coral-soft);
  --tone-ink: var(--coral-ink);
}

.lilac {
  --tone: var(--lilac);
  --tone-soft: var(--lilac-soft);
  --tone-ink: var(--lilac-ink);
}

.sky {
  --tone: var(--sky);
  --tone-soft: var(--sky-soft);
  --tone-ink: var(--sky-ink);
}

.home {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  padding: 0 clamp(16px, 4vw, 48px);
  overflow-x: clip;
}

.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: min(100%, 1160px);
  height: 88px;
  margin: 0 auto;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 21px;
  font-weight: 800;
  letter-spacing: 0.02em;
}

.mode-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: var(--control);
  padding: 0 18px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--glass);
  backdrop-filter: blur(12px);
  font-size: var(--fs-small);
  font-weight: 600;
  color: var(--text-2);
  transition:
    box-shadow 0.15s var(--ease),
    color 0.15s var(--ease);
}

.mode-link:hover {
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.hero {
  flex: 1;
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  align-items: center;
  gap: 16px;
  width: min(100%, 1160px);
  margin: 0 auto;
  padding: 8px 0 48px;
}

.copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  padding: 6px 16px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--glass);
  backdrop-filter: blur(12px);
  font-size: var(--fs-small);
  font-weight: 600;
  color: var(--text-2);
}

h1 {
  margin-top: 22px;
  font-size: clamp(38px, 5.4vw, 66px);
  font-weight: 800;
  line-height: 1.14;
  letter-spacing: 0.01em;
}

.lead {
  max-width: 28em;
  margin-top: 20px;
  font-size: var(--fs-body);
  line-height: 1.75;
  color: var(--text-2);
}

.cta {
  margin-top: 30px;
}

.privacy {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 14px;
  font-size: var(--fs-small);
  color: var(--text-3);
}

/* 右侧场景：小星星在中间，周围飘着一句提问、一句回答和三个场景标签 */
.stage {
  position: relative;
  justify-self: center;
  width: min(100%, 500px);
  aspect-ratio: 10 / 9;
}

.halo {
  position: absolute;
  inset: 2%;
  border-radius: 50%;
  background: radial-gradient(circle, var(--halo), transparent 64%);
  --halo: rgba(255, 255, 255, 0.9);
}

html[data-age-mode='teen'] .halo {
  --halo: rgba(160, 120, 255, 0.5);
}

.hero-buddy {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
}

.bubble {
  position: absolute;
  padding: 10px 16px;
  border-radius: 18px;
  font-size: var(--fs-small);
  font-weight: 600;
  line-height: 1.5;
  box-shadow: var(--shadow-md);
  animation: float 5.2s ease-in-out infinite;
}

.ask {
  top: 3%;
  left: 0;
  max-width: 52%;
  border-bottom-right-radius: 6px;
  background: var(--user-bubble);
  color: var(--user-ink);
}

.say {
  right: 0;
  bottom: 0;
  width: min(66%, 300px);
  border: 1px solid var(--border);
  border-top-left-radius: 6px;
  background: var(--surface);
  color: var(--text);
  font-weight: 500;
  animation-delay: -2.6s;
}

.who {
  display: block;
  margin-bottom: 2px;
  font-size: 12px;
  font-weight: 700;
  opacity: 0.65;
}

.chip {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--glass);
  backdrop-filter: blur(12px);
  font-size: var(--fs-small);
  font-weight: 700;
  box-shadow: var(--shadow-sm);
  animation: float 4.6s ease-in-out infinite;
}

.c1 {
  left: 0;
  bottom: 20%;
}

.c2 {
  top: 14%;
  right: 2%;
  animation-delay: -1.6s;
}

.c3 {
  top: 20%;
  left: 16%;
  animation-delay: -3s;
}

.section {
  width: min(100%, 1160px);
  margin: 0 auto;
  padding: 32px 0 56px;
}

.section h2 {
  font-size: clamp(24px, 3vw, 34px);
  font-weight: 800;
  line-height: 1.3;
}

.section-lead {
  max-width: 36em;
  margin-top: 10px;
  color: var(--text-2);
}

.features {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 26px;
}

.features li {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 28px 24px 24px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--canvas);
  backdrop-filter: blur(18px);
  box-shadow: var(--shadow-sm);
}

.tile {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  margin-bottom: 6px;
  border-radius: 18px;
  background: var(--tone);
  color: var(--on-tone);
}

.features h3 {
  font-size: 21px;
  font-weight: 800;
  line-height: 1.3;
}

.features p {
  font-size: var(--fs-small);
  line-height: 1.6;
  color: var(--text-2);
}

.features blockquote {
  margin: 6px 0 0;
  padding: 10px 14px;
  border-left: 3px solid var(--tone);
  border-radius: 0 14px 14px 0;
  background: var(--tone-soft);
  color: var(--tone-ink);
  font-size: var(--fs-small);
  line-height: 1.5;
}

.modes {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
}

.mode-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  background: var(--tone-soft);
  color: var(--tone-ink);
  font-size: var(--fs-small);
  font-weight: 600;
}

.worlds {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin: 26px 0;
}

.world {
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--canvas);
  backdrop-filter: blur(18px);
  box-shadow: var(--shadow-sm);
}

.preview {
  display: grid;
  place-items: center;
  height: 140px;
}

.world.child .preview {
  background: linear-gradient(180deg, #9fd3ff, #e6f4ff);
}

.world.teen .preview {
  background: linear-gradient(180deg, #0a0d24, #261c5a);
  --buddy-halo: 1;
  --spark: #e9deff;
}

.info {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 18px 22px 22px;
}

.info h3 {
  font-size: 21px;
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
  gap: 6px;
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

.foot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 0 32px;
  font-size: var(--fs-small);
  color: var(--text-3);
}

@media (max-width: 920px) {
  .hero {
    grid-template-columns: 1fr;
    gap: 0;
    padding-bottom: 32px;
  }

  .stage {
    order: -1;
    width: min(100%, 380px);
  }

  .hero-buddy {
    transform: translate(-50%, -50%) scale(0.78);
  }

  .features,
  .worlds {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .top {
    height: 72px;
  }

  .brand {
    font-size: 18px;
  }

  .chip {
    display: none;
  }

  .copy {
    align-items: center;
    text-align: center;
  }
}
</style>
