/* ---- link previews: cards from the server, players only after a tap ---- */
/* ---- message sound (this device only; plays for messages from others while the app is open) ---- */
const sndOn=()=>{try{return localStorage.getItem('bc_snd')!=='0'}catch(_){return true}};
/* Web Audio: decoded once, a fresh source per ding. An <audio> element has to seek back to replay, which the
   server's plain (non-Range) response doesn't allow, and it often stayed silent */
const ding=!!ME.sound;let lastDing=0,sctx=null,dbuf=null;
function sndCtx(){
 try{if(!sctx)sctx=new (window.AudioContext||window.webkitAudioContext)()}catch(_){return null}
 if(sctx.state!=='running')sctx.resume().catch(()=>{}); // only works after a tap or key press (or in an installed app)
 if(!dbuf){dbuf=fetch(ME.sound).then(r=>{if(!r.ok)throw 0;return r.arrayBuffer()}).then(b=>sctx.decodeAudioData(b));dbuf.catch(()=>{dbuf=null})}
 return sctx;
}
if(ding){
 const unlock=()=>{removeEventListener('pointerdown',unlock,true);removeEventListener('keydown',unlock,true);sndCtx()};
 addEventListener('pointerdown',unlock,true);addEventListener('keydown',unlock,true);
}
const sndVol=()=>{let v=45;try{v=+(localStorage.getItem('bc_vol')??45)}catch(_){}return v>=0&&v<=100?v:45}; // percent, per device; 45 = the old fixed level
function playDing(force){
 if(!ding||(!force&&(!sndOn()||Date.now()-lastDing<800)))return;
 lastDing=Date.now();if(window.BunnyApp&&BunnyApp.ding&&BunnyApp.ding(sndVol()/100))return; // the Android app plays it at the notification volume
 const c=sndCtx();if(!c)return;
 dbuf.then(b=>{const s=c.createBufferSource(),g=c.createGain();g.gain.value=sndVol()/100;s.buffer=b;s.connect(g).connect(c.destination);s.start()}).catch(()=>{});
}
const pvOn=()=>{try{return localStorage.getItem('bc_pv')!=='0'}catch(_){return true}};
const pvCol=()=>{try{return localStorage.getItem('bc_pvc')==='1'}catch(_){return false}};
const PVC=new Map(),pvQ=[];let pvActive=0;
function pvPump(){while(pvActive<3&&pvQ.length){const [u,res]=pvQ.shift();pvActive++;
 fetch('/preview?u='+encodeURIComponent(u)).then(r=>r.ok?r.json():null).catch(()=>null).then(j=>{pvActive--;res(j);pvPump()})}}
