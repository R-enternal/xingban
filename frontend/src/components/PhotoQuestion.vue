<script setup>
import { ref, onBeforeUnmount, watch } from 'vue';
import { draftText } from '@/lib/drafts';
import { busy, conversation, requestComposerFocus } from '@/stores/chat';
import workerPath from 'tesseract.js/dist/worker.min.js?url';
import corePath from 'tesseract.js-core/tesseract-core-lstm.wasm.js?url';

const dialog=ref(null), file=ref(null), canvas=ref(null), box=ref(null);
const working=ref(false), ready=ref(false), status=ref(''), result=ref('');
const formula=ref(false);
let origin, worker, revision=0;
function reset() {
  revision++;
  worker?.terminate();
  worker=null;
  working.value=ready.value=false;
  box.value=origin=null;
  result.value=status.value='';
  if(canvas.value) canvas.value.width=1;
}
watch(()=>conversation.value.id,()=>dialog.value?.close());
onBeforeUnmount(reset);
async function open(e) {
  const image=e.target.files[0];
  e.target.value='';
  if(!image) return;
  reset();
  const current=revision;
  dialog.value.showModal();
  if(image.size>10*1024*1024 || !['image/png','image/jpeg','image/webp'].includes(image.type)){
    status.value='请选择 10 MB 以内的 JPG、PNG 或 WebP 图片。'; return;
  }
  try {
    const bitmap=await createImageBitmap(image);
    if(current!==revision){bitmap.close();return;}
    const c=canvas.value, scale=Math.min(2,2200/Math.max(bitmap.width,bitmap.height));
    c.width=Math.max(1,Math.round(bitmap.width*scale));
    c.height=Math.max(1,Math.round(bitmap.height*scale));
    const ctx=c.getContext('2d');
    ctx.fillStyle='white';
    ctx.fillRect(0,0,c.width,c.height);
    ctx.drawImage(bitmap,0,0,c.width,c.height);
    bitmap.close();
    ready.value=true;
  } catch {status.value='这张图打不开，请换一张或直接打字。';}
}
function point(e){
  const r=canvas.value.getBoundingClientRect();
  return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];
}
function start(e){
  if(working.value)return;
  origin=point(e);
  canvas.value.setPointerCapture(e.pointerId);
  box.value=null;
}
function move(e){
  if(!origin)return;
  const [x,y]=point(e), [u,v]=origin;
  box.value=[Math.min(x,u),Math.min(y,v),Math.abs(x-u),Math.abs(y-v)];
}
function edit(crop) {
  const c=canvas.value, ctx=c.getContext('2d');
  const [x,y,w,h]=box.value.map((n,i)=>Math.round(n*(i%2?c.height:c.width)));
  if(w<4 || h<4){status.value='框选区域太小，请重新框选。';return;}
  if(crop){
    const region=ctx.getImageData(x,y,w,h);
    c.width=w;c.height=h;
    ctx.putImageData(region,0,0);
  }else{
    ctx.fillStyle='#222';
    ctx.fillRect(x,y,w,h);
  }
  result.value=status.value='';
  box.value=null;
}
async function recognize(){
  const current=revision;
  working.value=true;
  result.value='';
  status.value='正在本机识别，请稍候…';
  const timer=setTimeout(()=>{
    if(current!==revision) return;
    revision++;
    worker?.terminate();
    worker=null;
    working.value=false;
    status.value='识别超时，请手动输入或重试。';
  },30000);
  box.value=null;
  try{
    const {createWorker}=await import('tesseract.js');
    if(current!==revision)return;
    const created=await createWorker(formula.value?['eng']:['chi_sim','eng'],1,{workerPath,corePath,
      langPath:import.meta.env.BASE_URL+'ocr',cacheMethod:'none',workerBlobURL:false});
    if(current!==revision){await created.terminate();return;}
    worker=created;
    await worker.setParameters(formula.value?{
      tessedit_pageseg_mode:'7',tessedit_char_whitelist:'0123456789xXyYzZ+-−×÷*/=().<>^ '
    }:{tessedit_pageseg_mode:'6'});
    const input=canvas.value;
    const results=new Map();
    for(const h of formula.value?[input.height,100,170,225,70]:[input.height]){
      if(current!==revision)return;
      const line=document.createElement('canvas');
      line.width=Math.max(1,Math.round(h*input.width/input.height));
      if(line.width>4000)continue;
      line.height=h;
      line.getContext('2d').drawImage(input,0,0,line.width,h);
      const {data}=await worker.recognize(line);
      const key=data.text.replace(/\s/g,'');
      if(!key)continue;
      const item=results.get(key)||{text:data.text,score:0};
      item.score+=1+data.confidence/100;
      results.set(key,item);
    }
    const data=[...results.values()].sort((a,b)=>b.score-a.score)[0]||{text:''};
    if(current!==revision)return;
    result.value=data.text.trim().slice(0,2000);
    status.value=result.value?'请核对数字、运算符和个人信息。只有点击聊天发送才会提交文字。':'没有识别到文字，请手动输入。';
  }catch{
    if(current===revision) status.value='识别暂时不可用，可以手动填写题目。';
  }finally{
    clearTimeout(timer);
    if(current===revision){worker?.terminate();worker=null;working.value=false;}
  }
}
function accept(){
  if (!result.value.trim() || busy.value) return;
  draftText.value=[draftText.value,result.value.trim()].filter(Boolean).join('\n');
  dialog.value.close();
  requestComposerFocus();
}
</script>
<template>
  <button type="button" class="photo" :disabled="busy||conversation.readOnly" @click="file.click()" aria-label="拍题或选择图片" title="拍题或选择图片">
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 7h4l2-3h6l2 3h4v13H3Z" stroke-linejoin="round"/><circle cx="12" cy="13" r="4"/></svg>
  </button>
  <input ref="file" type="file" hidden accept="image/png,image/jpeg,image/webp" @change="open"/>
  <dialog ref="dialog" aria-labelledby="photo-title" @close="reset">
    <h2 id="photo-title">拍题 · 只在本机识别</h2>
    <p>拖动框选题目或姓名等区域，再点裁剪或遮挡。图片不会上传。手写、竖式、分数线可能识别不准。</p>
    <div v-show="ready" class="preview">
      <canvas ref="canvas" @pointerdown="start" @pointermove="move" @pointerup="origin=null" @pointercancel="origin=null"/>
      <i v-if="box" :style="{left:box[0]*100+'%',top:box[1]*100+'%',width:box[2]*100+'%',height:box[3]*100+'%'}"/>
    </div>
    <label v-if="ready"><input v-model="formula" :disabled="working" type="checkbox"> 单行算式（数字与 x、y、z，先裁剪到一行）</label>
    <div v-if="ready" class="row">
      <button type="button" class="btn btn-outline" :disabled="!box||working" @click="edit(true)">裁剪</button>
      <button type="button" class="btn btn-outline" :disabled="!box||working" @click="edit(false)">遮挡</button>
      <button type="button" class="btn btn-primary" :disabled="working" @click="recognize">确认识别</button>
    </div>
    <p role="status">{{status}}</p>
    <textarea v-model="result" :disabled="working" placeholder="在这里核对或手动填写题目" maxlength="2000" aria-label="核对题目"/>
    <p v-if="result.length+draftText.length+1>2000">题目和草稿合计过长，请缩短后再填入。</p>
    <div class="row">
      <button type="button" class="btn btn-ghost" @click="dialog.close()">取消</button>
      <button type="button" class="btn btn-primary" :disabled="busy||working||!result.trim()||result.length+draftText.length+1>2000" @click="accept">确认填入聊天框</button>
    </div>
  </dialog>
</template>
<style scoped>
.photo {background:var(--lilac-soft);color:var(--lilac-ink);width:var(--control);height:var(--control);border:0;border-radius:50%;display:grid;place-items:center;flex:none;}
dialog{width:min(92vw,620px);background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:24px;padding:20px;max-height:90dvh;box-shadow:var(--shadow-lg);}
dialog::backdrop{background:var(--scrim);}
h2{font-size:20px;}
p{font-size:var(--fs-small);margin:10px 0;color:var(--text-2);}
.preview{position:relative;width:fit-content;max-width:100%;margin:auto;}
canvas{display:block;touch-action:none;max-height:38vh;max-width:100%;cursor:crosshair;}
i{position:absolute;pointer-events:none;background:#3674e533;border:2px solid #2860ba;}
.row{display:flex;gap:8px;flex-wrap:wrap;justify-content:end;margin-top:12px;}
.row button{font-size:15px;padding-inline:13px;}
textarea{width:100%;min-height:90px;padding:10px;background:var(--surface-2);border:1px solid var(--border);border-radius:12px;}
</style>
