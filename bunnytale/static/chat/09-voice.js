/* ---- voice messages: record, listen, then send (it goes out as a normal audio attachment) ---- */
const recbar=$('#recbar');let rec=null;
const recMime=()=>['audio/webm;codecs=opus','audio/webm','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t))||'';
const recExt=t=>/mp4|aac/.test(t)?'m4a':/ogg/.test(t)?'ogg':'weba';
const mmss=ms=>{const s=Math.floor(ms/1000);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
function fixDur(a){ // recorded WebM reports no length until it has been scanned once
 a.addEventListener('loadedmetadata',()=>{if(a.duration===Infinity){a.currentTime=1e101;a.addEventListener('timeupdate',function f(){a.removeEventListener('timeupdate',f);a.currentTime=0})}},{once:true});
}
function recClose(){
 if(rec){const R=rec;rec=null;R.cancel=true;clearInterval(R.tm);try{if(R.mr&&R.mr.state!=='inactive')R.mr.stop()}catch(_){}
  if(R.stream)R.stream.getTracks().forEach(t=>t.stop());if(R.url)URL.revokeObjectURL(R.url)}
 recbar.hidden=true;recbar.replaceChildren();
}
const recBtn=(icon,title,cls,fn)=>{const b=el('button','btn '+cls);b.type='button';b.title=title;b.appendChild(svg(icon));b.onclick=fn;return b};
async function recStart(){
 if(rec||locked)return;
 let stream;
 try{stream=await navigator.mediaDevices.getUserMedia({audio:true})}catch(e){return toast('Microphone not available ('+((e&&e.name)||'error')+')')}
 let mr;const mime=recMime(),chunks=[];
 try{mr=new MediaRecorder(stream,mime?{mimeType:mime}:undefined)}catch(_){stream.getTracks().forEach(t=>t.stop());return toast('Recording is not supported here')}
 const R=rec={mr,stream,t0:Date.now()};
 mr.ondataavailable=e=>{if(e.data&&e.data.size)chunks.push(e.data)};
 mr.onstop=()=>{
  stream.getTracks().forEach(t=>t.stop());clearInterval(R.tm);
  if(R.cancel||rec!==R)return;
  const type=(mr.mimeType||mime||'audio/webm').split(';')[0],blob=new Blob(chunks,{type});
  if(!blob.size){recClose();return toast('Nothing was recorded')}
  recReview(R,blob,type);
 };
 const tm=el('span','rt','0:00');
 recbar.replaceChildren(el('i','rdot'),tm,recBtn('x','Cancel','ghost',recClose),recBtn('stop','Stop','',()=>{if(mr.state!=='inactive')mr.stop()}));
 recbar.hidden=false;mr.start();
 R.tm=setInterval(()=>{const d=Date.now()-R.t0;tm.textContent=mmss(d);if(d>=300000&&mr.state!=='inactive')mr.stop()},250); // 5 minutes at most
 if(stick)toBottom();
}
function recReview(R,blob,type){
 R.url=URL.createObjectURL(blob);
 const au=el('audio');au.controls=true;au.src=R.url;fixDur(au);
 const send=recBtn('send','Send','',()=>{
  const d=new Date(),z=n=>String(n).padStart(2,'0');
  const f=new File([blob],'voice-'+d.getFullYear()+z(d.getMonth()+1)+z(d.getDate())+'-'+z(d.getHours())+z(d.getMinutes())+z(d.getSeconds())+'.'+recExt(type),{type});
  const n=pend.length;recClose();addFiles([f]);
  if(pend.length===n)return;
  const p=pend[pend.length-1],t0=Date.now(),w=setInterval(()=>{ // send as soon as the upload is through
   if(p.err||!pend.includes(p)||Date.now()-t0>180000){clearInterval(w);return}
   if(p.ref){clearInterval(w);send_()}},250);
 });
 recbar.replaceChildren(recBtn('trash','Discard','ghost',recClose),au,send);
 if(stick)toBottom();
}
const send_=()=>send();
