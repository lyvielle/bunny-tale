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
/* "Send an alarm": confirm waking the other member (with more members, pick one first), or Schedule one for a time */
let schedView=null; // set while the schedule list is open: the live 'sched' event refreshes it
const hm=d=>String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
const dayLabel=d=>d.toDateString()===new Date().toDateString()?'Today':d.toLocaleDateString([],{weekday:'short',day:'numeric',month:'short'});
const fmtAt=t=>{const d=new Date(t);return dayLabel(d)+', '+d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})};
async function sendAlarm(){
 const r=await fetch('/alarm/targets');if(r.status===401)return relogin();
 if(!r.ok)return toast(await r.text()||'Could not load the members');
 const ts=await r.json(),others=ts.filter(t=>!t.me);
 const o=el('div','modal'),c=el('div','mcard');o.appendChild(c);
 const k=e=>{if(e.key==='Escape')close()},close=()=>{o.remove();removeEventListener('keydown',k);schedView=null};
 o.onclick=e=>{if(e.target===o)close()};addEventListener('keydown',k);document.body.appendChild(o);
 const btn=(t,cls,fn,icon)=>{const b=el('button','btn '+cls);b.type='button';if(icon)b.appendChild(svg(icon));if(t)b.appendChild(el('span','',t));b.onclick=fn;return b};
 const acts=(...bs)=>{const a=el('div','macts');bs.forEach(b=>a.appendChild(b));c.appendChild(a);return bs[bs.length-1]};
 const confirm=t=>{
  schedView=null;c.className='mcard';c.replaceChildren(el('h3','','Wake '+t.n+' with an alarm?'),el('p','','Their phone (or browser) rings until they snooze or dismiss it, for at most 1:30.'));
  c.appendChild(btn('Schedule for later','ghost wide',()=>sched(t),'clock')); // its own row: three buttons don't fit a phone
  acts(btn('Cancel','ghost',close),btn('Send alarm','red',async()=>{
   const w=Math.ceil((alarmCool-Date.now())/1000);if(w>0)return toast('Please wait '+w+' s before sending another alarm');
   close();
   const s=await fetch('/alarm/send',{method:'POST',headers:JH,body:JSON.stringify({to:t.u})});
   if(s.status===401)return relogin();
   if(!s.ok)return toast(await s.text()||'Could not send the alarm');
   alarmCool=Date.now()+((await s.json()).cool||30)*1000;
  })).focus();
 };
 const start=()=>{
  if(others.length===1)return confirm(others[0]);
  schedView=null;c.className='mcard';c.replaceChildren(el('h3','','Send an alarm'));
  if(others.length){c.appendChild(el('p','','Who do you want to wake?'));const l=el('div','mlist');others.forEach(t=>l.appendChild(btn(t.n,'ghost',()=>confirm(t),'user')));c.appendChild(l)}
  else c.appendChild(el('p','','Nobody else to wake yet: the others have to open Bunny Tale once first. You can still schedule an alarm for yourself.'));
  c.appendChild(btn('Schedule for later','ghost wide',()=>sched(),'clock'));acts(btn('Cancel','ghost',close));
 };
 const sched=pre=>{
  c.className='mcard set';c.replaceChildren(el('h3','','Schedule an alarm'));
  c.appendChild(el('p','','It rings at this time for everyone you pick, like an alarm sent right then.'));
  const row=el('div','whenrow'),day=el('select'),when=el('input');when.type='time';day.setAttribute('aria-label','Day');when.setAttribute('aria-label','Time');
  for(let i=0;i<30;i++){const d=new Date();d.setDate(d.getDate()+i);const op=el('option','',dayLabel(d));op.value=i;day.appendChild(op)} // the server takes up to 30 days ahead
  const d0=new Date(Date.now()+3600000);d0.setMinutes(0,0,0);day.value=d0.getDate()===new Date().getDate()?0:1;when.value=hm(d0); // the next full hour
  const atOf=()=>{if(!when.value)return 0;const [h,m]=when.value.split(':').map(Number),d=new Date();d.setDate(d.getDate()+ +day.value);d.setHours(h,m,0,0);return d.getTime()};
  const lim=()=>{when.min=day.value==='0'?hm(new Date(Date.now()+60000)):'';if(when.min&&when.value&&when.value<when.min)when.value=when.min}; // today: not before the next minute
  day.onchange=when.onchange=lim;lim();
  row.appendChild(day);row.appendChild(when);c.appendChild(row);
  const picks=el('div','mpicks'),chosen=new Set();
  const go=btn('Schedule','',async()=>{
   lim();const at=atOf();
   if(!(at>Date.now()))return toast('Pick a time later than now');
   go.disabled=true;
   const q=await fetch('/alarm/sched',{method:'POST',headers:JH,body:JSON.stringify({at,to:[...chosen]})}).catch(()=>null);
   go.disabled=!chosen.size;
   if(!q)return toast('Could not reach the server');
   if(q.status===401)return relogin();
   if(!q.ok)return toast(await q.text()||'Could not schedule the alarm');
   paint(await q.json());
  });go.disabled=true;
  ts.forEach(t=>{const lb=el('label','gopt mpick'),cb=el('input');cb.type='checkbox';
   if(pre?t.u===pre.u:others.length===0&&t.me){cb.checked=true;chosen.add(t.u)}
   cb.onchange=()=>{cb.checked?chosen.add(t.u):chosen.delete(t.u);go.disabled=!chosen.size};
   lb.appendChild(cb);lb.appendChild(document.createTextNode(t.me?'You':t.n));picks.appendChild(lb)});
  go.disabled=!chosen.size;c.appendChild(picks);acts(btn('Back','ghost',pre&&others.length===1?()=>confirm(pre):start),go);
  const list=el('div','slist');c.appendChild(list);
  const paint=xs=>{
   list.replaceChildren();if(!xs.length)return;list.appendChild(el('div','alab','Scheduled'));
   xs.forEach(x=>{const row=el('div','srow'),tx=el('div','tx');
    tx.appendChild(el('b','',fmtAt(x.at)));
    tx.appendChild(el('span','ds',(x.mine?'':'From '+x.by+' · ')+'For '+x.to.map(t=>t.me?'you':t.n).join(', ')));
    const no=btn('','ghost sm',async()=>{
     const q=await fetch('/alarm/sched/cancel',{method:'POST',headers:JH,body:JSON.stringify({id:x.id})}).catch(()=>null);
     if(q&&q.status===401)return relogin();
     if(q&&(q.ok||q.status===404))return schedView&&schedView();
     toast(q?await q.text()||'Could not cancel the alarm':'Could not reach the server');
    },'x');no.title=x.mine?'Cancel this alarm':'Don\'t wake me';
    row.appendChild(tx);row.appendChild(no);list.appendChild(row)});
  };
  schedView=async()=>{try{const q=await fetch('/alarm/sched');if(q.ok)paint(await q.json())}catch(_){}};schedView();
 };
 start();
}
$('#malarm').onclick=()=>{amenu.hidden=true;sendAlarm()};
function showAlarm(a){
 if(!a||a.to!==ME.uid)return;
 if(alarmUi){if(alarmUi.id===a.id)return;alarmUi.close()}
 const o=el('div','modal alarm'),c=el('div','mcard acard'),ic=el('div','aico'),acts=el('div','macts asnz'),
  dm=el('button','btn adis','Dismiss');dm.type='button';
 ic.appendChild(svg('alarm'));c.appendChild(ic);c.appendChild(el('h3','','Alarm'));c.appendChild(el('p','',a.line||a.from+' is trying to wake you'));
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
