"use strict";
const $=id=>document.getElementById(id), v=$("video"), esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])), num=n=>String(n).padStart(2,'0'), tc=(f,ff=false)=>num(Math.floor(f/1800))+':'+num(Math.floor(f/30)%60)+(ff?':'+num(Math.floor(f)%30):''), timeStr=t=>new Date(t).toLocaleString('ru-RU',{hour:'2-digit',minute:'2-digit',day:'numeric',month:'short'}), clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
const paths={film:'M3 4H21V20H3ZM7 4V20M17 4V20M3 9H7M3 15H7M17 9H21M17 15H21M7 12H17',chev:'M6 9L12 15L18 9',keys:'M3 5H21Q22 5 22 6V18Q22 19 21 19H3Q2 19 2 18V6Q2 5 3 5M6 9H6.1M10 9H10.1M14 9H14.1M18 9H18.1M6 12H6.1M10 12H10.1M14 12H14.1M18 12H18.1M8 15H16',filter:'M3 6H14M19 6H21M3 12H6M11 12H21M3 18H14M19 18H21M14 6A2.5 2.5 0 1 1 19 6A2.5 2.5 0 1 1 14 6M6 12A2.5 2.5 0 1 1 11 12A2.5 2.5 0 1 1 6 12M14 18A2.5 2.5 0 1 1 19 18A2.5 2.5 0 1 1 14 18',menu:'M3 5H21M3 12H21M3 19H21',play:'M6 4Q6 2 8 3L21 11Q22.5 12 21 13L8 21Q6 22 6 20Z',pause:'M5 4H9V20H5ZM15 4H19V20H15Z',back:'M5 4V20M19 5L8 12L19 19Z',next:'M19 4V20M5 5L16 12L5 19Z',speaker:'M3 9V15H7L12 19V5L7 9ZM16 8Q20 12 16 16M19 5Q25 12 19 19',silent:'M3 9V15H7L12 19V5L7 9ZM16 10L21 15M21 10L16 15',expand:'M4 10V4H10M14 4H20V10M20 14V20H14M10 20H4V14',edit:'M20 4L9 12L20 20M10.5 10.5L8 8M8 16L10.5 13.5M3 6A3 3 0 1 0 9 6A3 3 0 1 0 3 6M3 18A3 3 0 1 0 9 18A3 3 0 1 0 3 18',grid:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',swap:'M3 8H20L16 4M21 16H4L8 20',download:'M12 3V15M7 10L12 15L17 10M4 16V20H20V16',clock:'M3 12A9 9 0 1 0 21 12A9 9 0 1 0 3 12M12 7V12L15 14',inout:'M7 4H4V20H7M17 4H20V20H17M8 12H16',enter:'M20 5V13H4L9 8M4 13L9 18',check:'M4 12L9 17L20 6',ok:'M3 12A9 9 0 1 0 21 12A9 9 0 1 0 3 12M8 12L11 15L16 9',busy:'M12 3A9 9 0 1 1 3 12',right:'M9 5L16 12L9 19',left:'M15 5L8 12L15 19',close:'M5 5L19 19M19 5L5 19',write:'M4 15L16 3L21 8L9 20L3 21ZM13 6L18 11',chat:'M3 6Q3 3 6 3H18Q21 3 21 6V15Q21 18 18 18H10L5 21V18Q3 18 3 15ZM8 9H16M8 13H14',send:'M3 3L22 12L3 21L6 12ZM6 12H15',stack:'M3 7L12 2L21 7L12 12ZM3 12L12 17L21 12M3 17L12 22L21 17',plus:'M4 12H20M12 4V20',undo:'M9 4L3 10L9 16M3 10H15Q21 10 21 16V20',folder:'M3 6V19H21V7H12L10 4H3Z'};
const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="'+(['play','pause'].includes(k)?'currentColor':'none')+'" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="'+(['play','pause'].includes(k)?'1':'1.8')+'"><path d="'+paths[k]+'"/></svg>';
document.querySelectorAll('[data-i]').forEach(x=>x.outerHTML=icon(x.dataset.i));
const labels={approved:'Утверждено',working:'В работе',queued:'В очереди',draft:'Черновик',ready:'На проверке',notes:'Есть правки',error:'Требует внимания'};
const stateLabel=p=>{
 if(p.state==='error'){
  const count=p.error?.recheck;
  if(Number.isInteger(count)&&count>0)
   return '<span class="state notes"><span class="dot"></span>Проверка прервана · '+count+'</span>';
  return '<span class="state error"><span class="dot"></span>'+labels.error+'</span>';
 }
 return '<span class="state '+p.state+'">'+(p.state==='approved'?icon('ok'):p.state==='working'?icon('busy'):p.state==='queued'?icon('clock'):'<span class="dot"></span>')+labels[p.state]+(p.drafts?' · '+p.drafts:'')+'</span>';
};
const search=new URLSearchParams(location.search);
const lastProject=localStorage.getItem('montage-project')||'';
const projectKey=search.get('project')||'', scope=projectKey||'pitch';
const route=path=>projectKey?path+(path.includes('?')?'&':'?')+'project='+encodeURIComponent(projectKey):path;
const prose=x=>String(x??'').replace(/\*\*/g,'').trim();
const token=document.querySelector('[name="local-token"]').content;
let data,part,version,lane='film',n=Number(location.hash.match(/part=(\d+)/)?.[1]??localStorage.getItem(scope+'-part')??0),stamp='',filter='all',activity=false,hideDone=false,anchor=null,end=null,rangeOpen=false,scrollToCurrent=true,offline=false,query=0,loading=false,refreshing=false,pending=false,target=0,toastTimer,delayTimer;
let rates=[.75,1,1.25,1.5,1.75,2],rate=1,fullEnd=false,markHeld=false;
const latest=()=>version.id===part.latest, raw=()=>lane==='raw', first=()=>raw()?version.raw_start:version.first, frames=()=>raw()?version.raw_frames:version.frames;
function frame(){return clamp(loading?target:Math.floor(v.currentTime*30+.001)-first(),0,frames()-1)}
const sequence=()=>data.generic? data.parts.map(p=>p.n) : data.order??[0,9,10,11,12,13,14,15,16,1,2,3,4,5,6,7,8,17];
const ordered=()=>sequence().map(id=>data.parts[id]).filter(Boolean);
const number=id=>num(sequence().indexOf(id)+(data.generic?1:0));
const team=id=>data.sections?.[id]||'';
const lastV=p=>p.versions.find(x=>x.id===p.latest);
function toast(t,ms=3400){clearTimeout(toastTimer);
 const host=document.fullscreenElement===$('theater')?$('theater'):document.body;
 if($('toast').parentNode!==host)host.append($('toast'));
 $('toast').textContent=t;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,ms)}
