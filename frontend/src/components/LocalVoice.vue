<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { draftText } from '@/lib/drafts';
import { busy, conversation } from '@/stores/chat';
const props=defineProps({ text:String });
const available=ref(false), active=ref(false), error=ref('');
const speech=window.speechSynthesis;
const Recognition=window.SpeechRecognition;
let voice, listener, utterance;
function voices(){
  voice=speech?.getVoices().find(v=>v.localService && /^zh[-_]CN/i.test(v.lang));
  available.value=!!voice;
}
function stop(){
  if(utterance){speech.cancel();utterance=null;}
  const old=listener;
  listener=null;
  old?.abort();
  active.value=false;
}
function fail(){
  stop();
  error.value='本机语音不可用，请继续使用文字。';
}
function start(){
  error.value='';
  try{
    if(props.text){
      voices();
      if(!voice) return fail();
      utterance=new SpeechSynthesisUtterance(props.text);
      utterance.voice=voice;
      utterance.lang=voice.lang;
      utterance.onend=()=>{active.value=false;utterance=null;};
      utterance.onerror=()=>{if(utterance) fail();};
      active.value=true;
      speech.speak(utterance);
    }else{
      const mic=listener=new Recognition();
      mic.lang='zh-CN';
      mic.processLocally=true;
      if(mic.processLocally!==true) return fail();
      mic.onresult=e=>{
        if(listener!==mic || busy.value || conversation.value.readOnly) return;
        const next=draftText.value+e.results[0][0].transcript;
        if(next.length<=2000) draftText.value=next;
        else error.value='文字超过 2000 字，请缩短后重试。';
      };
      mic.onerror=()=>{if(listener===mic) fail();};
      mic.onend=()=>{if(listener===mic){active.value=false;listener=null;}};
      mic.start();
      active.value=true;
    }
  }catch{fail();}
}
function hide(){if(document.hidden) stop();}
onMounted(async()=>{
  document.addEventListener('visibilitychange',hide);
  if(props.text){
    voices();
    speech?.addEventListener('voiceschanged',voices);
  }else if(Recognition?.available && 'processLocally' in Recognition.prototype){
    try{available.value=await Recognition.available({langs:['zh-CN'],processLocally:true})==='available';}
    catch{available.value=false;}
  }
});
watch([()=>conversation.value.id,busy],stop);
onBeforeUnmount(()=>{
  stop();
  document.removeEventListener('visibilitychange',hide);
  speech?.removeEventListener('voiceschanged',voices);
});
</script>
<template>
  <span v-if="available" class="voice">
    <button type="button" :disabled="busy || (!text && conversation.readOnly)" @click="active ? (text ? stop() : listener?.stop()) : start()">
      {{ active ? '停止' : text ? '本机朗读' : '听写' }}
    </button>
    <button v-if="!text && active" type="button" @click="stop">取消</button>
    <small v-if="error" role="alert">{{ error }}</small>
  </span>
</template>
<style scoped>
.voice{font-size:13px;display:inline-flex;gap:6px;flex-wrap:wrap;align-items:center}
button{color:inherit;background:var(--surface);border-radius:12px;min-height:38px;white-space:nowrap;padding:6px}
</style>
