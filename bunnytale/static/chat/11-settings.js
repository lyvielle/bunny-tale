/* ---- settings ---- */
function switchRow(title,desc,checked,change,first){
 const r=el('div','srow'+(first?' first':'')),t=el('div','tx'),lab=el('label','sw'),i=el('input'),k=el('i');
 i.type='checkbox';i.checked=checked;
 t.appendChild(el('b','',title));t.appendChild(el('span','ds',desc));
 lab.appendChild(i);lab.appendChild(k);r.appendChild(t);r.appendChild(lab);
 i.onchange=async()=>{i.disabled=true;try{i.checked=await change(i.checked)}catch(_){i.checked=!i.checked}i.disabled=false};
 return r;
}
function settings(){
 const o=el('div','modal'),c=el('div','mcard set');
 const k=e=>{if(e.key==='Escape')close()},close=()=>{o.remove();removeEventListener('keydown',k)};
 c.appendChild(el('h3','','Settings'));
 const nr=el('div','srow col first'),f=el('div','nrow'),inp=el('input'),sv=el('button','btn','Save');
 inp.value=ME.name;inp.maxLength=24;inp.placeholder='Nickname';inp.autocomplete='off';sv.type='button';
 sv.onclick=async()=>{sv.disabled=true;const n=await saveNick(inp.value);if(n!==null)inp.value=n;sv.disabled=false};
 inp.onkeydown=e=>{if(e.key==='Enter')sv.click()};
 nr.appendChild(el('b','','Nickname'));f.appendChild(inp);f.appendChild(sv);nr.appendChild(f);
 nr.appendChild(el('span','ds','Leave empty to use your default name.'));c.appendChild(nr);
 if(canPush)c.appendChild(switchRow('Notifications','Get notified about new messages while you are not looking at the chat.',pushOn,on=>pushSet(on)));
 else{const r=el('div','srow');const t=el('div','tx');t.appendChild(el('b','','Notifications'));t.appendChild(el('span','ds','Not available here. On iPhone, add the app to your home screen first.'));r.appendChild(t);c.appendChild(r)}
 if(window.BunnyApp&&BunnyApp.fullScreenOk&&!BunnyApp.fullScreenOk()){ // Android 14+: without this permission an alarm can't wake the screen
  const r=el('div','srow col'),b=el('button','btn','Open settings');
  r.appendChild(el('b','','⚠ Alarms can\'t wake your screen'));
  r.appendChild(el('span','ds','Full-screen notifications are not allowed for Bunny Tale. When your phone is locked, an alarm only shows a small notification.'));
  b.type='button';b.onclick=()=>BunnyApp.openFullScreenSettings();r.appendChild(b);c.appendChild(r);
 }
 if(ding){
  const vr=el('div','srow col vol'),top=el('div','vtop'),pct=el('span','ds'),rg=el('input');
  rg.type='range';rg.min=0;rg.max=100;rg.step=5;rg.value=sndVol();rg.setAttribute('aria-label','Message sound volume');
  const show=()=>{pct.textContent=rg.value+' %'};show();vr.hidden=!sndOn();
  top.appendChild(el('b','','Volume'));top.appendChild(pct);vr.appendChild(top);vr.appendChild(rg);
  if(window.BunnyApp&&BunnyApp.ding)vr.appendChild(el('span','ds','Relative to your phone\'s notification volume.'));
  rg.oninput=show;rg.onchange=()=>{try{localStorage.setItem('bc_vol',rg.value)}catch(_){}playDing(true)}; // a preview on release
  c.appendChild(switchRow('Message sound','Play a sound when a message from someone else arrives while the app is open.',sndOn(),async on=>{try{localStorage.setItem('bc_snd',on?'1':'0')}catch(_){}vr.hidden=!on;if(on)playDing(true);return on}));
  c.appendChild(vr);
 }
 c.appendChild(switchRow('Link previews','Show cards for links. The server fetches them for you; a player only loads, straight from its site, when you tap it.',pvOn(),async on=>{try{localStorage.setItem('bc_pv',on?'1':'0')}catch(_){}return on}));
 c.appendChild(switchRow('Auto-collapse embeds','Link cards start collapsed. Tap a card\'s header to open or close it.',pvCol(),async on=>{try{localStorage.setItem('bc_pvc',on?'1':'0')}catch(_){}return on}));
 if(GPS.length>1){
  const gr=el('div','srow col'),gb=el('div','nrow'),cur=gSrc(),bs={};
  gr.appendChild(el('b','','GIF source'));
  GPS.forEach(s=>{const b=el('button',s===cur?'btn sm':'btn ghost sm',GN[s]);b.type='button';bs[s]=b;
   b.onclick=()=>{setGifSource(s);GPS.forEach(x=>bs[x].className=x===s?'btn sm':'btn ghost sm')};gb.appendChild(b)});
  gr.appendChild(gb);gr.appendChild(el('span','ds','Where the GIF picker gets its GIFs, on this device only.'));c.appendChild(gr);
 }
 c.appendChild(switchRow('Fake error screen','Show a fake "502 Bad Gateway" page whenever this device opens the app. To continue: tap the left side, then the right side, then hold the icon.',!!ME.gate,async on=>{
  const r=await fetch('/gate/setting',{method:'POST',headers:JH,body:JSON.stringify({on})});
  if(r.status===401){relogin();return !on}
  if(!r.ok){toast('Could not change this setting');return !on}
  ME.gate=on;return on;
 }));
 const lr=el('div','srow'),lt=el('div','tx'),lb=el('button','btn ghost sm danger','Leave');lb.type='button';
 lt.appendChild(el('b','','Leave chat'));lt.appendChild(el('span','ds','Sign out everywhere and remove this account from the members, so it no longer shows up for alarms. Its messages stay. Signing in again rejoins.'));
 lr.appendChild(lt);lr.appendChild(lb);c.appendChild(lr);
 lb.onclick=async()=>{
  if(!await confirmBox('Leave the chat?','This account is signed out on all devices and removed from the member list.','Leave'))return;
  const r=await fetch('/leave',{method:'POST'});
  if(r.status===401)return relogin();
  if(!r.ok)return toast(await r.text()||'Could not leave the chat');
  try{localStorage.removeItem('fcmTok')}catch(_){}
  location.href='/login';
 };
 const a=el('div','macts'),done=el('button','btn ghost','Done');done.type='button';done.onclick=close;a.appendChild(done);
 const w=el('div','srow');w.appendChild(a);w.style.justifyContent='flex-end';c.appendChild(w);
 o.onclick=e=>{if(e.target===o)close()};addEventListener('keydown',k);o.appendChild(c);document.body.appendChild(o);
}
$('#setb').onclick=settings;
