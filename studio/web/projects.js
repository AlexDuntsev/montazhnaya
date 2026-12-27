"use strict";
// Project-specific media, notes and playheads stay in the same project even on a restart.
let standaloneLibrary=false;
function startLibrary(){
 standaloneLibrary=true;
 $('projectname').textContent='Все проекты';
 $('preparing').hidden=false;$('workspace').hidden=true;
 $('progress').hidden=true;$('workers').hidden=true;
 $('impState').textContent='Монтажная';$('impTitle').textContent='Начни с исходников';
 $('impMeter').hidden=true;$('impMsg').textContent='Выбери видео или папку, задай порядок фрагментов и оставляй правки к конкретным кадрам.';
 $('retryImport').textContent='Новый проект';$('retryImport').hidden=false;$('retryImport').onclick=window.newProject
}
const projectURL=id=>'/?project='+encodeURIComponent(id);
const playhead=()=>scope+'-watch-'+version.id;
function rememberFrame(){
 if(!version||loading||!v.readyState)return;
 const at=frame();
 if(Number.isFinite(at))localStorage.setItem(playhead(),JSON.stringify({mode:lane,at:at>=frames()-2?0:at}))
}
function readPosition(){
 try{const pos=JSON.parse(localStorage.getItem(playhead())||'{}');
  return Number.isInteger(pos.at)&&pos.at>=0?pos:{}
 }catch(e){return {}}
}
function switchProject(id){
 rememberFrame();saveDraft();v.pause();
 if(id===projectKey&&data){closeModal();return}
 location.replace(projectURL(id))
}
window.addEventListener('pagehide',rememberFrame);
setInterval(()=>{if(!v.paused)rememberFrame()},1200);
v.addEventListener('pause',rememberFrame);
v.addEventListener('seeked',rememberFrame);
$('dialog').addEventListener('close',()=>{
 if($('dialog').open)return;
 const full=$('master');if(full){full.pause();full.removeAttribute('src');full.load()}
 $('dialog').classList.remove('wide','projection')
});
function panel(title,body,kind=''){
 if($('master'))$('master').pause();
 $('dialog').classList.remove('wide','projection');if(kind)$('dialog').classList.add(kind);
 modal(title,body)
}
async function library(body){
 const res=await fetch('/api/library',{method:body?'POST':'GET',cache:'no-store',headers:{'X-Pitch-Request':token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});
 const info=await res.json();
 if(!res.ok)throw Error(info.error||'Не удалось открыть список проектов.');
 return info
}
function displayImport(s){
 const waiting=s.state!=='ready';
 $('workspace').hidden=waiting;$('preparing').hidden=!waiting;
 $('workers').disabled=waiting;$('progress').disabled=waiting;
 if(!waiting)return false;
 const broken=s.state==='error';
 $('retryImport').hidden=!broken;$('retryImport').disabled=false;
 $('impState').textContent=broken?'Подготовка прервана':'Готовлю фрагменты  ·  '+(s.done||0)+' / '+s.total;
 $('impTitle').textContent=data.project;
 $('impMsg').textContent=s.text||'Читаю исходные записи…';
 $('impMeter').firstElementChild.style.width=(100*(s.done||0)/Math.max(s.total,1))+'%';
 document.title=data.project+' — Монтажная';return true
}
$('retryImport').onclick=async()=>{
 $('retryImport').disabled=true;
 try{await library({action:'retry',key:projectKey});await refresh(true)}
 catch(e){$('impMsg').textContent=e.message;$('retryImport').disabled=false}
};
function showFolder(){native?.postMessage({action:'folder',project:projectKey})}
$('watch').onclick=()=>{
 if(!data.final)return;
 v.pause();rememberFrame();
 panel(data.project,'<div class="masterbody"><video controls playsinline id="master" preload="metadata"></video><div class="row"><span>'+tc(data.final.frames)+'　·　'+data.completed+' фрагм.　·　1080p</span><div class="grow"></div>'+(native?'<button id="openResult" class="secondary">'+icon('folder')+' В Finder</button>':'')+'</div></div>','projection');
 $('master').src=route('/media/final');$('master').play().catch(()=>{});
 if($('openResult'))$('openResult').onclick=()=>native.postMessage({action:'result',project:projectKey})
};
let draftProject=null,importing=false;
async function projects(){
 if(importing)return;
 v.pause();saveDraft();rememberFrame();
 panel('Видеопроекты','<div class="dlglist" id="library"><div class="emptylist">Открываю проекты…</div></div><div class="libfoot"><button id="finder" title="Открыть папку проекта" class="secondary">'+icon('folder')+' В Finder</button><div class="grow"></div><button id="joinCloud" class="secondary">С Диска</button><button id="make" class="primary">'+icon('plus')+' '+(draftProject?.items?.length?'Продолжить создание':'Новый проект')+'</button></div>');
 $('joinCloud').onclick=()=>openCloud('join');$('make').onclick=window.newProject;$('finder').onclick=showFolder;$('finder').hidden=!native||!data;
 const host=$('library');
 try{
  const catalog=await library();
  if(host!==$('library'))return;
  host.innerHTML=catalog.projects.map(p=>{
   const selected=p.id===projectKey;
   const desc=p.status.state==='error'?'Подготовка прервана':p.status.state==='working'?'Готовлю видео · '+p.status.done+' / '+p.status.total:'Принято '+p.accepted+' из '+p.count+(p.jobs?'　·　В работе '+p.jobs:'');
   return '<button class="itemlink libproject '+(selected?'current':'')+'" data-key="'+esc(p.id)+'"><i>'+icon('film')+'</i><span>'+esc(p.title)+'<small>'+esc(desc)+'</small></span>'+(selected?icon('check'):icon('right'))+'</button>'
  }).join('')||'<div class="emptylist">Добавь первое видео, чтобы начать монтаж.</div>';
  if(native&&!projectKey&&data&&!data.generic)host.innerHTML+='<button class="itemlink inspectSources">'+icon('folder')+' Проверенные камеры и записи</button>';
  host.onclick=e=>{
   let button=e.target.closest('button');
   if(button?.classList.contains('inspectSources')){closeModal();native?.postMessage({action:'sources'});return}
   if(button?.hasAttribute('data-key'))switchProject(button.dataset.key)
  }
 }catch(e){host.textContent=e.message}
}
$('projects').onclick=projects;$('browseWork').onclick=projects;
function splitPoints(item){
 let text=item.points.trim();
 if(!text)return [];
 let parts=text.split(/[\s,;]+/).filter(Boolean).map(val=>{
  let t=val.match(/^(?:(\d+):)?(\d+):([0-5]?\d)(?:[.](\d{1,3}))?$/);
  if(!t||t[1]&&+t[2]>59)throw Error('Для разрезов укажи минуты и секунды, например 01:15, 03:40.');
  return Math.round(((+(t[1]||0)*60 + +t[2])*60 + +t[3] + Number('0.'+(t[4]||0)))*30)
 });
 if(parts.some((t,i)=>t-(parts[i-1]||0)<10||item.frames-t<10))throw Error('В «'+item.name+'» проверь порядок и время разрезов. Между ними нужно хотя бы 10 кадров.');
 return parts
}
function importMessage(msg='',bad=false){
 const el=$('projectError');if(!el)return;
 el.textContent=msg;el.hidden=!msg;el.classList.toggle('warn',bad)
}
function updateAction(){
 const b=$('startProject');if(!b)return;
 let count=draftProject.items.length,ok=!!count&&!!draftProject.title.trim()&&!importing;
 try{for(let x of draftProject.items)count+=splitPoints(x).length;if(count>500)throw Error('В проекте может быть до 500 фрагментов.');
 if($('projectError').dataset.kind==='cuts'){importMessage();$('projectError').dataset.kind=''}
 }catch(e){ok=false;$('projectError').dataset.kind='cuts';importMessage(e.message,true)}
 b.disabled=!ok;b.textContent=count?'Создать проект · '+count:'Создать проект';
 $('addMedia').disabled=importing;$('mediaCount').textContent=draftProject.items.length?'Исходники  ·  '+draftProject.items.length:'Исходники'
}
function renderMedia(){
 const list=$('mediaList');if(!list)return;
 list.innerHTML=draftProject.items.map((it,i)=>'<div class="mediaRow" data-pos="'+i+'"><strong>'+num(i+1)+'</strong><div><input aria-label="Название фрагмента '+(i+1)+'" maxlength="64" value="'+esc(it.title)+'" data-k="title"><small title="'+esc(it.name)+'">'+esc(it.name)+'　·　'+it.width+' × '+it.height+'　·　'+tc(it.frames)+(it.audio?'':'　·　Без звука')+'</small></div><label>Разрезы<input aria-label="Разрезы '+(i+1)+'" placeholder="01:15, 03:40" value="'+esc(it.points)+'" data-k="points" spellcheck="false"></label><div class="row"><button class="icon rise" aria-label="Поднять" title="Поднять" data-shift="-1" '+(i===0?'disabled':'')+'>'+icon('chev')+'</button><button class="icon" aria-label="Опустить" title="Опустить" data-shift="1" '+(i===draftProject.items.length-1?'disabled':'')+'>'+icon('chev')+'</button><button class="icon" aria-label="Убрать" title="Убрать из проекта" data-shift="0">'+icon('close')+'</button></div></div>').join('');
 $('emptyMedia').hidden=!!draftProject.items.length;list.hidden=!draftProject.items.length;updateAction()
}

window.newProject=()=>{
 if(importing)return;
 saveDraft();rememberFrame();v.pause();
 draftProject??={title:'',brief:'',items:[],editFirst:false,provider:data?.provider||'codex'};
 panel('Новый проект', '<div class="newbody"><div class="newfields"><label>Название<input id="filmName" maxlength="54" placeholder="Например, «Пилот»"></label><label>Задача для монтажа <span>· по желанию</span><textarea rows="2" maxlength="4000" id="filmBrief" placeholder="Что оставить, какие моменты выделить, какой нужен темп"></textarea></label></div>'+
 '<div class="newmedia row"><b id="mediaCount"></b><div class="grow"></div><button id="addMedia" class="secondary">'+icon('plus')+' Видео или папка</button></div>'+
 '<div id="emptyMedia">'+icon('film')+'<b>Добавь записи с этого Mac</b><p>Каждое видео станет отдельным фрагментом. Длинное можно разделить по таймкодам.</p></div><div id="mediaList"></div>'+
 '<p class="formhint">Порядок в списке задаёт порядок в выпуске. Разрезы вводи через запятую в формате ММ:СС. Чтобы оставить видео целиком, пропусти поле.</p>'+
 '<label class="engineSelect">Провайдер монтажа <select id="newProvider"><option value="codex">Codex</option><option value="claude">Claude Code</option><option value="antigravity">Antigravity</option></select></label>'+
 '<label class="optin"><input type="checkbox" id="editFirst"><span><b>Сразу начать монтаж</b><small>Для каждого фрагмента откроется своя фоновая сессия. Без галочки сначала можно посмотреть записи и отметить правки.</small></span></label>'+
 '<p hidden id="projectError" role="status"></p><div class="row newactions"><button id="backLib" class="plain">'+icon('left')+' Проекты</button><div class="grow"></div><button id="startProject" class="primary" disabled>Создать проект</button></div></div>','wide');
 $('filmName').value=draftProject.title;$('filmBrief').value=draftProject.brief;$('editFirst').checked=draftProject.editFirst;
 $('filmName').oninput=e=>{draftProject.title=e.target.value;updateAction()};
 $('filmBrief').oninput=e=>draftProject.brief=e.target.value;
 $('newProvider').value=draftProject.provider;$('newProvider').onchange=e=>draftProject.provider=e.target.value;
 $('editFirst').onchange=e=>draftProject.editFirst=e.target.checked;
 $('mediaList').oninput=e=>{let it=draftProject.items[+e.target.closest('[data-pos]').dataset.pos];it[e.target.dataset.k]=e.target.value;updateAction()};
 $('mediaList').onclick=e=>{
  let b=e.target.closest('button');if(!b)return;
  let i=+b.closest('[data-pos]').dataset.pos,j=+b.dataset.shift,items=draftProject.items;
  if(!j)items.splice(i,1);else if(i+j>=0&&i+j<items.length)[items[i],items[i+j]]=[items[i+j],items[i]];
  renderMedia()
 };
 $('backLib').onclick=projects;
 $('addMedia').onclick=()=>{
  if(native)native.postMessage({action:'choose'});
  else importMessage('Чтобы добавить видео, открой «Монтажную» на Mac.',true)
 };
 $('startProject').onclick=async()=>{
  if(importing)return;
  const items=draftProject.items.map(x=>({token:x.token,title:x.title,cuts:splitPoints(x)}));
  importing=true;updateAction();importMessage('Создаю проект…');$('close').disabled=true;$('backLib').disabled=true;
  try{
   const next=await library({action:'create',title:draftProject.title,brief:draftProject.brief,items,provider:draftProject.provider,editFirst:draftProject.editFirst});
   draftProject=null;switchProject(next.id)
  }catch(e){importing=false;importMessage(e.message,true);updateAction();$('close').disabled=false;$('backLib').disabled=false}
 };
 renderMedia();$('filmName').focus()
};
window.macEvent=async payload=>{
 if(payload.action==='syncFolder'){syncFolderSelected(payload.path);return}
 if(payload.action==='error'){toast(payload.message);return}
 if(payload.action!=='files'||!payload.paths?.length||importing)return;
 if(!$('mediaList')||!$('dialog').open)window.newProject();
 importing=true;updateAction();importMessage('Проверяю видео и длительность…');
 try{
  const {items,rejected}=await library({action:'inspect',paths:payload.paths});
  let added=0;
  for(let it of items){
   if(draftProject.items.some(x=>x.tag===it.tag))continue;
   draftProject.items.push({...it,title:it.name.replace(/\.[^.]+$/,''),points:''});added++
  }
  if(!draftProject.title&&draftProject.items.length){
   draftProject.title=draftProject.items[0].title.slice(0,54);
   if($('filmName'))$('filmName').value=draftProject.title
  }
  importMessage(rejected?.length?'Не читаются файлы '+rejected.slice(0,4).join(', '):!added?'Эти записи уже добавлены.':'',!!rejected?.length)
 }catch(e){importMessage(e.message,true)}
 finally{importing=false;renderMedia()}
};
$('dialog').addEventListener('cancel',e=>{if(importing)e.preventDefault()});
if(!search.has('project')&&!search.has('library')&&/^[a-f0-9]{32}$/.test(lastProject)){
 location.replace(projectURL(lastProject))
}else{
 const saved=Number(localStorage.getItem('montage-rate'));
 if(rates.includes(saved)){rate=saved;$('speed').textContent=rate+'×'}
 refresh(true).then(()=>{if(search.has('library'))projects()});
 setInterval(()=>{if(!document.hidden)refresh()},2300);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();else rememberFrame()})
}

