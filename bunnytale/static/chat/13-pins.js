/* ---- pinned messages: a bar under the header shows one; a tap jumps to it and shows the next. Anyone can pin or unpin ---- */
const pinbar=$('#pinbar');let pins=[],pinAt=0;
function paintPins(){
 pinbar.replaceChildren();pinbar.hidden=!pins.length;if(!pins.length)return;
 if(pinAt>=pins.length)pinAt=0;
 const p=pins[pinAt],tx=el('div','ptx'),x=el('button','btn ghost sm');x.type='button';x.title='Unpin';x.appendChild(svg('x'));
 x.onclick=e=>{e.stopPropagation();togglePin(p.id)};
 tx.appendChild(el('b','',pins.length>1?'Pinned '+(pinAt+1)+' of '+pins.length:'Pinned message'));
 tx.appendChild(el('span','',p.s+': '+snip(p)));
 pinbar.appendChild(svg('pin'));pinbar.appendChild(tx);pinbar.appendChild(x);
}
const pinGo=()=>{const p=pins[pinAt];if(!p)return;jumpTo(p.id);pinAt=(pinAt+1)%pins.length;paintPins()};
pinbar.onclick=pinGo;pinbar.onkeydown=e=>{if(e.target===pinbar&&(e.key==='Enter'||e.key===' ')){e.preventDefault();pinGo()}};
async function loadPins(){try{const r=await fetch('/pins');if(r.ok){pins=await r.json();paintPins()}}catch(_){}}
async function togglePin(id){
 const r=await fetch('/pins',{method:'POST',headers:JH,body:JSON.stringify({id})}).catch(()=>null);
 if(!r)return toast('Could not reach the server');
 if(r.status===401)return relogin();
 if(!r.ok)return toast(await r.text()||'Could not pin the message');
 pins=await r.json();pinAt=0;paintPins();
}
