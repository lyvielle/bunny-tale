/* keep the mobile keyboard open while tapping messages, hearts, reply */
document.addEventListener('pointerdown',()=>{kbd=document.activeElement===ta&&kbdOpen()},true);
document.addEventListener('mousedown',e=>{
 if(kbd&&coarse()&&!e.target.closest('textarea,input,video,audio,a,.modal,.lb'))e.preventDefault();
});
function keep(){if(kbd&&!locked&&document.activeElement!==ta)ta.focus({preventScroll:true})}

/* ---- composer ---- */
function setReply(m){
 if(m&&editing)cancelEdit();
 reply=m?{id:m.id,s:m.s,t:snip(m.a&&m.a[0]?{t:m.t,k:m.a[0].k,n:m.a[0].n}:m.g?{t:m.t,k:'gif'}:{t:m.t})}:null;
 rbar.replaceChildren();rbar.hidden=!reply;
 if(reply){
  const b=el('div','rbt'),x=el('button','del');x.type='button';x.appendChild(svg('x'));x.onclick=()=>setReply(null);
  b.appendChild(el('b','','Replying to '+reply.s));b.appendChild(el('span','',reply.t.slice(0,120)));
  rbar.appendChild(b);rbar.appendChild(x);if(!locked)ta.focus({preventScroll:true});
 }
}
/* under the attachments once there are 2+ photos: send them as one group of cards instead of one below the other */
const gopt=el('label','gopt'),gcb=el('input');gcb.type='checkbox';gopt.hidden=true;
const gtx=document.createTextNode('');gopt.appendChild(gcb);gopt.appendChild(gtx);gcb.onchange=()=>{grp=gcb.checked};pendEl.after(gopt);
const isVis=n=>ME.vis.includes(((n||'').match(/\.([^.]+)$/)||[])[1]?.toLowerCase()); // the server decides by the extension too
function upd(){
 pendEl.hidden=!pend.length;
 const vs=pend.filter(p=>p.vis&&!p.err),nv=vs.filter(p=>p.vid).length;
 gopt.hidden=vs.length<2;gcb.checked=grp;gtx.data=!nv?'Grouped photos':nv===vs.length?'Grouped videos':'Grouped photos & videos';
 const up=pend.some(p=>!p.ref&&!p.err);
 sendb.disabled=editing?(locked||busy||!(ta.value.trim()||editing.empty)):(locked||up||!(ta.value.trim()||pend.some(p=>p.ref)));
}
function resize(){ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight,140)+'px'}
function lockInput(sec){
 clearInterval(lockTimer);
 const end=Date.now()+sec*1000;locked=true;ta.disabled=true;attachb.disabled=true;amenu.hidden=true;setGif(false);lockEl.hidden=false;
 const tick=()=>{const left=Math.ceil((end-Date.now())/1000);
  if(left<=0){clearInterval(lockTimer);locked=false;ta.disabled=false;attachb.disabled=false;lockEl.hidden=true;upd();return}
  lockN.textContent=left};
 tick();lockTimer=setInterval(tick,200);upd();
}
function dropPending(p){
 if(p.xhr&&!p.ref&&!p.err)p.xhr.abort();
 if(p.ref)fetch('/media/discard',{method:'POST',headers:JH,body:JSON.stringify({ref:p.ref})}).catch(()=>{});
 pend=pend.filter(x=>x!==p);p.chip.remove();upd();
}
function addFiles(list){
 if(locked){toast('The chat was just wiped, please wait a moment');return}
 for(const f of list){
  if(pend.length>=10){toast('Up to 10 attachments per message');break}
  const p={file:f,name:f.name||'file',size:f.size,ref:null,err:false,vis:isVis(f.name),vid:/^video\//.test(f.type||'')||/\.(mp4|webm|m4v|mov|ogv)$/i.test(f.name||'')};pend.push(p);
  const chip=el('div','chip'),bar=el('i','pb'),x=el('button','del');
  x.type='button';x.appendChild(svg('x'));x.onclick=()=>dropPending(p);
  chip.appendChild(svg('file'));chip.appendChild(el('span','nm',p.name));chip.appendChild(x);chip.appendChild(bar);
  pendEl.appendChild(chip);p.chip=chip;
  const xhr=new XMLHttpRequest();p.xhr=xhr;
  xhr.open('POST','/media/upload');xhr.setRequestHeader('X-File-Name',encodeURIComponent(p.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable)bar.style.width=(e.loaded/e.total*100)+'%'};
  xhr.onload=()=>{
   if(xhr.status===401)return relogin();
   let j=null;try{j=JSON.parse(xhr.responseText)}catch(_){}
   if(xhr.status===200&&j){p.ref=j.ref;bar.style.width='100%'}
   else{p.err=true;chip.classList.add('err');toast(xhr.responseText||'Upload failed')}
   upd();
  };
  xhr.onerror=()=>{p.err=true;chip.classList.add('err');toast('Upload failed');upd()};
  xhr.send(f);
 }
 upd();
}
function send(){
 if(editing)return doEdit();
 if(sendb.disabled)return;
 const text=ta.value.trim(),ready=pend.filter(p=>p.ref);
 ready.forEach(p=>{if(p.vis&&!LOCAL.has(p.ref))try{LOCAL.set(p.ref,URL.createObjectURL(p.file))}catch(_){}});
 const had=kbd||document.activeElement===ta&&!coarse(); // keyboard was open: keep it open
 enqueue({text,reply:reply?reply.id:null,q:reply?{s:reply.s,t:reply.t}:null,gif:null,
  media:ready.map(p=>({ref:p.ref,name:p.name,size:p.size})),grp:grp&&ready.filter(p=>p.vis).length>1});
 ta.value='';resize();setReply(null);
 pend.forEach(p=>p.chip.remove());pend=[];grp=false;upd();
 if(!locked&&had)ta.focus({preventScroll:true});
}
sendb.onclick=send;
sendb.addEventListener('mousedown',e=>e.preventDefault()); // don't steal focus from the text field
ta.addEventListener('input',()=>{resize();upd()});
/* unsent text survives reloads (the fake error screen reloads the chat) for as long as the app runs; per account */
const DK='bc_draft:'+ME.uid,saveDraft=()=>{try{const t=editing?draft:ta.value;t?sessionStorage.setItem(DK,t):sessionStorage.removeItem(DK)}catch(_){}};
try{const t=sessionStorage.getItem(DK);if(t){ta.value=t;resize()}}catch(_){}
addEventListener('pagehide',saveDraft);document.addEventListener('visibilitychange',()=>{if(document.hidden)saveDraft()});
ta.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&editing){cancelEdit();return}
 if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!matchMedia('(pointer:coarse)').matches){e.preventDefault();send()}
});
const CANREC=!!(window.MediaRecorder&&navigator.mediaDevices&&navigator.mediaDevices.getUserMedia);
$('#mgif').hidden=!GP;$('#mrec').hidden=!CANREC;
attachb.onclick=()=>{amenu.hidden=!amenu.hidden}; // small menu: media (gallery), file, GIF, voice
$('#mrec').onclick=()=>{amenu.hidden=true;recStart()};
$('#mfile').onclick=()=>{amenu.hidden=true;fileIn.click()};
$('#mmedia').onclick=()=>{amenu.hidden=true;mediaIn.click()};
document.addEventListener('click',e=>{if(!e.target.closest('#amenu,#attach'))amenu.hidden=true});
addEventListener('keydown',e=>{if(e.key==='Escape')amenu.hidden=true});
fileIn.onchange=()=>{addFiles(fileIn.files);fileIn.value=''};
mediaIn.onchange=()=>{addFiles(mediaIn.files);mediaIn.value=''};
/* clipboard and drag & drop: files become attachments, links / text go into the message field */
const putText=t=>{t=(t||'').trim();if(!t)return;ta.value=ta.value?ta.value.replace(/\s*$/,' ')+t:t;ta.dispatchEvent(new Event('input'));ta.focus()};
const dtFiles=d=>{let fs=[...(d&&d.files||[])];if(!fs.length&&d&&d.items)fs=[...d.items].filter(i=>i.kind==='file').map(i=>i.getAsFile()).filter(Boolean);return fs};
const typing=t=>t&&t.closest&&t.closest('input,textarea,[contenteditable]');
document.addEventListener('paste',e=>{
 if(locked)return;const fs=dtFiles(e.clipboardData);
 if(fs.length){e.preventDefault();addFiles(fs);return}
 if(!typing(e.target)){e.preventDefault();putText(e.clipboardData&&e.clipboardData.getData('text/plain'))} // pasted with nothing focused
});
let ownDrag=false; // text or images dragged inside the chat itself are not "dropped in"
addEventListener('dragstart',()=>{ownDrag=true});addEventListener('dragend',()=>{ownDrag=false});
const dropOk=e=>{if(ownDrag||!e.dataTransfer)return false;const t=[...e.dataTransfer.types];
 return t.includes('Files')||((t.includes('text/uri-list')||t.includes('text/plain'))&&e.target!==ta)}; // the text field takes text drops itself
addEventListener('dragover',e=>{if(dropOk(e)){e.preventDefault();document.body.classList.add('drag')}});
addEventListener('dragleave',e=>{if(!e.relatedTarget)document.body.classList.remove('drag')});
addEventListener('drop',e=>{document.body.classList.remove('drag');if(!dropOk(e))return;e.preventDefault();if(locked)return;
 const d=e.dataTransfer,fs=dtFiles(d);if(fs.length){addFiles(fs);return}
 const u=(d.getData('text/uri-list')||'').split(/\r?\n/).find(l=>l&&l[0]!=='#');putText(u||d.getData('text/plain'))});
