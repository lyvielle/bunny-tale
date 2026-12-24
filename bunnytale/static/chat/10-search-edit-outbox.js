/* ---- search, jump to a message, edit, outbox ---- */
const srch=$('#srch'),sq=$('#sq'),sres=$('#sres');let sTimer=0,sSeq=0,sBefore=0;
function srOpen(open){
 if(open)setGif(false);
 srch.hidden=!open;
 if(open)sq.focus();else{sq.blur();sq.value='';sres.replaceChildren();sSeq++}
}
function hl(node,text,q){
 const i=text.toLowerCase().indexOf(q);
 if(i<0){node.textContent=text;return}
 node.append(text.slice(0,i));node.appendChild(el('mark','',text.slice(i,i+q.length)));node.append(text.slice(i+q.length));
}
async function srRun(more){
 const q=sq.value.trim().toLowerCase();
 if(q.length<2){sSeq++;sres.replaceChildren();return}
 const seq=++sSeq;
 if(!more){sBefore=0;sres.replaceChildren(el('div','gds','Searching…'))}
 try{
  const r=await fetch('/search?q='+encodeURIComponent(q)+(more&&sBefore?'&before='+sBefore:''));
  if(seq!==sSeq)return;
  if(r.status===401)return relogin();
  if(!r.ok){sres.replaceChildren(el('div','gds','Search failed'));return}
  const j=await r.json();if(seq!==sSeq)return;
  if(more){const mb=sres.querySelector('.srmore');if(mb)mb.remove()}else sres.replaceChildren();
  if(!j.res.length&&!more)sres.appendChild(el('div','gds','No messages found.'));
  j.res.forEach(x=>{
   const b=el('button','sr'),h=el('div','srt'),t=el('div','srx');b.type='button';
   h.appendChild(el('b','',x.s));h.appendChild(el('span','sd',fmt(x.ts)));b.appendChild(h);
   hl(t,x.t||snip(x),q);b.appendChild(t);
   b.onclick=()=>{srOpen(false);jumpTo(x.id)};sres.appendChild(b);sBefore=x.id;
  });
  if(j.more){const b=el('button','btn ghost sm srmore','Load more');b.type='button';b.onclick=()=>srRun(true);sres.appendChild(b)}
 }catch(_){if(seq===sSeq)sres.replaceChildren(el('div','gds','Could not reach the server.'))}
}
$('#srb').onclick=()=>srOpen(srch.hidden);$('#sx').onclick=()=>srOpen(false);
sq.addEventListener('input',()=>{clearTimeout(sTimer);sTimer=setTimeout(()=>srRun(false),350)});
sq.addEventListener('keydown',e=>{if(e.key==='Enter'){clearTimeout(sTimer);srRun(false)}});
addEventListener('keydown',e=>{if(e.key==='Escape'&&!srch.hidden)srOpen(false)});
addEventListener('keydown',e=>{if(e.key==='Escape'&&editing)cancelEdit()});
/* Ctrl+F opens the chat's own search (the browser's only finds loaded messages); typing with nothing focused goes to the message field */
addEventListener('keydown',e=>{
 const over=document.querySelector('.modal,.lb'),altGr=e.getModifierState('AltGraph'),mod=(e.ctrlKey||e.metaKey||e.altKey)&&!altGr;
 if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='f'){e.preventDefault();if(!over){srOpen(true);sq.select()}return}
 if(mod||over||e.isComposing||e.defaultPrevented||(typing(e.target)&&e.target!==gcb)||!gifp.hidden||e.key===' '||(e.key.length!==1&&e.key!=='Dead'))return; // space keeps pressing buttons / scrolling
 (srch.hidden?ta:sq).focus({preventScroll:true}); // focused before the key's default action, so this first character lands in the field
});

async function jumpTo(id){ // scroll to a message; older ones that are not loaded yet are fetched first
 let r=rows.get(id),smooth=!!r;
 if(!r){
  clearSel();
  for(let n=0;!rows.has(id)&&oldest&&id<oldest&&n<20;n++){
   const j=await fetchPage(oldest,id);if(!j)return;
   const h=scroller.scrollHeight,t=scroller.scrollTop;
   j.msgs.forEach(add);older.hidden=!j.more;
   scroller.scrollTop=t+(scroller.scrollHeight-h);
   if(!j.msgs.length)break;
  }
  r=rows.get(id);
 }
 if(!r){toast('That message no longer exists');return}
 stick=false;
 r.scrollIntoView({block:'center',behavior:smooth?'smooth':'auto'});
 r.classList.add('flash');setTimeout(()=>r.classList.remove('flash'),1300);
}