function modal(title,body){$('dialogbody').innerHTML='<div class="modalhead"><h2>'+esc(title)+'</h2><button class="icon" aria-label="Закрыть" id="close">'+icon('close')+'</button></div>'+body;$('close').onclick=closeModal;if(!$('dialog').open)$('dialog').showModal()}
function closeModal(){if(!importing)$('dialog').close()}
$('dialog').onclick=e=>{if(e.target===$('dialog')&&!importing)closeModal()};
function confirmAction(title,text,label,action){modal(title,'<div class="msg">'+text+'<div class="row"><button id="no" class="secondary">Отмена</button><button id="yes" class="primary">'+esc(label)+'</button></div></div>');$('no').onclick=closeModal;$('yes').onclick=async()=>{if(!$('yes'))return;$('yes').disabled=true;closeModal();await action()}}
function mayFollowLatest(previous, incoming){
 // A newly delivered edition can replace an untouched preview, never a review in progress.
 return previous?.latest===version.id&&incoming.latest!==version.id&&
   !incoming.fork&&!incoming.owner?.loading&&!incoming.owner?.pending&&
   v.paused&&!v.seeking&&!raw()&&(frame()===0||v.ended||fullEnd)&&
   !pending&&!activity&&!importing&&!markHeld&&$('history').hidden&&!$('dialog').open&&
   document.activeElement!==$('note')&&anchor===null&&end===null&&!rangeOpen&&
   !$('note').value&&!refBusy()&&!draftRefs().length
}
function recheckButton(failed){
 if(!latest()||!Number.isInteger(failed.recheck)||failed.recheck<=0)return '';
 return '<button class="linkbtn" id="recheck">Проверить монтаж ещё раз · '+Number(failed.recheck)+'</button>'+
        '<p>Только замечания из прерванной проверки. Остальные черновики останутся на месте.</p>'
}
async function refresh(force=false){
 if((refreshing&&!force)||standaloneLibrary)return;
 let index=++query;refreshing=true;
 try{
  let res=await fetch(route('/api/state'),{cache:'no-store',headers:{'X-Pitch-Request':token,...(!force&&stamp?{'If-None-Match':stamp}:{})}});
  if(res.status===304){if(offline){offline=false;toast('Связь восстановлена')}return}
  if(res.status===403){location.reload();return}
  if(res.status===503){
   const reason=await res.json();
   if(index===query&&!offline){offline=true;toast(reason.error||'Проект временно недоступен',6000)}
   return
  }
  if(res.status===404){
   localStorage.removeItem('montage-project');
   if(projectKey){location.replace('/?library=1');return}
   if(!data)startLibrary();
   return
  }
  if(!res.ok)throw Error('Сервис пока недоступен');
  let s=await res.json();if(index!==query)return;
  distinguishVersions(s.parts||[]);
  stamp=res.headers.get('ETag');data=s;
  if(offline){offline=false;toast('Связь восстановлена')}
  localStorage.setItem('montage-project',projectKey);
  header();
  if(displayImport(s.import||{state:'ready'}))return;
  if(!data.parts[n])n=data.parts.find(x=>x.state==='ready')?.n??0;
  const previous=part;
  part=data.parts[n];
  if(!version){if(!$('dialog').open)openPart(n,null,'film',null);else stamp='';return}
  const playing=part.versions.find(x=>x.id===version.id);
  const updated=previous?.latest!==part.latest;
  if((!playing||updated&&mayFollowLatest(previous,part))&&lastV(part)){
   // Load the movie and its own drafts together. Never re-label an old video element.
   if($('dialog').open){stamp='';part=previous;return}
   openPart(n);
   toast('Открыта новая версия · '+version.label);
   return
  }
  if(!playing){part=previous;stamp='';return}
  version=playing;
  showLists();renderPart();
  if(updated&&version.id!==part.latest&&!part.fork)toast('Готова '+(lastV(part)?.label||'новая версия')+'. Сохранил место просмотра.',5500)
 }catch(e){if(!offline){offline=true;toast('Нет связи с приложением. Заметки остаются на этом Mac.',5000)}console.warn(e)}
 finally{if(index===query)refreshing=false}
}
async function post(action,extras={},message='',success=null){
 if(pending)return false;pending=true;
 try{
 let r=await fetch(route('/api/action'),{method:'POST',headers:{'Content-Type':'application/json','X-Pitch-Request':token},body:JSON.stringify({n,version:version.id,action,...extras})});
 let out=await r.json();if(!r.ok)throw Error(out.error||'Не удалось сохранить');
 if(success)success(out);if(message)toast(message);await refresh(true);return true;
 }catch(e){toast(e.message||'Не удалось сохранить. Повтори попытку.');return false}finally{pending=false}
}
function header(){
 if(window.teamHeader)teamHeader();
 $('running').textContent=data.active?('В работе · '+data.active):'Сессии';$('workers').classList.toggle('rest',!data.active);
 $('counts').textContent=data.completed+' / '+data.parts.length+' принято';
 $('gauge').innerHTML=ordered().map(x=>'<span class="'+(x.approved?'ok':'')+'"></span>').join('');
 $('progress').title='Утверждено '+data.completed+' из '+data.parts.length;
 if(data.project){$('projectname').textContent=data.project;$('projects').title=data.project+' · Все проекты · ⌘O'}
 $('clipcount').textContent=data.parts.length;
 $('watch').hidden=!data.final;
}
const filters={all:'Все фрагменты',my:'Мои части',free:'Свободны',conflicts:'Конфликты',ready:'На проверке',working:'В работе',notes:'С правками',approved:'Утверждено',draft:'Черновики'};
function inFilter(p,key){return key==='all'||(key==='conflicts'&&!!p.fork)||(key==='my'&&p.owner?.mine)||(key==='free'&&p.owner&&!p.owner.held&&!p.owner.pending&&!p.approved)||(key==='notes'&&(p.drafts+p.sent>0))||(key==='working'&&['working','queued'].includes(p.state))||key===p.state}
function showLists(){
 let list=ordered().filter(p=>inFilter(p,filter));
 $('clips').innerHTML=list.map((p,i)=>{let u=lastV(p),tag=team(p.n);let heading=tag&&(!i||team(list[i-1].n)!==tag)?'<div class="teamgroup"><i></i>'+esc(tag)+'</div>':!tag&&i&&team(list[i-1].n)?'<div class="teamline"></div>':'';return heading+'<button class="clip '+(p.n===n?'current':'')+'" data-n="'+p.n+'" title="'+esc(p.title)+'"><span class="thumb">'+(u?'<img alt="" loading="lazy" src="'+route('/media/'+u.id+'/poster?cover='+(p.cover||'auto'))+'"><em>'+tc(u.frames)+'</em>':'')+'</span><span class="text"><b><strong>'+number(p.n)+'</strong>'+esc(p.title)+'</b>'+stateLabel(p)+labelOwner(p)+'</span></button>'}).join('')||'<div class="emptylist">Здесь пока нет фрагментов</div>';
 document.querySelector('.sidebar-head .count').textContent=list.length;
 $('filters').innerHTML=Object.entries(filters).filter(([id])=>data.cloud||!['my','free','conflicts'].includes(id)).map(([id,k])=>'<button data-filter="'+id+'" class="'+(id===filter?'sel':'')+'">'+esc(k)+'<span></span>'+data.parts.filter(p=>inFilter(p,id)).length+'</button>').join('');
 $('filter').classList.toggle('on',filter!=='all');
 if(scrollToCurrent){document.querySelector('.clip.current')?.scrollIntoView({block:'nearest'});scrollToCurrent=false}
}
function menus(){for(const id of ['filters','history'])$(id).hidden=true}
function pop(id){let hidden=$(id).hidden;menus();$(id).hidden=!hidden}
$('filters').onclick=e=>{const x=e.target.closest('button');if(x){filter=x.dataset.filter;menus();showLists()}};
$('filter').onclick=()=>pop('filters');$('version').onclick=()=>pop('history');
document.addEventListener('click',e=>{if(!e.target.closest('.versions,.filter'))menus()});
$('clips').onclick=e=>{let el=e.target.closest('[data-n]');if(el)openPart(+el.dataset.n)};
$('menu').onclick=()=>{$('nav').classList.add('open');$('mask').hidden=false};$('mask').onclick=()=>{$('nav').classList.remove('open');$('mask').hidden=true};
function openPart(id,vid=null,mode='film',at=0){
 if(!data.parts[id])return;
 if(version){saveDraft();rememberFrame()}v.pause();n=id;part=data.parts[n];version=part.versions.find(x=>x.id===vid)??lastV(part);if(at===null&&version){
  const pos=readPosition();mode=pos.mode||'film';at=pos.at||0
 }
 lane=(mode==='raw'&&version?.raw_frames)?'raw':'film';
 localStorage.setItem(scope+'-part',String(n));history.replaceState(null,'','#part='+n);
 menus();closeModal();$('mask').click();scrollToCurrent=true;showLists();setTab(false);
 if(!version){$('sourceStrip').hidden=true;$('title').textContent=part.title;$('accept').disabled=true;return}
 showVideo(at);restoreDraft();renderPart();document.querySelector('main').scrollTop=0;document.title=number(n)+' · '+part.title+' — Монтажная';
}
function renderPart(){
 if(window.teamHeader)teamHeader();
 $('eyebrow').textContent=(n===0&&!data.generic?'Начало выпуска':n===17&&!data.generic?'Концовка выпуска':(data.generic?'Фрагмент ':'Презентация ')+number(n)+(team(n)?'  ·  '+team(n):''));
 $('title').textContent=part.title;
 $('reviewAuthor').innerHTML=versionCredit(version);
 $('version').innerHTML=esc(version.label)+icon('chev');
 renderFork();
 historyActions();
 let ok=!!part.approved,busy=part.busy||part.jobs.length>0;
 $('accept').innerHTML=ok?icon('ok')+'Принято':icon('check')+'Утвердить';$('accept').classList.toggle('ok',ok);
 $('accept').hidden=isPeer();
 $('accept').disabled=blockedForReview(part)||!latest()||(ok&&busy)||(!ok&&(busy||!version.v||part.sent>0||part.drafts>0));
 $('accept').title=part.fork?'Сначала сравни и объедини версии':part.owner?.waiting?'Дождись передачи версии на Диск':blockedForReview(part)?'Освободи или перехвати часть перед утверждением':ok?(busy?'Публикую утверждённую версию':'Вернуть на доработку'):part.drafts?'Сначала отправь замечания':busy?'Фрагмент ещё в работе':!version.v?'Сначала подготовим версию':'Утвердить эту версию';
 let info=part.jobs.find(j=>j.state==='running')?.detail||part.stage||part.error?.detail;
 $('info').innerHTML='<span class="chip">'+icon(ok?'ok':busy?'busy':'stack')+'</span><div><h3>'+(latest()?(ok?'Утверждено · '+esc(version.label):busy?'Сессия '+number(n)+' работает':part.error?'Нужна проверка':version.v?'Что изменилось':'Предварительный монтаж'):'История · '+esc(version.label))+'</h3><p>'+esc(prose((latest()&&info)||version.summary))+'</p></div>';
 let seq=sequence(),ix=seq.indexOf(n),prev=data.parts[seq[ix-1]],next=data.parts[seq[ix+1]];
 $('prevpart').innerHTML=prev?icon('left')+'<span>'+number(prev.n)+' · '+esc(prev.title)+'</span>':'';
 $('nextpart').innerHTML=next?'<span>'+number(next.n)+' · '+esc(next.title)+'</span>'+icon('right'):'';
 $('prevpart').disabled=!prev;$('nextpart').disabled=!next;
 $('prevpart').onclick=()=>prev&&openPart(prev.n);$('nextpart').onclick=()=>next&&openPart(next.n);
 $('download').hidden=!version.v;$('download').href=route('/media/'+version.id+'/download');
 $('sessiondot').className=busy?'live':'';
 syncModes();renderNotes();renderActivity();drawMarkers();syncForm()
}
function switchLane(newlane,sync=false,autoplay=false){
 if(!version||newlane===lane||!version.raw_frames)return;
 let to=0;
 if(sync){
  if(raw()){
   let it=rawSpan(frame());if(it?.[2]!=null)to=it[2]+frame()+version.source-it[0];else{toast('Этот отрезок вырезан из монтажа');return}
  }else{
   let x=frame(),it=version.spans.find(([l,r,start])=>start!=null&&x>=start&&x<start+r-l);
   if(it)to=it[0]-version.source+x-it[2];else{toast('У этой вставки нет пары в записи');return}
  }
 }
 let playing=autoplay||!v.paused;saveDraft();lane=newlane;showVideo(to,playing);restoreDraft();renderPart()
}
$('film').onclick=()=>switchLane('film');$('raw').onclick=()=>switchLane('raw');$('link').onclick=()=>switchLane(raw()?'film':'raw',true);
function rawSpan(f){return version.spans.find(([l,r])=>version.source+f>=l&&version.source+f<r)}
const hasSlides=()=>!!(version?.slides||part?.events?.some(e=>e.type==='slides'&&e.version===version?.id));
// Slide reviews reuse a continuous recording whose original strip may describe
// a previous cut. Render from the same spans as the jump to the edited clip.
let sourceVersion=null,sourceRange;
function sourceKind(a){
 return !a?'gap':a[2]==null?'out':a[3]==='other'?'other':'cut'
}
function sourceStrip(t,span){
 const strip=$('sourceStrip');
 if(!raw()||!version||data.generic||!hasSlides()||!version.raw_frames||!version.spans.length||!Number.isSafeInteger(version.source)){
  if(!strip.hidden)strip.hidden=true;sourceVersion=null;return
 }
 const x=f=>38+Math.round(1844*clamp(f,0,version.raw_frames)/version.raw_frames);
 if(sourceVersion!==version){
  sourceVersion=version;sourceRange=null;
  const paths={cut:'',other:'',out:''};
  // Later occurrences of the same original frames must not mask the first match.
  const track=Array(1844);
  for(let i=version.spans.length-1;i>=0;i--){
   const a=version.spans[i];
   track.fill(sourceKind(a),x(a[0]-version.source)-38,x(a[1]-version.source)-38)
  }
  for(let i=0,end;i<track.length;i=end){
   const kind=track[i];
   end=i+1;while(end<track.length&&track[end]===kind)end++;
   if(kind)paths[kind]+='M'+(38+i)+' 122H'+(38+end)+'v13H'+(38+i)+'z'
  }
  $('sourceUsed').setAttribute('d',paths.cut);$('sourceOther').setAttribute('d',paths.other);$('sourceOut').setAttribute('d',paths.out)
 }
 if(span!==sourceRange){
  sourceRange=span;
  const [ink,state]=({cut:['#D8FF43','В монтаже'],other:['#FFCC81','Другой микрофон'],out:['#C3A8FF','Вырезано'],gap:['#AAAABD','Исходная запись']})[sourceKind(span)];
  $('sourceLabel').setAttribute('fill',ink);$('sourceState').textContent=state;
  $('sourceDetail').textContent=span?.[2]!=null?'В ролике с  '+tc(span[2],true):span?'Отрезок  '+tc(span[0],true)+'  —  '+tc(span[1],true):''
 }
 $('sourceCursor').setAttribute('transform','translate('+x(t)+' 0)');
 if(strip.hidden)strip.hidden=false
}
function fitViewport(){
 let w=$('screen').clientWidth,h=$('screen').clientHeight,k=Math.min(w/1920,h/1080);
 $('viewport').style.width=(1920*k)+'px';$('viewport').style.height=(1080*k)+'px'
}
new ResizeObserver(fitViewport).observe($('screen'));fitViewport();
function focusPicture(view=''){
 if(!raw()||!hasSlides()||view===$('viewport').dataset.view)view='';
 $('viewport').dataset.view=view;$('screen').classList.toggle('focused',!!view);
 $('gridFocus').classList.toggle('active',view==='grid');$('slideFocus').classList.toggle('active',view==='slide');
 $('resetFocus').hidden=!view;$('focusbar').hidden=!(raw()&&hasSlides())
}
$('focusbar').onclick=e=>{e.stopPropagation();if(e.target.matches('button'))focusPicture(({gridFocus:'grid',slideFocus:'slide'})[e.target.id]||'')};
function syncModes(){
 $('focusbar').hidden=!(raw()&&hasSlides());
 $('film').classList.toggle('selected',!raw());$('raw').classList.toggle('selected',raw());
 $('raw').disabled=!version.raw_frames;
 $('rawlabel').textContent=n===0&&!data.generic?'Сравнение':version.raw_frames?'Исходник':'Исходник';
 $('raw').title=version.raw_frames?'Показать исходный материал':'Добавлю исходник с первой версией';
 $('link').hidden=!version.raw_frames;$('link').querySelector('span').textContent=raw()?'К монтажу':'К этому моменту';
 $('mapping').hidden=!raw()||!version.spans.length;
 $('lane').textContent=raw()?'Исходник':'Монтаж';$('pin').classList.toggle('raw',raw())
}
function showVideo(at,play=false){
 focusPicture();fitViewport();
 v.pause();loading=true;fullEnd=false;target=clamp(at,0,frames()-1);$('screenmsg').hidden=true;
 clearTimeout(delayTimer);$('buffer').hidden=true;if(isPeer())delayTimer=setTimeout(()=>{if(loading)$('buffer').hidden=false},550);
 $('screen').classList.toggle('poster',!at);$('seek').max=frames()-1;$('duration').textContent=tc(frames());$('time').textContent=tc(target,true);
 v.poster=raw()?'':route('/media/'+version.id+'/poster?cover='+(part.cover||'auto'));v.src=route('/media/'+version.id+'/'+lane+(raw()&&hasSlides()?'?layout=slides2':''));v.playbackRate=rate;
 v.onloadedmetadata=()=>{
  v.currentTime=(first()+target+.08)/30;loading=false;v.playbackRate=rate;position();
  if(play)v.play().catch(()=>{})
 };
 v.load();position()
}
function position(){
 if(!version)return;
 let t=frame(),pct=t/Math.max(1,frames()-1)*100;
 $('time').textContent=tc(t,true);$('seek').value=t;$('viewed').style.width=pct+'%';$('handle').style.left=pct+'%';
 if(!raw()&&version.first&&v.currentTime>=(first()+frames())/30-.018&&!loading&&!fullEnd){fullEnd=true;v.pause();v.currentTime=(first()+frames()-.8)/30}
 const a=raw()?rawSpan(t):undefined;
 sourceStrip(t,a);
 if(!$('mapping').hidden){
  $('mapping').textContent='Запись '+tc(version.source+t,true)+'  ·  '+(a?.[2]!=null?('В монтаже с '+tc(a[2],true)+(a[3]==='other'?'  ·  Другой микрофон':'')):(a?'Вырезано  '+tc(a[0],true)+' – '+tc(a[1],true):'Исходная запись'))
 }
 if(anchor===null)$('pin').querySelector('b').textContent=tc(t,true)
}
function jump(t,keep=false){
 if(!version)return;target=clamp(Math.round(t),0,frames()-1);if(!keep)v.pause();fullEnd=false;$('screen').classList.remove('poster');
 if(!loading)v.currentTime=(first()+target+.08)/30;position()
}
function toggle(){if(!version)return;if(!v.paused)v.pause();else{if(fullEnd||v.ended||frame()>=frames()-1)jump(0);v.play().catch(()=>toast('Не удалось начать просмотр. Открой фрагмент заново.'))}}
function animate(){position();if(!v.paused)requestAnimationFrame(animate)}
v.onplay=()=>{if(!$('note').value.trim()&&end==null&&!rangeOpen){anchor=null;syncForm()}$('screen').classList.remove('poster');$('toggle').innerHTML=icon('pause');$('bigplay').hidden=true;requestAnimationFrame(animate)};
v.onpause=()=>{$('toggle').innerHTML=icon('play');$('bigplay').hidden=false;position()};
v.onended=()=>{fullEnd=true;if(!raw()&&version.raw_frames&&version.raw_start>0)switchLane('raw',false,true)};
v.ontimeupdate=position;v.onseeked=position;
v.onwaiting=()=>{clearTimeout(delayTimer);delayTimer=setTimeout(()=>$('buffer').hidden=false,500)};
v.oncanplay=()=>{clearTimeout(delayTimer);$('buffer').hidden=true};
v.onerror=()=>{if(!v.src)return;clearTimeout(delayTimer);$('buffer').hidden=true;$('screenmsg').textContent=isPeer()?'Клип не загрузился. Проверь доступ к Диску и нажми здесь, чтобы повторить.':'Не удалось открыть этот видеофайл. Проверь доступ к проекту.';$('screenmsg').hidden=false};
$('toggle').onclick=toggle;$('screen').onclick=toggle;$('back').onclick=()=>jump(frame()-1);$('next').onclick=()=>jump(frame()+1);
$('seek').oninput=e=>jump(+e.target.value,true);
$('rail').onpointermove=e=>{let b=$('rail').getBoundingClientRect(),a=clamp((e.clientX-b.left)/b.width,0,1);$('tip').hidden=false;$('tip').textContent=tc(Math.round((frames()-1)*a),true);$('tip').style.left=clamp(a*100,7,93)+'%'};
$('rail').onpointerleave=()=>$('tip').hidden=true;
$('speed').onclick=()=>{rate=rates[(rates.indexOf(rate)+1)%rates.length];v.playbackRate=rate;$('speed').textContent=rate+'×';localStorage.setItem('montage-rate',String(rate))};
$('mute').onclick=()=>{if(v.volume===0)v.volume=.7;v.muted=!v.muted};
$('volume').oninput=e=>{v.volume=+e.target.value;v.muted=!v.volume};
v.onvolumechange=()=>{$('mute').innerHTML=icon(v.muted||!v.volume?'silent':'speaker');$('volume').value=v.muted?0:v.volume};
$('full').onclick=async()=>{let el=$('theater');try{if(document.fullscreenElement)await document.exitFullscreen();else if(el.requestFullscreen)await el.requestFullscreen();else if(el.webkitRequestFullscreen)el.webkitRequestFullscreen();else if(v.webkitEnterFullscreen)v.webkitEnterFullscreen()}catch(e){if(v.webkitEnterFullscreen)v.webkitEnterFullscreen()}};
$('time').onclick=()=>{v.pause();modal('Перейти ко времени','<div class="msg"><p>Минуты, секунды и кадры. Один кадр — 1/30 секунды.</p><input id="go" aria-label="Время" value="'+tc(frame(),true)+'"><div class="row"><button class="primary" id="seekNow">Перейти</button></div></div>');$('go').select();$('seekNow').onclick=()=>{let m=$('go').value.trim().match(/^(\d+):([0-5]?\d)(?::([0-2]?\d))?$/);if(!m){$('go').select();return}jump(+m[1]*1800 + +m[2]*30 + +(m[3]||0));closeModal()};$('go').onkeydown=e=>{if(e.key==='Enter')$('seekNow').click()}};

