/* ---- header actions ---- */
async function saveNick(v){
 const r=await fetch('/nick',{method:'POST',headers:JH,body:JSON.stringify({nick:v})});
 if(r.status===401){relogin();return null}
 if(!r.ok){toast(await r.text()||'Could not change nickname');return null}
 ME.name=(await r.json()).name;return ME.name;
}
async function wipe(){
 if(!await confirmBox('Wipe chat?','This permanently deletes all messages and media for everyone. It cannot be undone.','Yes, wipe'))return;
 const b=$('#wipeb');b.disabled=true;
 try{
  const r=await fetch('/wipe',{method:'POST'});
  if(r.status===401)return relogin();
  if(!r.ok)return toast(await r.text()||'Wipe failed');
  clearAll();lockInput(5);
 }finally{b.disabled=false}
}
$('#wipeb').onclick=wipe;

/* ---- push notifications (opt-in) ---- */
const APP=window.BunnyApp||null; // set by the Android app
const canPush=APP?!!ME.fcm:('serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window&&!!ME.vapid);
const u8=s=>Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-s.length%4)%4)),c=>c.charCodeAt(0));
let pushOn=false;
let fcmTok=null;
const fcmMsgs=()=>{try{return localStorage.getItem('fcmOn')==='1'}catch(_){return false}};
/* the app always registers its FCM token: alarms reach it even with notifications off (msgs:false) */
window.__fcm=t=>{fcmTok=t;try{localStorage.setItem('fcmTok',t)}catch(_){}
 fetch('/push/fcm',{method:'POST',headers:JH,body:JSON.stringify({token:t,msgs:fcmMsgs()})}).then(async r=>{if(!r.ok)console.warn('FCM registration failed',r.status,await r.text())}).catch(()=>{})};
if(APP){$('#logoutb').addEventListener('click',e=>{ // a signed-out phone must not ring or get notifications for this account
 const t=fcmTok||localStorage.getItem('fcmTok');if(!t)return;e.preventDefault();
 fetch('/push/fcm',{method:'POST',headers:JH,keepalive:true,body:JSON.stringify({token:t,off:true})}).catch(()=>{}).finally(()=>{location.href='/logout'})})}
/* presence: a visible page sends a heartbeat; the server only treats the chat as open while heartbeats arrive.
   In the app, the activity tells the page when it goes to the background (WebViews don't always report that). */
let appBg=false;
const away=()=>document.hidden||appBg;
const presence=()=>fetch('/presence',{method:'POST',headers:JH,keepalive:true,body:JSON.stringify({cid,visible:!away(),app:!!APP})}).catch(()=>{});
setInterval(()=>{if(!away())presence()},20000);
addEventListener('pagehide',()=>{appBg=true;presence()});
window.__appVis=v=>{appBg=!v;presence();if(v)wake()};
async function pushRefresh(){
 if(!canPush)return false;
 if(APP){pushOn=fcmMsgs();if(APP.setMessages)APP.setMessages(pushOn);APP.requestToken();return pushOn}
 const reg=await navigator.serviceWorker.ready,sub=await reg.pushManager.getSubscription();
 pushOn=!!sub&&Notification.permission==='granted';
 if(pushOn)fetch('/push/subscribe',{method:'POST',headers:JH,body:JSON.stringify(sub.toJSON())}).catch(()=>{}); // keeps the server in sync
 return pushOn;
}
async function pushSet(want){ // returns the state that is really active afterwards
 if(APP){
  try{localStorage.setItem('fcmOn',want?'1':'0')}catch(_){}
  if(APP.setMessages)APP.setMessages(want);APP.requestToken(); // re-registers with the new setting
  return pushOn=want;
 }
 const reg=await navigator.serviceWorker.ready;let sub=await reg.pushManager.getSubscription();
 if(!want){
  if(sub){
   await fetch('/push/unsubscribe',{method:'POST',headers:JH,body:JSON.stringify({endpoint:sub.endpoint})}).catch(()=>{});
   await sub.unsubscribe();
  }
  return pushRefresh();
 }
 if(Notification.permission==='denied'){toast('Notifications are blocked for this site in your browser settings');return pushRefresh()}
 if(await Notification.requestPermission()!=='granted')return pushRefresh();
 try{
  sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:u8(ME.vapid)});
  const r=await fetch('/push/subscribe',{method:'POST',headers:JH,body:JSON.stringify(sub.toJSON())});
  if(!r.ok){await sub.unsubscribe();throw new Error(await r.text())}
 }catch(e){toast('Could not turn on notifications')}
 return pushRefresh();
}
