/* ---- live connection ---- */
function connect(){
 if(es){es.onopen=es.onmessage=es.onerror=null;es.close()}
 const me=es=new EventSource('/events?cid='+cid+'&v='+(away()?0:1)+(APP?'&app=1':''));
 lastEv=Date.now();
 me.onopen=()=>{lastEv=Date.now();st.classList.add('on');reconnecting=false;if(opened)sync();opened=true;flushWait=3000;flush();checkAlarm()};
 me.onmessage=e=>{
  lastEv=Date.now();st.classList.add('on');
  let ev;try{ev=JSON.parse(e.data)}catch(_){return}
  if(ev.t==='ka')return;
  if(ev.t==='msg'){
   const near=stick;
   if(add(ev.m)){if(near||ev.m.u===ME.uid)toBottom();else pill.hidden=false;if(ev.m.u!==ME.uid)playDing();readState()}
  }else if(ev.t==='del')remove(ev.id);
  else if(ev.t==='edit'){applyEdit(ev.id,ev.x,ev.e);if(pins.some(p=>p.id===ev.id))loadPins()}
  else if(ev.t==='heart'){const r=rows.get(ev.id);if(r){r._h=ev.h;paintHearts(r)}}
  else if(ev.t==='wipe'){clearAll();lockInput(ev.lock||5);pins=[];paintPins();paintUnread()}
  else if(ev.t==='pins')loadPins();
  else if(ev.t==='sched'){if(schedView)schedView()}
  else if(ev.t==='alarm')showAlarm(ev.a);
  else if(ev.t==='alarm_end'){if(alarmUi&&alarmUi.id===ev.id)alarmUi.close()}
  else if(ev.t==='nick'){document.querySelectorAll('.who,.qwho').forEach(w=>{if(w.dataset.u===ev.u)w.textContent=ev.s});if(ev.u===ME.uid)ME.name=ev.s}
 };
 me.onerror=async()=>{
  st.classList.remove('on');
  try{const r=await fetch('/ping');if(r.status===401){me.close();return relogin()}}catch(_){}
  if(me.readyState===2&&!reconnecting){reconnecting=true;me.close();setTimeout(()=>{reconnecting=false;connect()},3000)}
 };
}
/* a stream that went quiet (sleeping phone, network change, proxy) is replaced and the chat re-synced */
const stale=()=>Date.now()-lastEv>40000;
setInterval(()=>{if(opened&&stale()){st.classList.remove('on');connect()}},10000);
const wake=()=>{if(opened){if(stale())connect();sync();flushWait=3000;flush()}};
addEventListener('online',wake);addEventListener('pageshow',wake);
/* the chat is on screen: its message notifications on this device are read (alarms stay) */
const clearNotes=()=>{if(!document.hidden&&navigator.serviceWorker)navigator.serviceWorker.getRegistration().then(r=>r&&r.getNotifications({tag:'bunnychat'})).then(ns=>(ns||[]).forEach(n=>n.close())).catch(()=>{})};
clearNotes();
document.addEventListener('visibilitychange',()=>{
 if(!document.hidden)appBg=false;
 presence();
 if(!document.hidden){wake();clearNotes();setTimeout(takeShared,0)} // after the gate's listener has decided about a reload
});
/* size the app to what is really visible; also at load and a few times while mobile browsers settle their viewport */
function fit(){
 const h=vv();
 if(Math.abs(innerWidth-vvW)>50){vvW=innerWidth;vvMax=h}  // rotated: forget the old size
 if(h>vvMax)vvMax=h;
 const open=kbdOpen();
 if(wasOpen&&!open&&coarse()&&document.activeElement===ta)ta.blur(); // keyboard dismissed: don't leave the field focused
 wasOpen=open;
 document.body.style.height=h+'px';
 window.scrollTo(0,0);if(stick)toBottom();
}
fit();[60,250,700,1500].forEach(t=>setTimeout(fit,t));
addEventListener('resize',fit);addEventListener('orientationchange',fit);addEventListener('pageshow',fit);
if(window.visualViewport)visualViewport.addEventListener('resize',fit);
/* the fake error page belongs to "opening the app": a PWA that was only suspended wakes up
   without loading the page again, so load it ourselves once the app has been away for a while */