function draftKey(){return 'unsent-'+scope+'-'+version.id+'-'+lane}
function saveDraft(){if(!version)return;let k=draftKey();if($('note').value||rangeOpen||end!==null||draftRefs().length||refBusy())localStorage.setItem(k,JSON.stringify({anchor,end,rangeOpen,text:$('note').value}));else localStorage.removeItem(k)}
function restoreDraft(){let d=JSON.parse(localStorage.getItem(draftKey())||'{}');anchor=d.anchor??null;end=d.end??null;rangeOpen=!!d.rangeOpen;$('note').value=d.text||'';renderDraftRefs();syncForm()}
function syncForm(){
 let open=!part.approved&&!version.archive;
 $('cutMoment').disabled=!open||rangeOpen;
 $('compose').hidden=!open;$('save').disabled=!open||!$('note').value.trim()||rangeOpen||refBusy();
 $('pin').querySelector('b').textContent=tc(anchor??frame(),true)+(end!=null?' – '+tc(end-1,true):'');
 $('reset').style.visibility=anchor==null?'hidden':'visible';
 $('markrange').classList.toggle('on',rangeOpen||end!==null);
 $('markrange').querySelector('span').textContent=rangeOpen?'Конец':end!==null?'Снять':'Отрезок';
 $('inouthint').hidden=!rangeOpen;$('inouthint').textContent='Перемести ползунок к концу фрагмента и нажми «Конец» или O.';
 $('range').hidden=anchor===null||end===null;
 if(anchor!==null&&end!==null){$('range').style.left=anchor/frames()*100+'%';$('range').style.width=(end-anchor)/frames()*100+'%'}
}
function setPoint(){if(part.approved||version.archive)return;v.pause();anchor=frame();end=null;rangeOpen=false;syncForm();saveDraft()}
function startRange(){if(part.approved||version.archive)return;setTab(false);setPoint();rangeOpen=true;syncForm();saveDraft()}
function endRange(){if(!rangeOpen)return;let a=frame();v.pause();end=Math.max(anchor,a)+1;anchor=Math.min(anchor,a);rangeOpen=false;syncForm();saveDraft();$('note').focus()}
$('markrange').onclick=()=>{if(rangeOpen)endRange();else if(end!=null){end=null;syncForm();saveDraft()}else startRange()};
$('pin').onclick=()=>{if(anchor!==null)jump(anchor);else setPoint();$('note').focus()};
$('reset').onclick=()=>{anchor=null;end=null;rangeOpen=false;syncForm();saveDraft()};
$('note').onfocus=()=>{v.pause();if(anchor==null)setPoint()};
$('note').oninput=()=>{if(anchor==null)setPoint();syncForm();saveDraft()};
$('note').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!$('save').disabled)$('save').click()}};
$('save').onclick=async()=>{
 let text=$('note').value.trim();if(!text||rangeOpen||pending||refBusy()||version.archive)return;
 let k=draftKey(),a=anchor??frame(),nonce=crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
 $('save').disabled=true;
 await post('save',{lane,at:a,until:end,text,nonce,refs:draftRefs()},'Сохранено в правки · '+tc(a,true),()=>{localStorage.removeItem(k);localStorage.removeItem(k+'-refs');if(k!==draftKey())return;renderDraftRefs();$('note').value='';$('note').blur();anchor=end=null;rangeOpen=false;$('notes').scrollTop=0;syncForm()});syncForm()
};
// A timecode locates the conversation. A normal draft goes through the editor
// on submission, never through the exact-range cutter or straight to a render.
const momentText='Удали из монтажа весь логический момент — подводку, речь, связанный вопрос, ответ и реакцию. Соседние темы сохрани.';
let lastMoment=null;
document.addEventListener('fullscreenchange',()=>{
 const host=document.fullscreenElement===$('theater')?$('theater'):document.body;
 if($('toast').parentNode!==host)host.append($('toast'));
});
function undoMoment(mark){
 if(!mark.id)return;
 const btn=document.createElement('button');
 btn.id='undoMoment';btn.type='button';btn.textContent='Отменить';
 btn.onclick=async()=>{
  if(pending)return;
  btn.disabled=true;
  const ok=await post('discard',mark,'Правка снята');
  if(ok)lastMoment=null;
 };
 $('toast').append(btn);
}
async function cutMoment(){
 if(!version||pending||importing||standaloneLibrary||$('workspace').hidden||$('dialog').open||$('refPreview').open)return;
 if(part.approved||version.archive){toast('Чтобы оставить правку, открой рабочую версию.');return}
 if(rangeOpen){toast('Сначала отметь конец отрезка клавишей O.');return}
 const at=end===null?frame():anchor,until=end;
 if(!Number.isInteger(at)||at<0||at>=frames())return;
 const mark={n,version:version.id},mode=lane,when=performance.now();
 const same=z=>!z.author&&z.state==='draft'&&z.version===mark.version&&z.lane===mode&&z.at===at&&(z.until??null)===until&&z.text===momentText;
 const existing=part.notes.find(same);
 if(existing){toast('Эта правка уже есть · '+tc(at,true));undoMoment({...mark,id:existing.id});return}
 const key=draftKey();
 if(lastMoment?.key===key&&when-lastMoment.when<500&&v.paused===false&&Math.abs(lastMoment.at-at)<=30)return;
 const nonce=crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
 const emptyRange=until!==null&&!$('note').value&&!refBusy()&&!draftRefs().length;
 $('cutMoment').disabled=true;
 const ok=await post('save',{...mark,lane:mode,at,until,text:momentText,nonce},'',out=>{
  mark.id=out.id;
  lastMoment={key,when,at};
  if(!version||draftKey()!==key)return;
  if(emptyRange&&anchor===at&&end===until&&!$('note').value&&!refBusy()&&!draftRefs().length){
   anchor=end=null;rangeOpen=false;syncForm();saveDraft()
  }
  $('notes').scrollTop=0;
 });
 if(version)syncForm();
 if(!ok||!version||draftKey()!==key)return;
 toast('Удаление в правках · '+tc(at,true),5200);
 undoMoment(mark)
}
$('cutMoment').onclick=cutMoment;
function drawMarkers(){
 $('marks').innerHTML=part.notes.filter(z=>!z.whole&&z.version===version.id&&z.lane===lane&&(!hideDone||z.state!=='done')).map(z=>'<button title="'+esc(tc(z.at,true)+' · '+z.text)+'" data-to="'+z.at+'" class="'+z.state+'" style="left:'+(100*z.at/Math.max(1,frames()-1))+'%"></button>').join('');
 $('marks').onclick=e=>{if(e.target.dataset.to)jump(+e.target.dataset.to)}
}
function openNote(z){if(z.version!==version.id||z.lane!==lane)openPart(n,z.version,z.lane,z.at);else jump(z.at);setTab(false)}
function renderNotes(){
 let notes=part.notes.filter(z=>!hideDone||z.state!=='done'),count=part.notes.length;
 $('noteCount').textContent=count;$('notehead').hidden=!count;$('doneToggle').hidden=!part.notes.some(z=>z.state==='done');
 $('doneToggle').textContent=hideDone?'Все замечания':'Скрыть учтённые';
 $('notes').innerHTML=notes.map(z=>{
 let label=part.versions.find(x=>x.id===z.version)?.label||'',done=part.versions.find(x=>x.id===z.resolved)?.label||'';
 return '<article class="note '+z.state+'" data-note="'+z.id+'"><div class="row"><button class="stamp '+z.lane+'" data-action="seek">'+(z.whole?icon('stack')+'Весь фрагмент':icon('play')+tc(z.at,true))+(z.until?'–'+tc(z.until-1,true):'')+'</button><small>'+esc(label)+'</small><div class="grow"></div>'+(z.state==='draft'?'<button class="icon" data-action="amend" title="Изменить">'+icon('write')+'</button><button class="icon" data-action="discard" title="Убрать">'+icon('close')+'</button>':'')+'</div><p>'+esc(z.text)+'</p>'+noteDetails(z,done)+noteDispatch(part,z)+'</article>'}).join('')||
 '<div class="empty">'+icon(part.approved&&latest()?'ok':'chat')+'<h3>'+((version.archive||part.approved)&&!latest()?'Просмотр '+esc(version.label):part.approved?'Версия утверждена':count?'Все правки учтены':'Пока без замечаний')+'</h3><p>'+(version.archive?'Эта версия хранится в локальном архиве. Восстанови её, чтобы добавить правки и отправить копию команде.':part.approved&&!latest()?'Сейчас утверждена '+esc(lastV(part)?.label)+'. Этот монтаж можно восстановить как новую версию.':part.approved?'Эта версия войдёт в выпуск. Если нужны изменения, верни часть в работу.':'Нажми <kbd>C</kbd> во время просмотра, чтобы оставить комментарий к кадру.')+'</p></div>';
 const sent=part.notes.filter(z=>z.state==='sent').length,open=personalCount(part),j=part.jobs.find(x=>['edit','restore'].includes(x.kind)&&x.id&&x.state==='queued');
 let box='';
 if(version.archive&&!part.approved){
  const lock=part.busy||part.jobs.some(j=>j.id)||part.fork||part.owner?.loading||part.owner?.pending;
  $('outbox').innerHTML='<p>Локальный архив · '+esc(version.label)+'</p>'+
   '<button class="send" id="restoreHere" '+(lock?'disabled':'')+'>'+icon('undo')+'Восстановить '+esc(version.label)+'</button>';
  $('restoreHere').onclick=()=>restoreVersion(version.id);
  return
 }
 if(data.cloud&&!mine(part)&&!part.approved){
  $('outbox').innerHTML=observerActions(part);
  bindTakeover(part);
  $('startHere').onclick=()=>enterEditor();
  if($('suggest'))$('suggest').onclick=()=>post('suggest',{},'Замечания для команды сохранены. Монтаж не запущен.');
  return
 }
 if(part.error){
  const failed=part.error,canRetry=failed.revision?false:failed.kind==='edit'?!open&&!sent&&!part.approved:!!part.approved;
  box+='<p class="failed">'+esc(prose(failed.detail))+'</p>'+(canRetry?'<button class="linkbtn" id="retry">Повторить</button>':'');
  box+=recheckButton(failed);
 }
 if(part.approved){
  box+=returnActions();
  if(part.jobs.some(x=>x.kind==='release'||x.kind==='publish'))box+='<p>Готовлю утверждённый файл…</p>';
 }else{
  const received=data.cloud?teamNotes(part).length:0;
  const quick=received&&ownSelection(part);
  box=progressCard(part)+box;
  if(quick)box+='<button class="send" id="startDelivered">Запустить монтаж · '+quick.length+'</button>';
  if(j)box+='<button class="linkbtn" id="cancelJob">'+icon('undo')+'Вернуть из очереди</button>';
  if(!latest())box+='<p>Для отправки открой последнюю версию. Таймкоды этой версии сохранятся.</p>';
  if(open)box+='<button id="submit" class="send" '+(!latest()?'disabled':'')+'>'+icon('send')+'Отправить на правку · '+open+'</button>';
  if(open&&latest()&&!isPeer()&&!blockedForReview(part)&&open===part.drafts)box+='<button id="submitApprove" class="linkbtn">'+icon('check')+'Исправить и утвердить</button>';
  else if(!sent&&!received&&!open&&!part.jobs.length&&!part.error&&!part.notes.some(z=>z.resolved===part.latest))box+='<p>Собери замечания за просмотр и отправь их вместе.</p>';
 }
 $('outbox').innerHTML=(data.cloud?takeoverRow(part):'')+box;
 if(data.cloud)bindTakeover(part);
 if($('startDelivered')){
  const target=part,selection=ownSelection(target);
  $('startDelivered').onclick=()=>dispatchHere(target,selection)
 }
 if($('submit'))$('submit').onclick=()=>send(false);
 if($('submitApprove'))$('submitApprove').onclick=()=>send(true);
 if($('reopen'))$('reopen').onclick=reopen;
 if($('rollback'))$('rollback').onclick=rollbackMenu;
 if($('restoreHere'))$('restoreHere').onclick=()=>restoreVersion(version.id);
 if($('cancelJob'))$('cancelJob').onclick=()=>post('cancel',{job:j.id},j.revision?'Задача отменена':'Правки возвращены');
 if($('recheck'))$('recheck').onclick=()=>post('recheck',{job:part.error.id},'Проверка поставлена в очередь');
 if($('retry'))$('retry').onclick=()=>post(part.error.kind==='edit'?'retryEdit':'retry',{},'Задача в очереди')
}
$('notes').onclick=e=>{
 let b=e.target.closest('button[data-action]');if(!b)return;let z=part.notes.find(q=>q.id===+b.closest('[data-note]').dataset.note);
 if(!z)return;
 if(b.dataset.action==='dispatch')return dispatchNote(part,z);
 if(b.dataset.action==='seek')return openNote(z);
 if(b.dataset.action==='ref')return showReference(z.refs[+b.dataset.ref]);
 if(b.dataset.action==='discard')return confirmAction('Снять замечание?','<p>'+esc(z.text)+'</p>','Снять',()=>post('discard',{version:z.version,id:z.id},'Замечание снято'));
 amendNote(z)
};
$('doneToggle').onclick=()=>{hideDone=!hideDone;renderNotes();drawMarkers()};
function renderActivity(){
 let curr=part.jobs.find(j=>j.state==='running');
 $('sessionhead').innerHTML='<div class="row"><h3>Сессия '+number(n)+'</h3><div class="grow"></div>'+stateLabel(part)+'</div><p>'+esc(curr?.detail||part.stage||(part.approved?'Версия закреплена для итоговой сборки.':part.jobs.length?'Ждёт своей очереди.':!version.v?'Можно оставлять правки к черновику.':'Готово к просмотру. Новые правки останутся в этой сессии.'))+'</p>';
 $('sessionhead').insertAdjacentHTML('beforeend',sessionProvider(part,curr));
 if($('changeEngine'))$('changeEngine').onclick=providerDialog;
 $('log').innerHTML=part.events.map(e=>'<article class="event '+e.type+'"><small>'+esc(timeStr(e.stamp))+'</small><p>'+esc(prose(e.body))+'</p></article>').join('')
}
function setTab(active){activity=active;$('activity').hidden=!active;$('comments').hidden=active;$('commenttab').classList.toggle('selected',!active);$('activitytab').classList.toggle('selected',active)}
$('activitytab').onclick=()=>setTab(true);$('commenttab').onclick=()=>setTab(false);
function send(approve){
 if($('note').value.trim()){toast('Сохрани набранный комментарий перед отправкой');return}
 if(!mine(part))return;
 let text='<p><b>'+number(n)+' · '+esc(part.title)+'</b></p><p>Твоих замечаний — '+personalCount(part)+'. Сессия '+esc(engineName(part))+' возьмёт их в работу, когда завершит текущий монтаж. Можно сразу смотреть другой фрагмент.</p>';
 const files=part.notes.filter(z=>z.state==='draft'&&!z.author).reduce((a,z)=>a+(z.refs?.length||0),0);
 if(files)text+='<p>Сессия получит референсы · '+files+'. '+(data.cloud?'После монтажа они появятся в общем проекте.':'')+'</p>';
 if(approve)text+='<p>После выполнения этих правок версия будет утверждена без повторного просмотра. Если появятся новые замечания или параллельная версия, монтаж останется на проверке.</p>';
 confirmAction(approve?'Исправить и утвердить?':'Запустить монтаж на этом Mac?',text,approve?'Исправить и утвердить':'Начать монтаж',()=>post('submit',{approve},'Замечания переданы в сессию '+number(n),()=>setTab(true)))
}
$('accept').onclick=async()=>{
 if(pending)return;
 if(part.approved)return reopen();
 if($('note').value.trim()){toast('Сначала сохрани или убери набранную правку');return}
 $('accept').disabled=true;
 let saved=await post('approve',{},'Утверждено · '+number(n)+' '+part.title);
 if(!saved)renderPart()
};
function overview(active){
 let list=ordered();if(active)list.sort((a,b)=>Number(!!(b.busy||b.jobs.length||b.error))-Number(!!(a.busy||a.jobs.length||a.error)));
 modal(active?'Фоновые сессии':'Готовность выпуска','<div class="msg"><p>'+(active?'Сейчас в работе — '+data.active+'. Правки одного фрагмента выполняются по очереди. Другие фрагменты могут монтироваться параллельно.':'Утверждено '+data.completed+' из '+data.parts.length+'. Пока есть открытые фрагменты, общая сборка недоступна.')+'</p></div><div class="dlglist">'+list.map(p=>'<button class="itemlink" data-n="'+p.n+'"><span>'+number(p.n)+' · '+esc(p.title)+(active?'<small>'+esc(engineName(p,true))+' · '+esc(p.jobs.find(j=>j.state==='running')?.detail||p.stage||p.error?.detail||(p.jobs.length?'В очереди':'Своя история'))+'</small>':'')+'</span>'+stateLabel(p)+'</button>').join('')+(!list.length?'<div class="emptylist">Все текущие задачи завершены</div>':'')+'</div>');
 document.querySelectorAll('.itemlink').forEach(b=>b.onclick=()=>{openPart(+b.dataset.n);setTab(active)})
}
$('workers').onclick=()=>overview(true);$('progress').onclick=()=>overview(false);
$('keys').onclick=()=>modal('Горячие клавиши','<div class="msg">'+[['Создать проект','⌘','N'],['Открыть проект','⌘','O'],['Воспроизвести или остановить','Пробел'],['На один кадр','←','→'],['На пять секунд','Shift','← / →'],['Комментарий к кадру','C'],['Удалить логический момент','X / Ч'],['Начало и конец отрезка','I','O'],['Перейти к тому же моменту','R'],['Развернуть слайд в исходнике','S'],['Развернуть сетку Zoom','Z'],['Звук','M'],['Весь экран','F'],['Сохранить правку','Enter'],['Новая строка','Shift','Enter']].map(([t,...k])=>'<div class="keyrow"><span>'+t+'</span>'+k.map(x=>'<kbd>'+x+'</kbd>').join('')+'</div>').join('')+'</div>');
function comment(){if(!version)return;if(version.archive){toast('Для правок сначала восстанови архивную версию.');return}if(part.approved){toast('Утверждено. Чтобы добавить правки, верни фрагмент в работу.');return}if(document.fullscreenElement)document.exitFullscreen();setTab(false);if(!$('note').value&&!rangeOpen)setPoint();$('note').focus()}
document.addEventListener('keydown',e=>{
 if($('refPreview').open)return;
 if(e.key==='Escape'){if(!$('dialog').open&&$('viewport').dataset.view){focusPicture();e.preventDefault();return}menus();$('mask').click();return}
 if(e.ctrlKey||e.altKey||e.metaKey||!version||$('dialog').open||e.target.matches?.('input:not([type=range]),textarea,select'))return;
 if(e.code==='KeyX'||(!e.code&&['x','ч'].includes(e.key?.toLowerCase()))){
  if(e.shiftKey||e.defaultPrevented||e.isComposing||e.target.isContentEditable||$('workspace').hidden)return;
  e.preventDefault();if(!e.repeat)cutMoment();return
 }
 const k=e.code,keys={Space:toggle,KeyC:comment,KeyI:startRange,KeyO:endRange,KeyM:()=>$('mute').click(),KeyF:()=>$('full').click(),KeyR:()=>$('link').click(),KeyS:()=>focusPicture('slide'),KeyZ:()=>focusPicture('grid'),ArrowLeft:()=>jump(frame()-(e.shiftKey?150:1)),ArrowRight:()=>jump(frame()+(e.shiftKey?150:1)),Slash:()=>$('keys').click()};
 if(keys[k]){e.preventDefault();keys[k]()}
});
window.addEventListener('pagehide',saveDraft);window.addEventListener('hashchange',()=>{let x=location.hash.match(/part=(\d+)/);if(x&&data&&+x[1]!==n)openPart(+x[1])});
const native=window.webkit?.messageHandlers?.mac;
$('download').onclick=e=>{if(native){e.preventDefault();native.postMessage({action:'save',project:projectKey,vid:version.id,name:number(n)+' — '+part.title+' — '+version.label+'.mp4'})}};