const snipOf=m=>snip(m.a&&m.a[0]?{t:m.t,k:m.a[0].k,n:m.a[0].n}:m.g?{t:m.t,k:'gif'}:{t:m.t});
function startEdit(m){
 if(!m||locked)return;
 if(pend.length){toast('Send or remove your attachments first');return}
 if(editing)cancelEdit();
 draft=ta.value;setReply(null);
 editing={id:m.id,empty:!!((m.a&&m.a.length)||m.g)};
 ta.value=m.t||'';resize();
 const b=el('div','rbt'),x=el('button','del');x.type='button';x.appendChild(svg('x'));x.onclick=cancelEdit;
 b.appendChild(el('b','','Editing message'));b.appendChild(el('span','',snipOf(m).slice(0,120)));
 rbar.replaceChildren(b,x);rbar.hidden=false;
 ta.focus();try{ta.setSelectionRange(ta.value.length,ta.value.length)}catch(_){}
 upd();
}
function endEdit(){editing=null;ta.value=draft;draft='';resize();rbar.replaceChildren();rbar.hidden=true;upd()}
function cancelEdit(){if(editing)endEdit()}
async function doEdit(){
 if(busy||sendb.disabled)return;
 const ed=editing,text=ta.value.trim();busy=true;upd();
 try{
  const r=await fetch('/edit',{method:'POST',headers:JH,body:JSON.stringify({id:ed.id,text})});
  if(r.status===401)return relogin();
  if(!r.ok){toast(await r.text()||'Edit failed');if(r.status===404||r.status===403)cancelEdit();return}
  const j=await r.json();
  if(editing===ed)endEdit();
  applyEdit(j.id,j.x,j.e);
 }catch(_){toast('Could not save the edit. Check your connection.')}
 finally{busy=false;upd()}
}
function applyEdit(id,t,e){
 const row=rows.get(id);let m=null;
 if(row){
  m=row._m;m.t=t;m.e=e;m.h=row._h;
  const n=build(m);row.replaceWith(n);rows.set(id,n);
 }
 const sn=m?snipOf(m).slice(0,140):t.slice(0,140);
 document.querySelectorAll('.quote[data-q="'+id+'"] .qtxt').forEach(q=>{q.textContent=sn});
}

/* messages are queued here first and sent in order; they stay (also over a reload) until the server has them */
const outSave=()=>{try{localStorage.setItem('bc_out',JSON.stringify(outbox))}catch(_){}};
function outLoad(){try{const a=JSON.parse(localStorage.getItem('bc_out')||'[]');if(Array.isArray(a))outbox=a.filter(x=>x&&typeof x.cid==='string'&&!pendRows.has(x.cid))}catch(_){}}
function showPending(it){
 const row=el('div','mrow own pending'),b=el('div','bub');row.dataset.cid=it.cid;
 if(it.q){const q=el('div','quote');q.appendChild(el('div','qwho',it.q.s));q.appendChild(el('div','qtxt',it.q.t));b.appendChild(q)}
 if(it.gif&&gifOk(it.gif))b.appendChild(gifEl(it.gif));
 (it.media||[]).forEach(a=>{const c=el('div','fchip');c.appendChild(svg('file'));c.appendChild(el('span','nm',a.name));b.appendChild(c)});
 if(it.text){const t=el('div','txt');linkify(t,it.text);b.appendChild(t)}
 const meta=el('div','meta'),st=el('span','ost','Sending…'),x=el('button','del');
 x.type='button';x.title='Cancel';x.appendChild(svg('x'));x.onclick=()=>cancelOut(it.cid);
 st.onclick=()=>{if(st.classList.contains('wait')){flushWait=3000;flush()}};
 meta.appendChild(svg('clock'));meta.appendChild(st);meta.appendChild(x);b.appendChild(meta);
 row.appendChild(b);row._st=st;msgs.appendChild(row);pendRows.set(it.cid,row);empty.hidden=true;
}
function setOutState(it,text,wait){const r=pendRows.get(it.cid);if(r&&r._st){r._st.textContent=text;r._st.classList.toggle('wait',!!wait)}}
function dropOutCid(cid){
 const i=outbox.findIndex(x=>x.cid===cid);if(i>=0){outbox.splice(i,1);outSave()}
 const r=pendRows.get(cid);if(r){r.remove();pendRows.delete(cid)}
}
function cancelOut(cid){
 const it=outbox.find(x=>x.cid===cid);if(!it)return;
 if(it.fl){toast('It is being sent right now');return}
 (it.media||[]).forEach(a=>fetch('/media/discard',{method:'POST',headers:JH,body:JSON.stringify({ref:a.ref})}).catch(()=>{}));
 dropOutCid(cid);
}
function enqueue(it){
 it.cid=[...crypto.getRandomValues(new Uint8Array(10))].map(x=>x.toString(16).padStart(2,'0')).join('');
 outbox.push(it);outSave();showPending(it);toBottom();flush();
}
async function flush(){
 if(flushing)return;flushing=true;clearTimeout(flushTimer);
 try{
  while(outbox.length){
   const it=outbox[0];setOutState(it,'Sending…');it.fl=true;
   let r=null,bad=false;const ctl=new AbortController(),tm=setTimeout(()=>ctl.abort(),20000);
   try{r=await fetch('/send',{method:'POST',headers:JH,signal:ctl.signal,
    body:JSON.stringify({text:it.text,cid:it.cid,reply:it.reply||null,gif:it.gif||undefined,media:it.media||[],grp:!!it.grp})})}catch(_){bad=true}
   clearTimeout(tm);it.fl=false;
   if(bad||r.status>=500||r.status===423||r.status===429||r.status===408){ // no answer or server busy: keep it, try again
    setOutState(it,navigator.onLine?'Not sent yet. Tap to retry':'Waiting for connection. Tap to retry',true);
    flushTimer=setTimeout(flush,flushWait);flushWait=Math.min(flushWait*2,30000);return;
   }
   if(r.status===401){relogin();return}
   if(r.status===409&&it.reply){it.reply=null;it.q=null;outSave();continue} // what it replies to is gone: send it as a plain message
   if(!r.ok){toast((await r.text())||'A message could not be sent');dropOutCid(it.cid);continue}
   const m=await r.json();flushWait=3000;
   dropOutCid(it.cid);
   if(it.gif)recordGif(it.gif);
   add(m);toBottom();
  }
 }finally{flushing=false}
}