// The native controller supplies a signed Sparkle offer. Never take release
// metadata, download URLs or shell commands from a project or from its peers.
(()=>{
 const button=$('installUpdate'),badge=$('appVersion');
 function save(){
  if(!version||standaloneLibrary)return;
  saveDraft();
  rememberFrame();
 }
 window.studioRelease=payload=>{
  const label=typeof payload?.version==='string'?payload.version:'';
  const enabled=!!native&&/^\d+\.\d+\.\d+$/.test(label);
  button.hidden=!enabled;
  button.disabled=!!payload?.busy;
  button.querySelector('span').textContent=button.disabled?'Обновление…':'Обновиться';
  button.title=enabled?'Установить «Монтажную» '+label:'';
  button.setAttribute('aria-label',button.title);
  if(payload?.message)toast(payload.message,4600);
 };
 window.studioUpdateReady=async prepare=>{
  if(pending||importing||(version&&refBusy())||$('dialog').open||$('refPreview').open)
   return {ready:false,reason:'Сначала заверши действие в открытом окне.'};
  save();
  const status=await library({action:prepare?'updatePrepare':'updateStatus'});
  if(prepare&&status.ready){v.pause();save();document.body.inert=true}
  return status
 };
 window.studioCancelUpdate=async()=>{
  document.body.inert=false;
  await library({action:'updateCancel'});
 };
 window.studioBeforeQuit=async()=>{
  save();
  if(!standaloneLibrary)await library({action:'flushOnQuit'});
 };
 button.onclick=()=>{if(!button.hidden&&!button.disabled)native?.postMessage({action:'installRelease'})};
 badge.disabled=!native;
 badge.onclick=()=>native?.postMessage({action:'probeRelease'});
 native?.postMessage({action:'releaseInfo'});
})();
