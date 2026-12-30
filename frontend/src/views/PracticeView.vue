<script setup>
import { computed, ref, watch, nextTick } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { courses, courseLink } from '@/lib/courses';
import { account } from '@/lib/context';
import { request } from '@/lib/api';
import StarBuddy from '@/components/StarBuddy.vue';
import AppIcon from '@/components/AppIcon.vue';

const router = useRouter();
const route = useRoute();
const course = computed(() => Object.hasOwn(courses, route.query.course) ? route.query.course : 'fractions');
const info = computed(() => courses[course.value]);
const progress = ref(null);
const temporary = ref(null);
const busy = ref(false);
const error = ref('');
const answer = ref('');
const numerator = ref('');
const step = computed(() => (task.value?.converted?.length || 0) * 2);
const confirming = ref(false);
const paused = ref(false);
const pending = ref(null);
const task = computed(() => progress.value?.task);
const numbers = computed(() => task.value?.numbers);
const phase = computed(() => {
  const p = progress.value;
  if (!p) return '准备开始';
  if (p.due) return '今天来复习';
  if (p.reviewed) return '复习通过';
  if (p.streak >= 2) return '初步掌握';
  return p.streak ? '再独立做对一道' : '练习中';
});

function leave() {
  if (window.history.state?.back?.startsWith('/chat')) router.back();
  else router.replace('/chat');
}
async function run(method = 'GET', body) {
  if (busy.value) return;
  const scope = account.value?.draft_scope, track=course.value;
  busy.value = true;
  error.value = '';
  try {
    const data = await request('/api/local/practice?course='+course.value, { method, body });
    if(track!==course.value || scope!==account.value?.draft_scope) return;
    progress.value = data.progress;
    if(method==='GET' && route.query.review==='mistakes'){
      await nextTick();
      document.querySelector('.errors')?.scrollIntoView({block:'center'});
    }
    if (!temporary.value || method !== 'POST') paused.value = Boolean(data.paused);
    numerator.value = '';
    if (!['hint','convert','remove'].includes(body?.action)) answer.value = '';
    if (method !== 'POST') temporary.value = null;
    confirming.value = false;
    pending.value = null;
  } catch (e) {
    error.value = e.message;
    if (e.status) pending.value = null;
  } finally {
    busy.value = false;
    if(account.value?.age_mode && (track!==course.value || scope!==account.value?.draft_scope)) run();
  }
}
function act(action, index) {
  if (busy.value) return;
  const body = { action, index, temporary: temporary.value, version: progress.value?.version ?? null,
    source: typeof route.query.source === 'string' ? route.query.source : undefined,
    answer: action === 'answer' ? answer.value.trim() : action === 'convert' ? numerator.value.trim() : '' };
  const fingerprint = JSON.stringify(body);
  if (pending.value?.fingerprint !== fingerprint) pending.value = { fingerprint, id: crypto.randomUUID() };
  return run('POST', { ...body, request_id: pending.value.id });
}
function start(once) {
  if (busy.value) return;
  temporary.value = once ? crypto.randomUUID() : null;
  progress.value = null;
  act('next');
}
watch([() => account.value?.draft_scope, course], ([scope]) => {
  progress.value = null;
  temporary.value = null;
  paused.value = false;
  answer.value = '';
  confirming.value = false;
  pending.value=null;
  if (!scope) return;
  if (!account.value.age_mode) router.replace('/mode');
  else run();
}, { immediate:true });
</script>

