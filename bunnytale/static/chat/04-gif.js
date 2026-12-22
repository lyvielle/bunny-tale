/* ---- GIF picker: GIPHY / Klipy are called straight from this browser, messages keep only a reference (GIPHY: id; Klipy: slug + two image URLs) ---- */
const GN={giphy:'GIPHY',klipy:'Klipy'};
const gp=g=>g&&g.p==='klipy'?'klipy':'giphy';
const KU=/^https:\/\/static\.klipy\.com\/[A-Za-z0-9\/_.\-]{1,200}\.(webp|gif)$/;
const gifOk=g=>{if(!g||typeof g.id!=='string')return false;return gp(g)==='klipy'?/^[A-Za-z0-9_\-]{3,160}$/.test(g.id)&&KU.test(g.u||'')&&KU.test(g.f||''):/^[A-Za-z0-9]{5,32}$/.test(g.id)};
const gifUrl=(id,f)=>'https://media.giphy.com/media/'+id+'/'+f;
const gThumb=g=>gp(g)==='klipy'?g.u:gifUrl(g.id,'200w.gif');
const gFull=g=>gp(g)==='klipy'?g.f:gifUrl(g.id,'giphy.gif');
const gSrc=()=>{let s='';try{s=localStorage.getItem('bc_gsrc')||''}catch(_){}return GPS.includes(s)?s:GPS[0]};
function gifEl(g){
 const box=el('div','gifm'),i=el('img');
 i.alt=g.t||'GIF';i.loading='lazy';i.src=gThumb(g);
 if(g.w&&g.h)i.style.aspectRatio=g.w+'/'+g.h;
 i.onerror=()=>{if(!i._f){i._f=1;i.src=gFull(g)}};
 i.onload=()=>{if(stick)toBottom()};
 i.onclick=()=>lightbox(gFull(g));
 box.appendChild(i);box.appendChild(el('span','via',GN[gp(g)]));return box;
}
let gOff=0,gMore=false,gSeq=0,gBusy=false,gTimer=0,gifStick=true,gTab='recent',gShown='';
function gLabels(){ // search placeholder and credit follow the chosen source
 if(!GP)return;const n=GN[gSrc()];gifq.placeholder='Search '+n;$('#gpw').textContent='Powered by '+n;
}
function setGifSource(s){ // from Settings
 try{localStorage.setItem('bc_gsrc',s)}catch(_){}
 gLabels();gShown='';
 if(!gifp.hidden){gifq.value='';gTab=gRecents().length?'recent':'trending';paintTabs();gShow()}
}
/* desktop: drag the bar on top of the picker (or arrow keys on it) to make it taller or shorter; kept per device */
const gifrs=$('#gifrs'),gMinH=200,gMaxH=()=>Math.max(gMinH,innerHeight-180);
function gifH(h,save){
 h=Math.round(Math.min(gMaxH(),Math.max(gMinH,h)));document.documentElement.style.setProperty('--gifh',h+'px');
 if(save)try{localStorage.setItem('bc_gifh',h)}catch(_){}
 if(gifStick)toBottom();
}
try{const h=+localStorage.getItem('bc_gifh');if(h)gifH(h)}catch(_){}
gifrs.addEventListener('pointerdown',e=>{
 if(e.button)return;e.preventDefault();gifrs.setPointerCapture(e.pointerId);
 const y0=e.clientY,h0=gifp.getBoundingClientRect().height;document.body.classList.add('gifdrag');
 const mv=ev=>gifH(h0+y0-ev.clientY),up=ev=>{gifrs.removeEventListener('pointermove',mv);gifrs.removeEventListener('pointerup',up);gifrs.removeEventListener('pointercancel',up);
  document.body.classList.remove('gifdrag');gifH(h0+y0-ev.clientY,true)};
 gifrs.addEventListener('pointermove',mv);gifrs.addEventListener('pointerup',up);gifrs.addEventListener('pointercancel',up);
});
gifrs.addEventListener('keydown',e=>{const d={ArrowUp:20,ArrowDown:-20}[e.key];if(d){e.preventDefault();gifH(gifp.getBoundingClientRect().height+d,true)}});
function setGif(open){
 if(open&&gifp.hidden)gifStick=stick;
 gifp.hidden=!open;document.body.classList.toggle('gifopen',open);
 if(gifStick)toBottom();
}
/* recent / frequent GIFs: kept on this device only (no provider request needed to show them); the picker lists those of the chosen source */
const gAll=()=>{try{const a=JSON.parse(localStorage.getItem('bc_gifs')||'[]');return Array.isArray(a)?a.filter(gifOk):[]}catch(_){return[]}};
const gRecents=()=>gAll().filter(x=>gp(x)===gSrc());
function recordGif(g){
 try{
  const a=gAll(),x=a.find(y=>y.id===g.id&&gp(y)===gp(g));
  if(x){x.n=(x.n||1)+1;x.ts=Date.now();x.w=g.w;x.h=g.h;x.t=g.t}else a.push({...g,n:1,ts:Date.now()});
  a.sort((p,q)=>((q.n||1)-(p.n||1))||(q.ts-p.ts));
  localStorage.setItem('bc_gifs',JSON.stringify(a.slice(0,60)));gShown='';
 }catch(_){}
}
function gifBtn(g,src,fb){
 const b=el('button','gi'),i=el('img');b.type='button';b.title=g.t||'';
 i.loading='lazy';i.alt=g.t||'GIF';i.src=src;if(g.w&&g.h)i.style.aspectRatio=g.w+'/'+g.h;
 if(fb)i.onerror=()=>{if(!i._f){i._f=1;i.src=fb}};
 b.appendChild(i);b.onclick=()=>sendGif(g);return b;
}
let gCols=[],gColH=[],gSeen=new Set();
function gReset(){ // empty grid with fresh columns (3 on wide screens, else 2)
 gifin.replaceChildren();gCols=[];gColH=[];gSeen=new Set();
 const n=gifg.clientWidth>=480?3:2;
 for(let i=0;i<n;i++){const c=el('div','gcol');gifin.appendChild(c);gCols.push(c);gColH.push(0)}
}
function gAppend(id,b,w,h){ // new items go to the shortest column; nothing already shown ever moves
 if(gSeen.has(id))return false;gSeen.add(id);
 let k=0;for(let i=1;i<gColH.length;i++)if(gColH[i]<gColH[k])k=i;
 gCols[k].appendChild(b);gColH[k]+=(w&&h)?h/w:1;return true;
}
function renderRecent(){
 gSeq++;gBusy=false;gOff=0;gMore=false;gShown='recent';
 gReset();gifmsg.textContent='';
 const a=gRecents();
 a.forEach(x=>{const g={id:x.id,w:x.w,h:x.h,t:x.t};if(gp(x)==='klipy'){g.p='klipy';g.u=x.u;g.f=x.f}gAppend(x.id,gifBtn(g,gThumb(g),gFull(g)),x.w,x.h)});
 if(!a.length)gifmsg.textContent='Nothing here yet. The GIFs you send show up here.';
}
function paintTabs(){
 const q=gifq.value.trim().length>=2;
 $('#tabr').classList.toggle('on',!q&&gTab==='recent');$('#tabt').classList.toggle('on',!q&&gTab==='trending');
}
function gShow(){ // search when there is a query, otherwise the selected tab
 const q=gifq.value.trim();paintTabs();
 if(q.length>=2){gLoad(true);return}
 if(q.length===1)return;
 if(gTab==='recent')renderRecent();else gLoad(true);
}
function setTab(t){gTab=t;gifq.value='';gShow()}
async function gLoad(reset){
 if(!GP||(gBusy&&!reset))return;
 const q=gifq.value.trim(),src=gSrc(),P=GS[src],N=GN[src];
 if(q&&q.length<2)return;
 const seq=++gSeq;
 if(reset){gOff=0;gMore=false;gReset();gShown=q?'search':'trending'}
 gifmsg.textContent='';gBusy=true;
 try{
  let u;
  if(src==='klipy'){ // gOff counts pages here
   u=new URL('https://api.klipy.com/api/v1/'+encodeURIComponent(P.key)+'/gifs/'+(q?'search':'trending'));
   u.searchParams.set('per_page','24');u.searchParams.set('page',String(gOff+1));u.searchParams.set('rating',P.rating);
  }else{
   u=new URL('https://api.giphy.com/v1/gifs/'+(q?'search':'trending'));
   u.searchParams.set('api_key',P.key);u.searchParams.set('limit','24');u.searchParams.set('offset',String(gOff));u.searchParams.set('rating',P.rating);
  }
  if(q)u.searchParams.set('q',q);
  const r=await fetch(u);
  if(seq!==gSeq)return;
  if(r.status===429){gShown='';gifmsg.textContent=N+' request limit reached for now. Try again later.';return}
  if(!r.ok){gShown='';gifmsg.textContent=N+' did not answer ('+r.status+').';return}
  const j=await r.json();if(seq!==gSeq)return;
  let n=0;
  if(src==='klipy'){
   const L=(j.data&&j.data.data)||[];n=L.length;
   L.forEach(d=>{
    const F=d.file||d.files||{},pick=s=>{const v=F[s];return v&&(v.webp||v.gif)};
    const t=pick('sm')||pick('md')||pick('hd'),f=pick('hd')||pick('md')||t;
    if(!t||!f)return;
    const g={p:'klipy',id:d.slug,u:t.url,f:f.url,w:+t.width||200,h:+t.height||200,t:(d.title||'').slice(0,100)};
    if(!gifOk(g))return;
    gAppend(g.id,gifBtn(g,g.u,g.f),g.w,g.h);
   });
   gOff++;gMore=!!(j.data&&j.data.has_next)&&n>0;
  }else{
   (j.data||[]).forEach(d=>{
    const f=d.images&&d.images.fixed_width;if(!f||!gifOk({id:d.id}))return;
    const b=el('button','gi'),i=el('img');b.type='button';b.title=d.title||'';
    i.loading='lazy';i.alt=d.title||'GIF';i.src=f.url;if(f.width&&f.height)i.style.aspectRatio=f.width+'/'+f.height;
    b.appendChild(i);b.onclick=()=>sendGif({id:d.id,w:+f.width||200,h:+f.height||200,t:(d.title||'').slice(0,100)});gAppend(d.id,b,+f.width,+f.height);
   });
   n=(j.data||[]).length;gOff+=n;gMore=gOff<((j.pagination&&j.pagination.total_count)||0);
  }
  if(!gifin.querySelector('.gi'))gifmsg.textContent='No GIFs found.';
 }catch(_){if(seq===gSeq){gShown='';gifmsg.textContent='Could not reach '+N+'.'}}
 finally{if(seq===gSeq)gBusy=false}
}
function sendGif(g){
 if(locked)return;
 enqueue({text:'',reply:reply?reply.id:null,q:reply?{s:reply.s,t:reply.t}:null,gif:g,media:[]});
 setReply(null);setGif(false);
}
if(GP){
 gLabels();
 const toggleGif=()=>{
  const open=gifp.hidden;setGif(open);if(!open)return;
  if(!gifq.value.trim()){gTab=gRecents().length?'recent':'trending';paintTabs();if(gShown!==gTab)gShow()}else paintTabs();
  if(!coarse())gifq.focus();
 };
 $('#mgif').onclick=()=>{amenu.hidden=true;toggleGif()};
 $('#gifx').onclick=()=>setGif(false);
 gifq.addEventListener('input',()=>{paintTabs();clearTimeout(gTimer);gTimer=setTimeout(gShow,500)});
 $('#tabr').onclick=()=>setTab('recent');$('#tabt').onclick=()=>setTab('trending');
 gifg.addEventListener('scroll',()=>{if(gifg.scrollTop+gifg.clientHeight>gifg.scrollHeight-200&&gMore)gLoad(false)});
 addEventListener('keydown',e=>{if(e.key==='Escape'&&!gifp.hidden)setGif(false)});
}
