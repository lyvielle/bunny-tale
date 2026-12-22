/* ---- alarms: wake someone up; ringing here only when they have no Android app (the app rings full screen) ---- */
let alarmCool=0,alarmUi=null,actx=null;
const unlockAudio=()=>{try{if(!actx)actx=new (window.AudioContext||window.webkitAudioContext)();if(actx.state==='suspended')actx.resume()}catch(_){}};
addEventListener('pointerdown',unlockAudio,true);addEventListener('keydown',unlockAudio,true);
function alarmBeep(){
 if(!actx)unlockAudio();if(!actx)return;
 try{if(actx.state==='suspended')actx.resume();const t=actx.currentTime;
  [0,.22,.44].forEach(d=>{const o=actx.createOscillator(),g=actx.createGain();o.type='square';o.frequency.value=880;
   g.gain.setValueAtTime(.0001,t+d);g.gain.exponentialRampToValueAtTime(.2,t+d+.01);g.gain.exponentialRampToValueAtTime(.0001,t+d+.16);
   o.connect(g);g.connect(actx.destination);o.start(t+d);o.stop(t+d+.18)})}catch(_){}
}
function pickMember(ts){
 return new Promise(res=>{
  const o=el('div','modal'),c=el('div','mcard'),l=el('div','mlist'),a=el('div','macts'),no=el('button','btn ghost','Cancel');no.type='button';
  const k=e=>{if(e.key==='Escape')done(null)},done=v=>{o.remove();removeEventListener('keydown',k);res(v)};
  ts.forEach(t=>{const b=el('button','btn ghost');b.type='button';b.appendChild(svg('user'));b.appendChild(el('span','',t.n));b.onclick=()=>done(t);l.appendChild(b)});
  no.onclick=()=>done(null);o.onclick=e=>{if(e.target===o)done(null)};addEventListener('keydown',k);
  c.appendChild(el('h3','','Send an alarm'));c.appendChild(el('p','','Who do you want to wake?'));c.appendChild(l);a.appendChild(no);c.appendChild(a);o.appendChild(c);document.body.appendChild(o);
 });
}
async function sendAlarm(){
 const w=Math.ceil((alarmCool-Date.now())/1000);
 if(w>0)return toast('Please wait '+w+' s before sending another alarm');
 const r=await fetch('/alarm/targets');if(r.status===401)return relogin();
 if(!r.ok)return toast(await r.text()||'Could not load the members');
 const ts=await r.json();
 if(!ts.length)return toast('Nobody to wake yet: the others have to open Bunny Tale once first.');
 const t=ts.length===1?ts[0]:await pickMember(ts);if(!t)return;
 if(!await confirmBox('Wake '+t.n+' with an alarm?','Their phone (or browser) rings until they snooze or dismiss it, for at most 1:30.','Send alarm'))return;
 const s=await fetch('/alarm/send',{method:'POST',headers:JH,body:JSON.stringify({to:t.u})});
 if(s.status===401)return relogin();
 if(!s.ok)return toast(await s.text()||'Could not send the alarm');
 alarmCool=Date.now()+((await s.json()).cool||30)*1000;
}
$('#malarm').onclick=()=>{amenu.hidden=true;sendAlarm()};
function showAlarm(a){
 if(!a||a.to!==ME.uid)return;
 if(alarmUi){if(alarmUi.id===a.id)return;alarmUi.close()}
 const o=el('div','modal alarm'),c=el('div','mcard acard'),ic=el('div','aico'),acts=el('div','macts asnz'),
  dm=el('button','btn adis','Dismiss');dm.type='button';
 ic.appendChild(svg('alarm'));c.appendChild(ic);c.appendChild(el('h3','','Alarm'));c.appendChild(el('p','',a.from+' is trying to wake you'));
 c.appendChild(el('div','alab','Snooze'));
 [[5,'5 min'],[10,'10 min'],[30,'30 min'],[60,'1 h']].forEach(([n,l])=>{const b=el('button','btn ghost',l);b.type='button';b.onclick=()=>answer('snooze',n);acts.appendChild(b)});
 c.appendChild(acts);c.appendChild(dm);o.appendChild(c);document.body.appendChild(o);
 const title=document.title;let flip=0;
 const ring=()=>{alarmBeep();try{if(navigator.vibrate)navigator.vibrate([500,300,500])}catch(_){}document.title=(flip^=1)?'⏰ Alarm!':title};
 ring();const iv=setInterval(ring,1400),to=setTimeout(()=>answer('timeout'),(a.left||90)*1000);
 const close=()=>{clearInterval(iv);clearTimeout(to);o.remove();document.title=title;try{if(navigator.vibrate)navigator.vibrate(0)}catch(_){}if(alarmUi&&alarmUi.id===a.id)alarmUi=null};
 const answer=async(act,mins)=>{close();
  const r=await fetch('/alarm/respond',{method:'POST',headers:JH,body:JSON.stringify({id:a.id,ring:a.ring,action:act,mins})}).catch(()=>null);
  if(act!=='timeout'&&r&&!r.ok&&r.status!==410)toast(await r.text()||'Could not answer the alarm')};
 dm.onclick=()=>answer('dismiss');
 alarmUi={id:a.id,close};
 fetch('/alarm/respond',{method:'POST',headers:JH,body:JSON.stringify({id:a.id,ring:a.ring,action:'ring'})}).catch(()=>{});
}
async function checkAlarm(){try{const r=await fetch('/alarm/active');if(r.ok)showAlarm(await r.json())}catch(_){}}
