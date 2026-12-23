/* ---- dialogs ---- */
function confirmBox(title,text,ok,cls){
 return new Promise(res=>{
  const o=el('div','modal'),c=el('div','mcard'),a=el('div','macts'),no=el('button','btn ghost','Cancel'),yes=el('button','btn '+(cls==null?'red':cls),ok);
  no.type=yes.type='button';
  const k=e=>{if(e.key==='Escape')done(false)};
  const done=v=>{o.remove();removeEventListener('keydown',k);res(v)};
  no.onclick=()=>done(false);yes.onclick=()=>done(true);o.onclick=e=>{if(e.target===o)done(false)};
  addEventListener('keydown',k);
  c.appendChild(el('h3','',title));c.appendChild(el('p','',text));a.appendChild(no);a.appendChild(yes);c.appendChild(a);o.appendChild(c);
  document.body.appendChild(o);yes.focus();
 });
}

/* ---- image viewer: wheel zoom at the cursor, drag to move, double-click, pinch. A photo group is a strip:
   the neighbours sit beside the current photo and follow the drag; a short drag springs back (arrows / keys on desktop) ---- */
function lightbox(url,name,list,at){
 list=list||[{url,n:name||''}];let cur=at||0,cnt=null,pv=null,nx=null;
 const o=el('div','lb ld'),x=el('button','btn ghost sm lbx'),last=list.length-1,GAP=24;x.type='button';x.appendChild(svg('x'));
 let s=1,fit=1,tx=0,ty=0,drag=0,moved=0,pd=0,multi=false,busy=false,vx=0,lt=0,t0=null;const P=new Map();
 const W=()=>o.clientWidth,H=()=>o.clientHeight,fitOf=q=>Math.min(1,W()*.9/q.nw,H()*.86/q.nh); // a margin all around, like a card
 // every photo loads at once (the group's cards already have most of them cached), so swiping never waits
 const S=list.map((it,k)=>{const v=!!it.v,e=el(v?'video':'img'),q={i:e,nw:0,nh:0,k,v};e.dataset.n=it.n;if(it.r)e.dataset.r=it.r;
  const ok=()=>{q.nw=(v?e.videoWidth:e.naturalWidth)||640;q.nh=(v?e.videoHeight:e.naturalHeight)||360;if(!v)e.decode().catch(()=>{});if(k===cur)center();else place()};
  if(v){e.controls=true;e.playsInline=true;e.preload='metadata';e.onloadedmetadata=ok}else{e.draggable=false;e.decoding='async';e.onload=ok}
  e.onerror=()=>{if(k===cur)o.classList.remove('ld')};
  e.src=it.url+(v&&window.BunnyApp?'#t=0.1':'');o.appendChild(e);return q});
 o.appendChild(x);
 if(last){cnt=el('div','lbc');o.appendChild(cnt);
  [pv,nx]=[['lbp',-1],['lbn',1]].map(([c,d])=>{const b=el('button','btn ghost sm '+c);b.type='button';b.appendChild(svg('chev'));b.onclick=()=>go(cur+d);o.appendChild(b);return b})}
 document.body.appendChild(o);
 const gal=()=>last>0&&s<=fit*1.05; // not zoomed in: a horizontal drag moves the strip
 /* laid out at the size it is shown and only moved: a phone photo scaled down from full size makes a layer
    phones can't keep drawn (half-drawn photo, black tiles while dragging, lag) */
 const put=(q,x,y,sc)=>{const t=q.i.style;t.width=q.nw*sc+'px';t.height=q.nh*sc+'px';t.transform='translate('+x+'px,'+y+'px)'};
 const place=()=>S.forEach(q=>{const d=q.k-cur;q.i.hidden=Math.abs(d)>1;if(d&&q.nw){const f=fitOf(q);put(q,(W()-q.nw*f)/2+d*(W()+GAP)+drag,(H()-q.nh*f)/2,f)}});
 const apply=()=>{const c=S[cur];if(c.nw)put(c,tx+drag,ty,s);place()};
 const clamp=()=>{const c=S[cur],w=c.nw*s,h=c.nh*s,m=60;
  tx=w<=W()?(W()-w)/2:Math.min(Math.max(tx,W()-w-m),m);ty=h<=H()?(H()-h)/2:Math.min(Math.max(ty,H()-h-m),m)};
 const center=()=>{const c=S[cur];o.classList.toggle('ld',!c.nw);if(cnt){cnt.textContent=(cur+1)+' / '+list.length;pv.disabled=!cur;nx.disabled=cur===last}
  if(!c.nw){place();return}fit=fitOf(c);s=fit;tx=(W()-c.nw*s)/2;ty=(H()-c.nh*s)/2;apply()};
 const zoomAt=(cx,cy,ns)=>{if(!S[cur].nw||S[cur].v)return; /* videos don't zoom */ns=Math.min(Math.max(ns,fit),Math.max(fit*8,2));const r=ns/s;tx=cx-(cx-tx)*r;ty=cy-(cy-ty)*r;s=ns;clamp();apply()};
 const settle=dir=>{ // dir 1 / -1: slide to the next / previous photo, 0: spring back
  busy=true;o.classList.add('anim');drag=-dir*(W()+GAP);apply();
  setTimeout(()=>{o.classList.remove('anim');cur+=dir;drag=0;busy=false;center();S.forEach(q=>{if(q.v&&q.k!==cur)q.i.pause()})},230)};
 const go=n=>{if(!busy&&n>=0&&n<=last&&n!==cur){if(s>fit*1.05)center();settle(n-cur)}};
 const pos=e=>{const r=o.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top]};
 const k=e=>{if(e.key==='Escape')close();else if(e.key==='ArrowLeft')go(cur-1);else if(e.key==='ArrowRight')go(cur+1)},close=()=>{o.remove();removeEventListener('keydown',k);removeEventListener('resize',onr)};
 const onr=()=>{if(S[cur].nw){const z=s/fit;center();if(z>1.001)zoomAt(W()/2,H()/2,fit*z)}else place()};
 center();
 o.addEventListener('wheel',e=>{e.preventDefault();if(busy)return;const [cx,cy]=pos(e),d=e.deltaMode===1?e.deltaY*16:e.deltaY;zoomAt(cx,cy,s*Math.exp(-d*.0015))},{passive:false});
 o.addEventListener('dblclick',e=>{if(busy||S[cur].v||e.target.closest('button'))return;const [cx,cy]=pos(e);if(s>fit*1.05)center();else zoomAt(cx,cy,fit*2.5)});
 o.addEventListener('pointerdown',e=>{if(busy||e.target.closest('.lbx,.lbp,.lbn'))return;
  const vid=e.target.tagName==='VIDEO';if(vid&&e.clientY>e.target.getBoundingClientRect().bottom-56)return; // a video's control bar is not a swipe
  if(!vid)o.setPointerCapture(e.pointerId); /* captured, a video's own play button would never get its click */
  P.set(e.pointerId,{x:e.clientX,y:e.clientY});moved=0;
  if(P.size===1){multi=false;vx=0;lt=e.timeStamp;t0=e.target} // before the capture: later events all target the backdrop
  if(P.size===2){multi=true;if(drag){drag=0;apply()}const [a,b]=[...P.values()];pd=Math.hypot(a.x-b.x,a.y-b.y)}});
 o.addEventListener('pointermove',e=>{const p=P.get(e.pointerId);if(!p)return;
  if(P.size===2){p.x=e.clientX;p.y=e.clientY;const [a,b]=[...P.values()],d=Math.hypot(a.x-b.x,a.y-b.y),r=o.getBoundingClientRect();
   if(pd)zoomAt((a.x+b.x)/2-r.left,(a.y+b.y)/2-r.top,s*d/pd);pd=d;return}
  const dx=e.clientX-p.x,dy=e.clientY-p.y;p.x=e.clientX;p.y=e.clientY;moved+=Math.abs(dx)+Math.abs(dy);
  if(gal()&&!multi){const end=(cur===0&&drag+dx>0)||(cur===last&&drag+dx<0); // nothing beyond the ends: it only gives a little
   drag+=end?dx*.35:dx;vx=dx/Math.max(1,e.timeStamp-lt);lt=e.timeStamp;apply();return}
  tx+=dx;ty+=dy;clamp();apply()});
 const up=e=>{if(!P.has(e.pointerId))return;P.delete(e.pointerId);if(P.size)return;
  if(moved<12&&!multi&&t0===o)return close(); // a tap beside the photo closes (a finger wobbles a few px, which also nudged a group), a tap on it does not
  if(drag){const dir=drag<-W()*.2||vx<-.5?1:drag>W()*.2||vx>.5?-1:0;settle(cur+dir<0||cur+dir>last?0:dir);return}};
 o.addEventListener('pointerup',up);o.addEventListener('pointercancel',e=>{P.delete(e.pointerId);if(!P.size&&drag)settle(0)});
 x.onclick=close;addEventListener('keydown',k);addEventListener('resize',onr);
}