<template>
  <main class="studio">
    <header>
      <button type="button" class="btn btn-ghost" @click="leave">← 返回聊天</button>
      <span><AppIcon name="lock" :size="15"/> {{ temporary ? '仅这次练习' : '本机判题' }}</span>
    </header>
    <div class="intro">
      <div><p class="kicker">{{info.subject}}练习室　/　{{info.short}}</p><h1>{{info.name}}</h1></div>
      <StarBuddy :size="90" :mood="task?.done ? 'happy' : 'idle'" />
    </div>
    <nav aria-label="切换课程"><button v-for="(item,id) in courses" :key="id" :aria-pressed="course===id"
      :disabled="busy" @click="course !== id && router.replace(courseLink(id))">{{item.short}}</button></nav>
    <p v-if="error" role="alert" class="notice error">{{ error }} <button class="btn btn-ghost" @click="run()">重新载入</button></p>
    <div v-if="account?.age_mode" class="workspace" :aria-busy="busy">
      <section class="paper">
        <template v-if="task">
          <div class="row"><b class="badge">{{ task.repeated ? '再练一次' : progress.due ? '复习题' : '自己试一道' }}</b>
            <button class="quiet" :disabled="busy" @click="act('next')">{{ task.done ? '再来一道' : '换一道' }} ↗</button>
          </div>
          <button v-if="progress.due && task.done" class="btn btn-primary wide" :disabled="busy" @click="act('next')">开始今天的复习</button>
          <div v-if="task.prompt" class="exercise">
            <p>{{ {equations:'求 x 的值',grammar:'用括号中动词的正确形式填空',words:'写出对应的英文单词'}[course] }}</p>
            <strong>{{task.prompt}}</strong>
            <p v-for="tip in task.tips" :key="tip" class="tip">{{tip}}</p>
          </div>
          <template v-else>
          <div class="sum" :aria-label="numbers[0]+'/'+numbers[1]+' 加 '+numbers[2]+'/'+numbers[3]">
            <span class="frac violet"><b>{{ numbers[0] }}</b>{{ numbers[1] }}</span> +
            <span class="frac green"><b>{{ numbers[2] }}</b>{{ numbers[3] }}</span> =
            <span class="unknown">{{ task.solution || '?' }}</span>
          </div>
          <div class="drawing">
            <div v-for="i in [0,2]" :key="i" class="strip" :class="i ? 'green' : 'violet'">
              <div class="bar" aria-hidden="true">
                <i v-for="n in (task.grid || numbers[i+1])" :key="n"
                   :class="{ filled: n * numbers[i+1] <= numbers[i] * (task.grid || numbers[i+1]) }"/>
              </div>
              <strong>{{ numbers[i] }}/{{ numbers[i+1] }}</strong>
            </div>
            <p v-if="task.left">通分后是 {{ task.left }}/{{ task.grid }} 和 {{ task.right }}/{{ task.grid }}，再把分子相加。</p>
            <p v-else-if="task.grid">两条纸带各分成 {{ task.grid }} 格。数一数，两种颜色分别涂了几格？</p>
            <p v-else>纸带一样长。怎样把每一格也变得一样大？</p>
            <template v-if="task.hints===1 && !task.done">
              <p v-if="task.converted?.length" class="known">
                <span v-for="(n,k) in task.converted" :key="k">{{ numbers[2*k] }}/{{ numbers[2*k+1] }} = {{n}}/{{task.grid}}</span>
              </p>
              <form v-if="step<4" class="convert" @submit.prevent="act('convert')">
                <label for="count">{{numbers[step]}}/{{numbers[step+1]}} = </label>
                <input id="count" v-model="numerator" :disabled="busy" inputmode="numeric" maxlength="3" aria-label="涂色的格数" placeholder="?"/>
                <span>/ {{task.grid}}</span>
                <button class="btn btn-outline" :disabled="busy || !numerator.trim()">核对</button>
              </form>
              <p role="status">{{task.coaching}}</p>
            </template>
          </div>
          </template>
          <p v-if="task.feedback" class="feedback" :class="{correct: task.done}" role="status">{{ task.feedback }}
            <span v-if="task.done">{{ {assisted:'这次有提示或订正，下题试试独立完成。', independent:'你独立做对了一道新题！',retry:'复练成功，来道新题吧。'}[task.result] }}</span>
          </p>
          <form v-if="!task.done" @submit.prevent="act('answer')">
            <input v-model="answer" maxlength="24" aria-label="我的答案" :placeholder="info.label" autocomplete="off" spellcheck="false" :disabled="busy"/>
            <button type="submit" class="btn btn-primary" :disabled="busy || !answer.trim()">提交答案</button>
          </form>
          <button v-if="task.done" class="btn btn-primary wide" :disabled="busy" @click="act('next')">再试一道新题 →</button>
          <button v-else-if="task.hints < 2" class="btn btn-ghost wide" :disabled="busy" @click="act('hint')">
            <AppIcon name="lightbulb" :size="18"/>{{ task.hints ? (task.prompt ? '再给点提示' : '看看怎样通分') : '给我一个提示' }}
          </button>
        </template>
        <template v-else-if="!busy">
          <h2>{{info.intro}}</h2>
          <div v-if="course==='fractions'" class="example" aria-hidden="true"><i v-for="n in 12" :key="n" :class="{first:n<=8, last:n>8 && n<12}"/></div>
          <p class="example-copy">{{info.example}}</p>
          <button v-if="paused" class="btn btn-primary wide" @click="run('PUT',{paused:false})">恢复保存，继续上次练习</button>
          <button v-else class="btn btn-primary wide" @click="start(false)">保存进度，开始练习 →</button>
          <button class="btn btn-ghost wide" @click="start(true)">只练这一次</button>
        </template>
        <p v-else>正在准备练习…</p>
      </section>
      <aside>
        <section class="stats">
          <h2>{{ phase }}</h2>
          <div class="steps"><i :class="{on:progress?.streak>0}"/><i :class="{on:progress?.streak>1}"/></div>
          <p v-if="course==='words' && progress?.review">{{ progress.due?'下一题优先复习到期单词。':'下次复习 · '+progress.review }} 复习答对不重复计入新词。</p>
          <p v-else>{{ progress?.due ? '独立试一道新题，看看上次的知识还记得吗？' : progress?.review ? '下次复习 · '+progress.review : '连续两道新题首答正确，不看提示，记为初步掌握。' }}</p>
          <div v-if="progress" class="counts"><div><b>{{ progress.independent }}</b>独立做对</div><div><b>{{ progress.assisted }}</b>提示或订正</div></div>
        </section>
        <section v-if="progress?.mistakes.length" class="errors">
          <h2>我的错题 · {{ progress.mistakes.length }}</h2>
          <div class="row" v-for="(item,i) in progress.mistakes" :key="i">
            <span>{{Array.isArray(item) ? item[0]+'/'+item[1]+' + '+item[2]+'/'+item[3] : item}}</span>
            <button class="quiet" :disabled="busy" @click="act('retry',i)">重练</button>
            <button class="quiet" :disabled="busy" @click="act('remove',i)">移除</button>
          </div>
        </section>
        <p class="note">{{ temporary ? '返回聊天或刷新后，这次练习无法恢复。临时数据仅在本机内存中短暂保留。' : '保存后可在这台设备上继续。练习进度与聊天记忆分开管理。' }}</p>
        <p v-if="paused && !temporary" class="note">进度保存已暂停。选择恢复后才能查看旧记录。</p>
        <template v-if="(progress || paused) && !temporary">
          <button v-if="!paused" class="quiet" :disabled="busy" @click="run('PUT',{paused:true})">暂停保存并隐藏进度</button>
          <button v-if="!confirming" class="quiet" :disabled="busy" @click="confirming=true">清除练习记录</button>
          <div v-else><p>清除本账户所有科目的进度和错题？无法撤销。</p>
            <button class="btn btn-outline" :disabled="busy" @click="run('DELETE')">确认清除</button>
            <button class="btn btn-ghost" @click="confirming=false">取消</button>
          </div>
        </template>
      </aside>
    </div>
  </main>