let reloading=false; // set when this page is about to be replaced by the fake error screen: shares wait for the next page
if(ME.gate){
 let away=0;
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden){away=Date.now();return}
  if(away&&Date.now()-away>30000){away=0;reloading=true;location.reload()}
 },true);
 addEventListener('pageshow',e=>{if(e.persisted){reloading=true;location.reload()}});
}
(async()=>{
 const j=await fetchPage();if(!j)return;
 j.msgs.forEach(add);older.hidden=!j.more;empty.hidden=rows.size>0;
 if(!ME.read){readId=0;setRead(lastId()||1)} // nothing recorded yet (new member, or before read positions existed): start here
 for(let n=0;readId&&oldest&&readId<oldest&&n<20;n++){ // the first unread message is older than this page: load up to it
  const k=await fetchPage(oldest,readId);if(!k||!k.msgs.length)break;k.msgs.forEach(add);older.hidden=!k.more;
 }
 const d=placeDivider();
 if(d){d.scrollIntoView({block:'start'});stick=scroller.scrollHeight-scroller.scrollTop-scroller.clientHeight<80;pill.hidden=stick}else toBottom();
 readState();loadPins();upd();connect();pushRefresh();
 outLoad();outbox.forEach(showPending);if(outbox.length){toBottom();flush()}
 if(j.lock>0)lockInput(j.lock);
 takeShared();
})();
/* files / text shared from the system share sheet land in the composer here.
   Browser: the service worker parks them in its cache (name = C in SW_JS). App: the bridge says what was shared and
   serves the files itself at /__appshare/<i>. */
function putShared(text,fs){
 if(text){ta.value=ta.value?ta.value+'\n'+text:text;ta.dispatchEvent(new Event('input'))}
 if(fs.length)addFiles(fs);
 upd();
}
let sharing=false;
async function takeShared(){
 // hidden: the app was just handed a share in the background; it is taken once visible, or by the page after the fake error screen
 if(sharing||reloading||document.hidden)return;sharing=true;
 try{
  if(window.BunnyApp&&BunnyApp.takeShared){
   const s=BunnyApp.takeShared();if(!s)return;
   const meta=JSON.parse(s),fs=[],k=Date.now();
   for(let i=0;i<meta.files.length;i++){const f=meta.files[i];
    try{const r=await fetch('/__appshare/'+i+'?k='+k,{cache:'no-store'});if(r.ok){const b=await r.blob();fs.push(new File([b],f.n||'file',{type:f.t||b.type}))}}catch(_){}}
   if(fs.length<meta.files.length)toast('Some shared files could not be read');
   if(reloading)return;
   putShared(meta.text,fs);
   if(BunnyApp.sharedDone)BunnyApp.sharedDone(); // only now: a reload in between (fake error screen) keeps the share for the next page
   return;
  }
  if(!window.caches)return;
  const c=await caches.open('bunnychat-v3'),mr=await c.match('/__share/meta');
  if(!mr||reloading)return;
  const meta=await mr.json(),fs=[];
  for(let i=0;i<meta.n;i++){const r=await c.match('/__share/'+i);if(r){const b=await r.blob();fs.push(new File([b],decodeURIComponent(r.headers.get('x-name')||'file'),{type:b.type}))}}
  if(reloading)return;
  await c.delete('/__share/meta');for(let i=0;i<meta.n;i++)await c.delete('/__share/'+i);
  try{history.replaceState(null,'','/')}catch(_){}
  putShared(meta.text,fs);
 }catch(_){}finally{sharing=false}
}
window.__shared=takeShared; // the app calls this when something is shared while the chat is already open
