/* ---- messages ---- */
/* basic markdown, built with DOM nodes only: `code`, ```blocks```, **bold**, *italic* / _italic_, ~~strike~~, [text](url), > quote, links */
const MDI=/(`[^`\n]+`)|(\*\*[^\n]+?\*\*)|(~~[^\n]+?~~)|(\*[^\s*][^*\n]*?\*)|(\b_[^\s_][^_\n]*?_\b)|\[([^\]\n]+)\]\((https?:\/\/[^\s)<>"]+)\)|(https?:\/\/[^\s<>"]+)/g;
function mdLink(node,url,label){const a=el('a','',label||url);a.href=url;a.target='_blank';a.rel='noopener noreferrer';node.appendChild(a)}
function mdInline(node,s){
 const re=new RegExp(MDI.source,'g');let i=0,m;
 while((m=re.exec(s))){
  if(m.index>i)node.appendChild(document.createTextNode(s.slice(i,m.index)));
  i=re.lastIndex;
  if(m[1])node.appendChild(el('code','',m[1].slice(1,-1)));
  else if(m[2]){const e=el('b');mdInline(e,m[2].slice(2,-2));node.appendChild(e)}
  else if(m[3]){const e=el('s');mdInline(e,m[3].slice(2,-2));node.appendChild(e)}
  else if(m[4]||m[5]){const e=el('i');mdInline(e,(m[4]||m[5]).slice(1,-1));node.appendChild(e)}
  else if(m[6])mdLink(node,m[7],m[6]);
  else{let p=m[8],tail='';const t=p.match(/[.,;:!?)\]*_~]+$/);if(t){tail=t[0];p=p.slice(0,-tail.length)}
   mdLink(node,p);if(tail)node.appendChild(document.createTextNode(tail))}
 }
 if(i<s.length)node.appendChild(document.createTextNode(s.slice(i)));
}
function linkify(node,text){
 text.split(/```(?:[\w+-]*\n)?([\s\S]*?)```/g).forEach((part,k)=>{
  if(k%2){const pre=el('pre');pre.appendChild(el('code','',part.replace(/\n$/,'')));node.appendChild(pre);return}
  let prev='',lst=null; // 'n' = plain line, 'b' = block (quote, list), so no stray blank lines appear
  part.split('\n').forEach((ln,j,arr)=>{
   if(k&&j===0&&ln==='')return; // newline right after a code block
   const li=/^\s{0,3}([-*+]|\d{1,9}[.)])\s+(\S.*)$/.exec(ln);
   if(li){const tag=/\d/.test(li[1])?'ol':'ul';
    if(!lst||lst.t!==tag){lst=el(tag);if(tag==='ol'&&parseInt(li[1])!==1)lst.start=parseInt(li[1]);node.appendChild(lst)}
    const e=el('li');mdInline(e,li[2]);lst.appendChild(e);prev='b';return}
   if(lst&&ln.trim()===''&&arr.slice(j+1).some(x=>/^\s{0,3}([-*+]|\d{1,9}[.)])\s+\S/.test(x)))return; // a blank line between items keeps the list (and its numbering) going
   lst=null;
   const q=/^>\s?(.*)$/.exec(ln);
   if(q){const d=el('div','q');mdInline(d,q[1]);node.appendChild(d);prev='b';return}
   if(prev==='n')node.appendChild(document.createTextNode('\n'));
   mdInline(node,ln);prev='n';
  });
 });
}
/* photos / videos this page just uploaded are shown from the device's own file (blob URL): the sender doesn't download
   again what it sent (full-size camera photos took ~10 s over mobile data). data-r keeps the server address for saving */
const LOCAL=new Map(),mediaSrc=r=>LOCAL.get(r)||'/media/'+r;
function media(a){
 const url='/media/'+a.r,box=el('div','att');
 const done=()=>{box.classList.remove('ld');if(stick)toBottom()}; // a grey card with a spinner until the photo / video can be shown
 if(a.k==='image'){box.classList.add('ld');const i=el('img');i.loading='lazy';i.alt=a.n;i.dataset.n=a.n;i.onload=i.onerror=done;i.src=mediaSrc(a.r);i.dataset.r=url;i.onclick=()=>lightbox(mediaSrc(a.r),a.n,[{url:mediaSrc(a.r),r:url,n:a.n}]);box.appendChild(i)}
 else if(a.k==='video'){box.classList.add('ld');const v=el('video');v.controls=true;v.preload='metadata';v.playsInline=true;v.dataset.n=a.n;v.onloadedmetadata=v.onerror=done;
  v.dataset.r=url;v.src=mediaSrc(a.r)+(window.BunnyApp?'#t=0.1':''); /* the app's WebView shows no first frame until something seeks into the video */box.appendChild(v)}
 else if(a.k==='audio'){const u=el('audio');u.controls=true;u.preload='none';u.src=url;fixDur(u);box.appendChild(u)}
 else{const l=el('a','fchip');l.href=url+'?dl=1&n='+encodeURIComponent(a.n);l.appendChild(svg('file'));l.appendChild(el('span','nm',a.n));l.appendChild(el('span','sz',human(a.z||0)));l.appendChild(svg('download'));box.appendChild(l)}
 return box;
}
/* photos / videos sent as a group: overlapping cards (2: side by side, 3: a cascade, 4+: a stack), tapping one opens the viewer to swipe through all */
function group(as){
 const list=as.map(a=>({url:mediaSrc(a.r),r:'/media/'+a.r,n:a.n,v:a.k==='video'})),box=el('div','att grp'),st=el('div','gst n'+Math.min(as.length,4));
 const nv=list.filter(x=>x.v).length,np=list.length-nv;
 box.appendChild(el('div','gl',[np?np+(np>1?' photos':' photo'):'',nv?nv+(nv>1?' videos':' video'):''].filter(Boolean).join(', ')));
 list.slice(0,3).forEach((it,k)=>{const c=el('div','gc ld'),e=el(it.v?'video':'img'),done=()=>c.classList.remove('ld');e.dataset.n=it.n;e.dataset.r=it.r;
  if(it.v){e.muted=true;e.playsInline=true;e.preload='metadata';e.onloadeddata=e.onloadedmetadata=e.onerror=done;e.src=it.url+'#t=0.1'} // #t: show a first frame
  else{e.loading='lazy';e.alt=it.n;e.draggable=false;e.onload=e.onerror=done;e.src=it.url}
  c.onclick=()=>lightbox(it.url,it.n,list,k);c.appendChild(e);if(it.v){const pl=el('span','gplay');pl.appendChild(svg('play'));c.appendChild(pl)}st.appendChild(c)});
 box.appendChild(st);return box;
}
const snip=o=>o.t?o.t:({image:'Photo',video:'Video',audio:'Audio',gif:'GIF'}[o.k]||o.n||'File');
function quoteEl(q){
 const d=el('div','quote');d.dataset.q=q.id;
 if(q.gone){d.classList.add('gone');d.textContent='Message deleted';return d}
 const w=el('div','qwho',q.s);w.dataset.u=q.u;d.appendChild(w);d.appendChild(el('div','qtxt',snip(q)));
 d.onclick=()=>jumpTo(q.id);
 return d;
}
function paintHearts(row){
 if(!row._hp)return; // system lines have no hearts
 const h=row._h||[],mine=h.includes(ME.uid);
 row._hp.hidden=!h.length;row._hp.classList.toggle('mine',mine);
 row._hp.replaceChildren(svg('heart'),...(h.length>1?[el('span','',String(h.length))]:[]));
 row.classList.toggle('hh',h.length>0);row._hb.classList.toggle('on',mine);
}
function actBtn(icon,title,fn){const b=el('button');b.type='button';b.title=title;b.appendChild(svg(icon));b.onclick=e=>{e.stopPropagation();clearSel();fn();setTimeout(keep,0)};return b}