</template>

<style scoped>
nav {display:flex;gap:6px;padding:5px;background:var(--canvas);border-radius:20px;margin-bottom:18px;width:min(100%,450px);}
nav button {flex:1;border:0;border-radius:16px;background:none;min-height:42px;font-weight:700;font-size:15px;}
nav button[aria-pressed=true] {color:var(--lilac-ink);background:var(--surface);box-shadow:var(--shadow-sm);}
.exercise {text-align:center;padding:24px 0;color:var(--text-2);font-size:var(--fs-small);}
.exercise strong {display:block;padding:22px 0;color:var(--text);font-size:clamp(24px,3vw,32px);line-height:1.5;}
.tip,.example-copy {padding:12px 15px;background:var(--surface-2);border-radius:14px;margin-top:10px;text-align:left;}
.errors span {overflow-wrap:anywhere;}
.studio {width:min(100%,1040px);margin:auto;padding:22px clamp(16px,4vw,44px) 60px;}
header,.intro,.row,.strip,header span,.counts,.sum,form,.steps {display:flex;align-items:center;gap:12px;}
header,.intro,.row {justify-content:space-between;}
header span,.note,.drawing p,.stats p,.counts {font-size:var(--fs-small);color:var(--text-2);}
header span {gap:6px;}
.intro {margin:24px 6px;}
.kicker {font-size:14px;font-weight:700;letter-spacing:2px;color:var(--lilac-ink);}
h1 {font-size:clamp(28px,4vw,40px);line-height:1.35;margin:4px 0;}
h2 {font-size:20px;line-height:1.5;}
.workspace {display:grid;grid-template-columns:minmax(0,1.8fr) minmax(280px,1fr);align-items:start;gap:22px;}
section {border:1px solid var(--border);background:var(--surface);border-radius:28px;box-shadow:var(--shadow-md);padding:24px;}
.paper {padding:clamp(20px,4vw,38px);}
.badge {background:var(--lilac-soft);color:var(--lilac-ink);border-radius:999px;padding:4px 14px;font-size:14px;}
.quiet {background:none;color:var(--text-2);font-size:14px;min-height:44px;padding:4px 8px;border:0;cursor:pointer;}
.quiet:hover {color:var(--lilac-ink);text-decoration:underline;}
.violet {--fill:var(--lilac);color:var(--lilac-ink);}
.green {--fill:var(--mint);color:var(--mint-ink);}
.sum {margin:24px 0 32px;justify-content:center;gap:clamp(12px,2.2vw,26px);font:600 clamp(27px,4vw,38px)/1.35 Georgia,serif;}
.frac {display:grid;text-align:center;min-width:1.4em;}
.frac b {border-bottom:2px solid currentColor;}
.unknown {padding:6px 16px;border-radius:14px;background:var(--accent-soft);color:var(--accent-soft-ink);}
.drawing {background:var(--surface-2);border-radius:18px;padding:20px;}
.convert {gap:8px;margin:12px 0;flex-wrap:wrap;}
.convert input {max-width:68px;min-width:44px;text-align:center;padding:0;}
.convert button {min-height:42px;padding:0 12px;}
.known {display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;font-weight:700;}
.strip {margin-bottom:12px;font-size:15px;font-variant-numeric:tabular-nums;}
.strip strong {width:48px;text-align:right;}
.bar,.example {display:flex;flex:1;gap:2px;height:26px;border-radius:7px;overflow:hidden;}
.bar i,.example i {flex:1;background:var(--border-strong);}
.bar .filled {background:var(--fill);}
.example {margin:30px 0 20px;height:48px;gap:3px;}
.example .first {background:var(--lilac);}
.example .last {background:var(--mint);}
form,.wide,.feedback {margin-top:20px;}
.wide {width:100%;}
input {width:0;flex:1;min-width:0;font:inherit;height:52px;padding:0 14px;border-radius:14px;background:var(--surface);color:var(--text);border:2px solid var(--border-strong);}
input:focus {border-color:var(--lilac);}
.feedback {border-radius:14px;padding:12px 16px;background:var(--accent-soft);color:var(--accent-soft-ink);}
.correct {background:var(--mint-soft);color:var(--mint-ink);}
aside section {margin-bottom:18px;}
.stats {background:linear-gradient(145deg,var(--lilac-soft),transparent),var(--surface);}
.steps {margin:16px 0;gap:6px;}
.steps i {height:8px;flex:1;border-radius:6px;background:var(--border);}
.steps .on {background:var(--lilac);}
.counts {margin-top:15px;padding-top:12px;border-top:1px solid var(--border);}
.counts div {flex:1;}
.counts b {display:block;font-size:26px;color:var(--text);}
.note {margin:10px 8px;}
.errors .row {gap:0;font-size:15px;border-bottom:1px solid var(--border);}
.errors span {flex:1;}
@media(max-width:760px) {
 .studio {padding-top:8px;}
 .workspace {grid-template-columns:100%;gap:16px;}
 .intro {margin:8px 4px;}
 .paper,.stats,.errors {padding:18px;border-radius:22px;}
 .sum {margin:14px 0 22px;}
 .drawing {padding:14px;}
 .strip {gap:4px;}
 input {font-size:16px;padding:0 9px;}
 form {gap:8px;}
 .btn {padding-inline:14px;}
}
</style>
