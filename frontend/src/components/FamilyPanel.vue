<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { request } from '@/lib/api';
import { account } from '@/lib/context';
import { forgetDrafts } from '@/lib/drafts';
import { courses } from '@/lib/courses';

const props = defineProps({ state: Object });
const emit = defineEmits(['close']);
const box=ref(), alias=ref(''), student=ref(''), pin=ref(''), claim=ref(false);
const person=ref(props.state.active || props.state.members[0]?.member || '');
const adding=ref(!person.value), pending=ref(false), error=ref(''), report=ref(null);
const cloud=ref(props.state.cloud), search=ref(props.state.search), days=ref(30);
const selected=computed(()=>props.state.members.find(m=>m.member===person.value));
const unlocked=computed(()=>person.value && props.state.active===person.value);
watch([person,adding],()=>{report.value=null; pin.value=''; error.value=''; student.value='';});
onMounted(()=>box.value.showModal());
function close(){ if(!pending.value && (!props.state.enrolled || props.state.active)) emit('close'); }
function download(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(report.value,null,2)],{type:'application/json'}));
  const a=document.createElement('a'); a.href=url; a.download='学习汇总.json'; a.click(); URL.revokeObjectURL(url);
}
async function act(action){
  if(pending.value) return;
  if(action==='remove' && !confirm('永久删除「'+selected.value.alias+'」的全部会话、练习和记忆？无法撤销。')) return;
  if(action==='expire' && days.value && !confirm('到期后将永久删除整个档案和其中的所有记录，是否继续？')) return;
  error.value=''; pending.value=true;
  try{
    const create=action==='add';
    const body=create?{alias:alias.value,student:student.value,guardian:pin.value,claim:claim.value}:
      {action,member:person.value,pin:action==='unlock'?student.value:pin.value,
       cloud:cloud.value,search:search.value,days:days.value};
    const result=await request('/api/local/family'+(create?'/member':''),{method:'POST',body});
    if(action==='report'){report.value=result.report;return;}
    forgetDrafts();
    localStorage.setItem('xingban.profile.change',crypto.randomUUID());
    location.replace(location.pathname+'#/home');
    location.reload();
  }catch(e){error.value=e.message;}
  finally{pin.value=''; student.value='';pending.value=false;}
}
</script>

<template>
  <dialog ref="box" aria-labelledby="family-title" @cancel.prevent="close">
    <header><h2 id="family-title">家庭档案</h2><button v-if="!state.enrolled || state.active" @click="close">关闭</button></header>
    <p>共用电脑时，每个人使用自己的口令。离开前请锁定。昵称对本机其他使用者可见，请勿填写真名。</p>
    <fieldset :disabled="pending">
      <div v-if="state.enrolled" class="row">
        <button v-for="m in state.members" :key="m.member" :aria-pressed="!adding && person===m.member"
          @click="adding=false; person=m.member">{{ m.alias }}{{ state.active===m.member?' · 当前':'' }}</button>
        <button @click="adding=true">＋ 新学生</button>
        <button v-if="state.active" @click="act('lock')">立即锁定</button>
      </div>
      <template v-if="adding">
        <p>聊天、生日、学习记忆与练习保存在本机，默认保留至删除。可设到期日。数据库未加密，口令只隔离应用内访问。清除浏览器数据或遗忘口令可能无法找回。</p>
        <label v-if="!state.enrolled"><input v-model="claim" type="checkbox">确认将当前账户全部记录归给下方学生，并启用家庭模式</label>
        <label>学生昵称<input v-model.trim="alias" maxlength="12" placeholder="例如 小星"></label>
      </template>
      <template v-else>
        <p>{{ selected?.expires ? selected.expires+' 起清除整个档案' : '本机保存至主动删除' }}</p>
      </template>
      <label v-if="adding || !unlocked">学生口令<input v-model="student" type="password" inputmode="numeric" maxlength="12" placeholder="6–12 位数字" autocomplete="off" @keyup.enter="!adding && act('unlock')"></label>
      <button v-if="!adding && !unlocked" class="primary" @click="act('unlock')">解锁这个档案</button>
      <details :open="adding">
        <summary>监护人管理</summary>
        <label>{{ state.enrolled?'监护人口令':'设置监护人口令' }}<input v-model="pin" type="password" inputmode="numeric" maxlength="12" placeholder="6–12 位数字，与学生口令不同" autocomplete="off"></label>
        <button v-if="adding" class="primary" :disabled="(!state.enrolled && (!claim || !account)) || !alias" @click="act('add')">创建档案</button>
        <template v-else>
          <template v-if="unlocked">
            <p>授权最多一小时，仅本次解锁有效。取消勾选再保存即可撤回，已发送的内容无法撤回。</p>
            <label v-if="state.provider"><input type="checkbox" v-model="cloud">允许向 {{ state.provider }} 发送消息、相关上下文与启用的学习记忆来生成和审核回复</label>
            <label v-if="state.engine!=='none'"><input type="checkbox" v-model="search">允许 {{ state.search_host || state.engine }} 接收检索词并访问来源网页</label>
            <button v-if="state.provider || state.engine!=='none'" @click="act('permissions')">保存本次授权</button>
          </template>
          <p>学习汇总只统计保存的作答次数，包含同一道题的再次尝试。</p>
          <button @click="act('report')">查看学习汇总</button>
          <template v-if="report">
            <p v-if="!report.length">暂无作答记录</p>
            <p v-for="r in report" :key="r.day+r.course">{{ r.day }} · {{ courses[r.course]?.name }}<br>
              作答 {{ r.attempts }} 次 · 独立答对 {{ r.independent }} · 辅助答对 {{ r.assisted }} · 重练答对 {{ r.retry }} · 答错 {{ r.wrong }}</p>
            <button @click="download">导出学习汇总</button>
          </template>
          <div class="row"><select v-model="days" aria-label="档案保存期限"><option :value="0">保留至手动删除</option><option v-for="n in [7,30,90]" :key="n" :value="n">{{ n }} 天后删除</option></select>
            <button @click="act('expire')">设置期限</button><button class="danger" @click="act('remove')">删除档案</button></div>
        </template>
      </details>
    </fieldset>
    <p role="alert" class="danger">{{ error }}</p>
  </dialog>
</template>

<style scoped>
dialog{margin:auto;width:min(94vw,510px);max-height:88dvh;padding:24px;border:0;border-radius:25px;background:#fafbff;color:#29365c;line-height:1.55}
dialog::backdrop{background:#0a173780;backdrop-filter:blur(8px)}
header,.row{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
header{justify-content:space-between}fieldset{min-width:0;border:0;padding:0}
p,label,details,.row{display:block;margin:14px 0;font-size:14px;overflow-wrap:anywhere}
.row{display:flex}summary{font-weight:bold;cursor:pointer} details{border-top:1px solid #d7def2;padding-top:14px}
button,select,input:not([type=checkbox]){border:1px solid #cdd7f1;border-radius:13px;background:white;color:#394793;padding:10px 13px;font:inherit}
input:not([type=checkbox]){display:block;width:100%;margin-top:5px}
.primary,button[aria-pressed=true]{background:#484bbb;color:white}button:disabled{opacity:.55}.danger{color:#ac283c}
</style>