const pvFetch=u=>{if(!PVC.has(u))PVC.set(u,new Promise(res=>{pvQ.push([u,res]);pvPump()}));return PVC.get(u)};
const pvIO=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){pvIO.unobserve(e.target);e.target._go()}}),{root:scroller,rootMargin:'300px'});
const urlsOf=t=>{const out=[];for(let u of (t.match(/https?:\/\/[^\s<>"]+/g)||[])){u=u.replace(/[.,;:!?)\]]+$/,'');if(!out.includes(u))out.push(u);if(out.length>=2)break}return out};
const PLAYER_OK=/^https:\/\/(www\.youtube-nocookie\.com\/embed\/|www\.tiktok\.com\/embed\/v2\/|www\.instagram\.com\/(p|reel|tv)\/)/;
function player(e,box){
 if(e.k==='video'){ // a site's own video file (og:video): loaded from that site only now, after the tap
  if(!/^https:\/\//.test(e.src))return;
  const v=document.createElement('video');v.className='pvf video';v.src=e.src;v.controls=v.autoplay=v.playsInline=true;
  box.onclick=null;box.className='';box.replaceChildren(v);return;
 }
 if(!PLAYER_OK.test(e.src))return;
 const f=document.createElement('iframe');
 f.src=e.src;f.className='pvf '+e.k;f.allow='autoplay; encrypted-media; picture-in-picture; fullscreen; clipboard-write';
 f.allowFullscreen=true;f.referrerPolicy='strict-origin-when-cross-origin';
 f.setAttribute('sandbox','allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation');
 box.onclick=null;box.className='';box.replaceChildren(f);
}
function card(j,u,collapsed){
 const c=el('div','pv'+(collapsed?' col':'')),h=el('button','pvh'),body=el('div','pvbody');
 h.type='button';h.title='Show / hide';
 h.appendChild(svg('chev'));h.appendChild(el('span','pvs',j.site||'Link'));h.appendChild(el('span','pvct',j.title||u));
 const fill=()=>{ // (re)builds the card content; a loaded player is dropped by calling this again
  body.replaceChildren();
  if(j.title){const a=el('a','pvt',j.title);a.href=u;a.target='_blank';a.rel='noopener noreferrer';body.appendChild(a)}
  if(j.desc)body.appendChild(el('div','pvd',j.desc));
  if(j.embed){
   const m=el('div','pvm'+(j.img?'':' ph '+j.embed.k));
   if(j.img){const i=el('img');i.alt='';i.loading='lazy';i.src=j.img;i.onerror=()=>{i.remove();m.classList.add('ph',j.embed.k)};m.appendChild(i)}
   const pp=el('div','pp'),sp=el('span');sp.appendChild(svg('play'));pp.appendChild(sp);m.appendChild(pp);
   m.onclick=()=>player(j.embed,m);body.appendChild(m);
  }else if(j.img){
   const a=el('a','pvm');a.href=u;a.target='_blank';a.rel='noopener noreferrer';
   const i=el('img');i.alt='';i.loading='lazy';i.src=j.img;i.onerror=()=>a.remove();a.appendChild(i);body.appendChild(a);
  }
 };
 fill();
 h.onclick=e=>{e.stopPropagation();const nowCol=c.classList.toggle('col');if(nowCol&&body.querySelector('iframe,video'))fill();if(stick)toBottom()};
 c.appendChild(h);c.appendChild(body);return c;
}
function addPreview(host,u){
 const box=el('div','pvbox');host.appendChild(box);
 box._go=async()=>{const j=await pvFetch(u);if(!j||!j.ok)return;box.appendChild(card(j,u,pvCol()));if(stick)toBottom()};
 pvIO.observe(box);
}
const sysText=m=>{const x=m.x||{};return x.k==='sent'?(x.sc?m.s+'\'s scheduled alarm is ringing for ':m.s+' sent an alarm to ')+(x.n||'someone'):
 x.k==='sched'?m.s+' scheduled an alarm for '+(x.n||'someone')+': '+fmtAt(x.at):x.k==='snooze'?m.s+' snoozed the alarm for '+((x.m||5)>=60?'1 hour':(x.m||5)+' minutes'):
 x.k==='dismiss'?m.s+' dismissed the alarm':x.k==='timeout'?m.s+' did not react to the alarm (timed out)':x.k==='missed'?m.s+' could not be reached by the alarm':''};
function build(m){
 if(m.x){const row=el('div','sysrow');row.dataset.id=m.id;row._m=m;row.appendChild(svg('alarm'));row.appendChild(el('span','',sysText(m)));row.appendChild(el('span','tm',fmt(m.ts)));return row}
 const own=m.u===ME.uid,row=el('div','mrow'+(own?' own':'')),b=el('div','bub');
 row.dataset.id=m.id;row._h=m.h||[];row._m=m;
 if(!own){const w=el('div','who',m.s);w.dataset.u=m.u;b.appendChild(w)}
 if(m.q)b.appendChild(quoteEl(m.q));
 if(m.g&&gifOk(m.g))b.appendChild(gifEl(m.g));
 const pics=m.gr?(m.a||[]).filter(a=>a.k==='image'||a.k==='video'):[];
 if(pics.length>1)b.appendChild(group(pics));
 (m.a||[]).forEach(a=>{if(!pics.includes(a)||pics.length<2)b.appendChild(media(a))});
 if(m.t){const t=el('div','txt');linkify(t,m.t);b.appendChild(t);if(pvOn())urlsOf(m.t).forEach(u=>addPreview(b,u))}
 b.appendChild(el('div','meta',(m.e?'edited · ':'')+fmt(m.ts)));
 const acts=el('div','acts');
 row._hb=actBtn('heart','Heart',()=>heart(m.id));acts.appendChild(row._hb);
 acts.appendChild(actBtn('reply','Reply',()=>setReply(m)));
 acts.appendChild(actBtn('pin','Pin / unpin',()=>togglePin(m.id)));
 if(own)acts.appendChild(actBtn('pencil','Edit',()=>startEdit(row._m)));
 if(own)acts.appendChild(actBtn('trash','Delete',()=>del(m.id)));
 b.appendChild(acts);
 row._hp=el('button','hp');row._hp.type='button';row._hp.onclick=e=>{e.stopPropagation();heart(m.id)};b.appendChild(row._hp);
 row.appendChild(b);paintHearts(row);return row;
}
function add(m){
 if(m.c)dropOutCid(m.c); // the server has it: its waiting copy goes
 const have=rows.get(m.id);
 if(have){if(m.h){have._h=m.h;paintHearts(have)}return false}
 const e=build(m);rows.set(m.id,e);
 let ref=null;
 for(let n=msgs.lastElementChild;n;n=n.previousElementSibling){if(+n.dataset.id<m.id){ref=n;break}}
 msgs.insertBefore(e,ref?ref.nextSibling:msgs.firstChild);
 oldest=oldest?Math.min(oldest,m.id):m.id;empty.hidden=true;return true;
}
function remove(id){
 if(editing&&editing.id===id)cancelEdit();
 const e=rows.get(id);if(e){e.remove();rows.delete(id)}
 document.querySelectorAll('.quote[data-q="'+id+'"]').forEach(q=>{q.classList.add('gone');q.onclick=null;q.textContent='Message deleted'});
 if(reply&&reply.id===id)setReply(null);
 empty.hidden=rows.size>0;
}
function clearAll(){cancelEdit();rows.clear();msgs.textContent='';divEl=null;oldest=0;older.hidden=true;empty.hidden=false;setReply(null)}
async function fetchPage(before,until){
 const r=await fetch('/messages'+(before?'?before='+before+(until?'&until='+until:''):''));
 if(r.status===401){relogin();return null}
 if(!r.ok){toast(await r.text());return null}
 return r.json();
}
async function loadOlder(){
 const j=await fetchPage(oldest);if(!j)return;
 const h=scroller.scrollHeight,t=scroller.scrollTop;
 j.msgs.forEach(add);older.hidden=!j.more;
 scroller.scrollTop=t+(scroller.scrollHeight-h);
}
older.onclick=loadOlder;
async function sync(){
 const j=await fetchPage();if(!j)return;
 const ids=new Set(j.msgs.map(m=>m.id)),min=j.more&&j.msgs.length?j.msgs[0].id:0;
 for(const [id,e] of [...rows])if(id>=min&&!ids.has(id))remove(id);
 const was=stick;let fresh=false;j.msgs.forEach(m=>{if(add(m))fresh=true});
 empty.hidden=rows.size>0;if(fresh&&was)toBottom();
 if(j.lock>0)lockInput(j.lock);
 readState();loadPins();
}
async function del(id){
 if(!await confirmBox('Delete message?','It will be removed for everyone.','Delete'))return;
 const r=await fetch('/delete',{method:'POST',headers:JH,body:JSON.stringify({id})});
 if(r.status===401)return relogin();
 if(!r.ok)return toast(await r.text()||'Delete failed');
 remove(id);
}
async function heart(id){
 const r=await fetch('/heart',{method:'POST',headers:JH,body:JSON.stringify({id})});
 if(r.status===401)return relogin();
 if(!r.ok)return;
 const j=await r.json(),row=rows.get(j.id);if(row){row._h=j.h;paintHearts(row)}
 keep();
}
/* ---- read position (kept by the server, the same on every device): a "New messages" line above the first unread
   message from someone else, their count in the tab title and on the app icon (where the browser can) ---- */
let readId=ME.read||0,divEl=null,readT=0;const baseTitle=document.title;
const lastId=()=>{let n=msgs.lastElementChild;while(n&&!n.dataset.id)n=n.previousElementSibling;return n?+n.dataset.id:0};
const unreadRows=()=>[...rows].filter(([id,r])=>id>readId&&r._m&&r._m.u!==ME.uid).sort((a,b)=>a[0]-b[0]);
function paintUnread(){
 const n=unreadRows().length;if(!alarmUi)document.title=(n?'('+n+') ':'')+baseTitle;
 try{if(navigator.setAppBadge)n?navigator.setAppBadge(n):navigator.clearAppBadge()}catch(_){}
}
function placeDivider(){
 if(divEl)divEl.remove();divEl=null;
 const f=unreadRows()[0];if(f){divEl=el('div','newdiv');divEl.appendChild(el('span','','New messages'));f[1].before(divEl)}
 return divEl;
}
function setRead(id){
 if(id<=readId)return;readId=id;clearTimeout(readT);
 readT=setTimeout(()=>fetch('/read',{method:'POST',headers:JH,body:JSON.stringify({id:readId})}).catch(()=>{}),800);
}
function readState(){ // after new messages: read when the newest one is on screen, else the line moves above the unread ones
 if(!away()&&stick)setRead(lastId());
 const nx=divEl&&divEl.nextElementSibling;
 if(unreadRows().length&&(!divEl||!divEl.isConnected||!nx||+nx.dataset.id<=readId))placeDivider();
 paintUnread();
}
function clearSel(){document.querySelectorAll('.mrow.sel').forEach(r=>r.classList.remove('sel'))}
/* ---- swipe a message left or right to reply to it (touch only) ---- */
let sw=null;
const SW_HIT=70,calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
function swMove(d){
 const a=Math.abs(d),sign=d<0?-1:1,shift=sign*Math.min(a<SW_HIT?a:SW_HIT+(a-SW_HIT)*.25,115),p=Math.min(1,a/SW_HIT);
 sw.b.style.transform='translateX('+shift+'px)';
 const i=sw.i;i.style.left=sign>0?'6px':'auto';i.style.right=sign<0?'6px':'auto';
 i.style.opacity=String(p);i.style.transform='scale('+(.6+.4*p)+')';
 const hit=p>=1;i.classList.toggle('hit',hit);
 if(hit&&!sw.hit&&navigator.vibrate)try{navigator.vibrate(10)}catch(_){}
 sw.hit=hit;
}
function swEnd(ok){
 if(!sw)return;const s=sw;sw=null;
 if(!s.on)return;
 const t=calm?'none':'transform .24s cubic-bezier(.2,.9,.3,1.25)';
 s.b.style.transition=t;s.b.style.transform='';
 s.i.style.transition='opacity .2s';s.i.style.opacity='0';
 setTimeout(()=>{s.b.style.transition='';s.i.remove()},300);
 if(ok&&s.hit&&s.row._m)setReply(s.row._m);
}
msgs.addEventListener('touchstart',e=>{
 clearTimeout(lp.t);
 if(e.touches.length!==1||e.target.closest('video,audio,iframe,input,textarea,.acts,.pv,.gifm img,.att img')){sw=null;return}
 const row=e.target.closest('.mrow');if(!row){sw=null;return}
 const t=e.touches[0];sw={row,b:row.querySelector('.bub'),x:t.clientX,y:t.clientY,on:false,hit:false,i:null};
 if(row.classList.contains('own')&&row._m&&!e.target.closest('a,button,.quote')){ // long-press on your own message: edit it
  lp.x=t.clientX;lp.y=t.clientY;
  lp.t=setTimeout(()=>{if(!sw||sw.on)return;sw=null;lp.on=true;setTimeout(()=>{lp.on=false},700);
   getSelection().removeAllRanges();clearSel();if(navigator.vibrate)try{navigator.vibrate(15)}catch(_){}startEdit(row._m)},520);
 }
},{passive:true});
msgs.addEventListener('touchmove',e=>{
 if(lp.t&&e.touches[0]&&Math.hypot(e.touches[0].clientX-lp.x,e.touches[0].clientY-lp.y)>10)clearTimeout(lp.t);
 if(!sw)return;const t=e.touches[0],dx=t.clientX-sw.x,dy=t.clientY-sw.y;
 if(!sw.on){
  if(Math.abs(dy)>10&&Math.abs(dy)>Math.abs(dx)){sw=null;return}   // it is a scroll
  if(!(Math.abs(dx)>12&&Math.abs(dx)>Math.abs(dy)*1.4))return;
  sw.on=true;sw.x=t.clientX;clearSel();getSelection().removeAllRanges();
  sw.b.style.transition='none';
  sw.i=el('div','swi');sw.i.appendChild(svg('reply'));sw.row.appendChild(sw.i);
  return;
 }
 if(e.cancelable)e.preventDefault();
 swMove(t.clientX-sw.x);
},{passive:false});
msgs.addEventListener('touchend',()=>{clearTimeout(lp.t);swEnd(true)});
msgs.addEventListener('touchcancel',()=>{clearTimeout(lp.t);swEnd(false)});
msgs.addEventListener('contextmenu',e=>{if(coarse()&&e.target.closest('.mrow.own'))e.preventDefault()});
if(window.BunnyApp&&BunnyApp.download){ // the app has no browser menu: long-press a photo or video to save it
 const dl={t:0,x:0,y:0},pick=e=>e.target.closest&&e.target.closest('.att img,.att video,.lb img,.lb video');
 const stop=()=>{clearTimeout(dl.t);dl.t=0};
 document.addEventListener('touchstart',e=>{stop();const m=e.touches.length===1&&pick(e);if(!m)return;
  const u=new URL(m.dataset.r||m.currentSrc||m.src,location.href);if(u.origin!==location.origin||!u.pathname.startsWith('/media/'))return;
  dl.x=e.touches[0].clientX;dl.y=e.touches[0].clientY;
  dl.t=setTimeout(async()=>{dl.t=0;if(navigator.vibrate)try{navigator.vibrate(15)}catch(_){}
   const n=m.dataset.n||u.pathname.slice(7),vid=m.tagName==='VIDEO';
   if(await confirmBox(vid?'Save video?':'Save photo?',n,'Download',''))
    BunnyApp.download(u.origin+u.pathname+'?dl=1&n='+encodeURIComponent(n),n);
  },550);
 },{passive:true,capture:true});
 document.addEventListener('touchmove',e=>{if(dl.t&&(e.touches.length>1||Math.hypot(e.touches[0].clientX-dl.x,e.touches[0].clientY-dl.y)>10))stop()},{passive:true,capture:true});
 document.addEventListener('touchend',stop,true);document.addEventListener('touchcancel',stop,true);
 document.addEventListener('contextmenu',e=>{if(pick(e))e.preventDefault()},true);
}
let lastTap={id:0,t:0};
msgs.addEventListener('click',e=>{
 const row=e.target.closest('.mrow');if(!row)return;
 if(lp.on){lp.on=false;return}
 if(row.classList.contains('pending'))return;
 if(e.target.closest('a,button,img,video,audio,.quote,.pv'))return;
 const id=+row.dataset.id,now=Date.now();
 if(lastTap.id===id&&now-lastTap.t<320){lastTap={id:0,t:0};getSelection().removeAllRanges();clearSel();heart(id);return}
 lastTap={id,t:now};
 if(matchMedia('(hover:none)').matches){const was=row.classList.contains('sel');clearSel();if(!was)row.classList.add('sel')}
 setTimeout(keep,0);
});
document.addEventListener('click',e=>{if(!e.target.closest('.mrow'))clearSel()});
