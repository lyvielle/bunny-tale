const $=s=>document.querySelector(s);
const scroller=$('#scroll'),msgs=$('#msgs'),ta=$('#ta'),sendb=$('#sendb'),attachb=$('#attach'),pendEl=$('#pend'),older=$('#older'),pill=$('#pill'),st=$('#st'),fileIn=$('#file'),mediaIn=$('#media'),empty=$('#empty'),rbar=$('#rbar'),lockEl=$('#lockmsg'),lockN=$('#lockn');
const ME=window.ME,IC=window.IC,JH={'Content-Type':'application/json'};
const amenu=$('#amenu'),gifp=$('#gifp'),gifq=$('#gifq'),gifg=$('#gifg'),gifin=$('#gifin'),gifmsg=$('#gifmsg'),GS=ME.gif||{},GPS=['giphy','klipy'].filter(p=>GS[p]),GP=GPS.length>0;
const rows=new Map();
let editing=null,draft='',outbox=[],flushing=false,flushTimer=0,flushWait=3000,lp={t:0,x:0,y:0,on:false};const pendRows=new Map();
let grp=false,oldest=0,stick=true,busy=false,opened=false,pend=[],reconnecting=false,reply=null,locked=false,lockTimer=null,es=null,lastEv=Date.now(),kbd=false,wasOpen=false;
const vv=()=>window.visualViewport?visualViewport.height:innerHeight;
let vvMax=vv(),vvW=innerWidth;
const coarse=()=>matchMedia('(pointer:coarse)').matches;
const kbdOpen=()=>vv()<vvMax-100; // the on-screen keyboard is really showing (a focused field alone doesn't mean that)
const cid=Math.random().toString(36).slice(2)+Date.now().toString(36);
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const svg=n=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');s.setAttribute('viewBox','0 0 24 24');s.innerHTML=IC[n]||IC.file;return s};
const toast=m=>{const d=el('div','alert',m);$('#toasts').appendChild(d);setTimeout(()=>d.remove(),6000)};
const relogin=()=>{location.href='/login?next=/'};
const toBottom=()=>{scroller.scrollTop=scroller.scrollHeight;stick=true;pill.hidden=true};
const human=n=>{const u=['B','KB','MB','GB'];let i=0;while(n>=1024&&i<3){n/=1024;i++}return (i?n.toFixed(1):n)+' '+u[i]};
const fmt=ts=>{const d=new Date(ts),t=d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});return d.toDateString()===new Date().toDateString()?t:d.toLocaleDateString([],{day:'numeric',month:'short'})+' '+t};
const tobot=$('#tobot');tobot.onclick=()=>{toBottom();tobot.hidden=true};
scroller.addEventListener('scroll',()=>{const was=stick,far=scroller.scrollHeight-scroller.scrollTop-scroller.clientHeight;stick=far<80;tobot.hidden=far<scroller.clientHeight*1.5; // only once a screen and a half up
 if(stick)pill.hidden=true;if(stick&&!was&&opened)readState()});
pill.onclick=toBottom;
