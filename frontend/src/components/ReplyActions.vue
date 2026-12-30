<script setup>
import {ref, watch} from 'vue';
import {busy, conversation, sendMessage, sessionPath} from '@/stores/chat';
import {request} from '@/lib/api';

const props = defineProps({runId:String, feedback:String, last:Boolean});
const loading = ref(false);
const notice = ref('');
const prompt = ref('');
const vote = ref(null);
watch(() => props.feedback, v => {vote.value=v;}, {immediate:true});
async function rate(value) {
  if (loading.value || busy.value) return;
  loading.value=true;
  const session = conversation.value;
  try {
    const data = await request(`${sessionPath(session.id)}/feedback/${encodeURIComponent(props.runId)}`,
      {method:'PUT', body:{value:vote.value===value ? null : value}});
    vote.value=data.feedback;
    const message=session.messages.find(m => m.run_id===props.runId);
    if (message) message.feedback=vote.value;
    notice.value=vote.value ? '已记录，再点一次可撤销' : '已撤销';
  } catch(e) {notice.value=e.message;}
  finally {loading.value=false;}
}
function explain() {
  const followup = prompt.value;
  prompt.value='';
  sendMessage({followup});
}
</script>
<template>
  <div v-if="!conversation.readOnly" class="reply-actions">
    <template v-if="runId">
      <button v-for="(label,value) in {helpful:'有帮助',incorrect:'回答有误'}" :key="value"
              :disabled="loading || busy" :aria-pressed="vote===value" @click="rate(value)">{{label}}</button>
    </template>
    <template v-if="last">
      <button :disabled="busy" @click="prompt='我没听懂，请从第一步开始，用短句一次只讲一步。'">没听懂</button>
      <button :disabled="busy" @click="prompt='请换种方式讲，用一个和刚才不同的具体例子解释。'">换种方式讲</button>
    </template>
    <small v-if="notice" role="status">{{notice}}</small>
    <div v-if="prompt && last" class="ask">
      <span>将发送「{{prompt}}」</span>
      <button :disabled="busy" @click="explain">确认追问</button><button @click="prompt=''">取消</button>
    </div>
  </div>
</template>
<style scoped>
.reply-actions {display:flex;gap:2px;flex-wrap:wrap;margin-top:6px;align-items:center;font-size:var(--fs-tiny);color:var(--text-2);}
button {padding:5px 9px;min-height:36px;background:none;border:none;border-radius:12px;}
button:hover,button[aria-pressed=true],.ask {background:var(--lilac-soft);color:var(--lilac-ink);}
.ask,small {width:100%;padding:6px 10px;}
.ask {border-radius:16px;}
.ask button {font-weight:bold;}
</style>
