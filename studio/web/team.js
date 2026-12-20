"use strict";
const engines={codex:'Codex',claude:'Claude Code',antigravity:'Antigravity',local:'На Mac'};
const personalCount=p=>p.notes.filter(z=>z.state==='draft'&&!z.author).length;
const isPeer=()=>data?.cloud?.role==='peer';
const engineKey=p=>p?.provider||data?.provider||'codex';
const engineName=(p,current=false)=>engines[current?(p?.jobs.find(j=>j.kind==='edit')?.provider||engineKey(p)):engineKey(p)]||'Сессия';
const noteLabel=(z,done)=>({draft:z.author?'От соавтора':'Сохранено',sending:'На этом Mac',delivered:'На Диске',received:'Передано команде',sent:'В работе',done:done?'Учтено · '+esc(done):'Учтено'})[z.state]||'';
const mine=p=>!data?.cloud||!!p?.owner?.mine&&!p.owner.pending;
const who=p=>p?.owner?.mine?'Моя часть':p?.owner?.name||'Свободно';
const blockedForReview=p=>!!p?.owner&&(p.owner.pending||p.owner.held&&!p.owner.mine);
function labelOwner(p){
 if(!p?.owner||p.approved)return '';
 const o=p.owner;
 const msg=o.pending?'Ждём подтверждения':o.waiting?'Версия на этом Mac':o.mine?'У меня':o.held?'Участник · '+o.name:'';
 return msg?'<span class="byline '+(o.mine?'mine':'')+'">'+esc(msg)+'</span>':''
}
const availableFor=(p,mode)=>{
 let o=p.owner;
 return !!o&&!!p.latest&&!o.pending&&!p.busy&&!p.jobs.length&&
  (mode==='claim'?!p.approved&&!o.held:o.mine&&!o.waiting)
};
function ownerTools(){
 const a=$('chooseParts'),b=$('partOwner'),d=data?.cloud;
 a.hidden=b.hidden=!d||!part;
 if(!d||!part)return;
 const count=data.parts.filter(p=>p.owner?.mine).length;
 a.querySelector('span').textContent=count?'Мои части · '+count:'Взять части в работу';
 const o=part.owner;
 b.hidden=!!part.approved||!o;
 if(b.hidden)return;
 b.classList.toggle('mine',o.mine);
 b.classList.toggle('locked',o.held&&!o.mine);
 let mode=o.mine?'release':'claim';
 b.textContent=o.pending?(o.mine?'Передаю…':'Запрос отправлен'):o.waiting?'Передаю версию…':o.mine?'Моя часть':o.held?o.name:'Взять в работу';
 b.disabled=!availableFor(part,mode);
 b.title=o.info|| (o.pending?'Ожидаем подтверждения от основного Mac':o.waiting?'Дожидаюсь передачи новой версии':o.mine?'Освободить часть':o.held?'Монтирует '+o.name:'Взять только этот фрагмент на свой Mac');
 b.onclick=()=>ownershipPanel(mode,true);
}
function ownershipPanel(mode='claim',single=false){
 if(!part||!data?.cloud||!pauseForTools())return;
 const initial=ordered(),chosen=new Set();
 const read=t=>initial.find(p=>p.n===t);
 function reset(){
  chosen.clear();
  if(availableFor(read(n),mode))chosen.add(n)
 }
 reset();
 panel('Распределение частей','<div class="teamform assignPanel"><div class="switch teamseg" id="assignModes"><button data-mode="claim">Взять в работу</button><button data-mode="release">Освободить</button></div>'+
 '<p id="assignHint"></p><div class="row"><b id="assignCount"></b><div class="grow"></div><button id="assignOne" class="plain">Текущая</button><button id="assignAll" class="plain">Все свободные</button></div>'+
 '<div id="assignList"></div><p id="assignError" class="warn" hidden></p>'+
 '<div class="row"><span class="hint" id="coord"></span><div class="grow"></div><button class="primary" id="takeParts"></button></div></div>','wide');
 const confirm=$('takeParts'),list=$('assignList');
 function render(){
  const taking=mode==='claim';
  const can=initial.filter(p=>availableFor(p,mode));
  for(let b of $('assignModes').children)b.classList.toggle('selected',b.dataset.mode===mode);
  const s=data.cloud;
  $('assignHint').textContent=taking?'Монтаж выбранных частей пойдёт только на этом Mac. Остальные смогут смотреть и оставлять замечания.':'Завершённые версии останутся в проекте. Сразу после отправки этот Mac прекратит монтаж этих частей. Другая студия сможет забрать их после синхронизации.';
  $('coord').textContent=isPeer()?'Выбор подтвердит основной Mac, когда он в сети.':'Этот Mac подтверждает распределение частей.';
  $('assignCount').textContent='Выбрано '+chosen.size+' из '+can.length;
  $('assignOne').disabled=!availableFor(read(n),mode);
  $('assignAll').disabled=!can.length;
  $('assignAll').textContent=chosen.size&&chosen.size===can.length?'Снять выбор':taking?'Все свободные':'Все мои';
  confirm.textContent=(taking?'Взять в работу':'Освободить')+(chosen.size?' · '+chosen.size:'');
  confirm.disabled=!chosen.size||pending;
  const scroll=list.scrollTop;
  list.innerHTML=initial.map(p=>{
    const o=p.owner||{};
    const state=o.pending?'На подтверждении':p.approved?'Утверждено':o.waiting?'Передаётся':p.jobs.length?'В работе · '+who(p):who(p);
    return '<label class="batchPick"><input type="checkbox" data-number="'+p.n+'" '+(chosen.has(p.n)?'checked':'')+' '+(availableFor(p,mode)?'':'disabled')+'><span>'+number(p.n)+'</span><strong>'+esc(p.title)+'</strong><em class="'+(o.mine?'mine':'')+'">'+esc(state)+'</em></label>'
  }).join('');
  list.scrollTop=scroll
 }
 list.onchange=e=>{const i=+e.target.dataset.number;e.target.checked?chosen.add(i):chosen.delete(i);render()};
 $('assignOne').onclick=()=>{reset();render()};
 $('assignAll').onclick=()=>{
  const can=initial.filter(p=>availableFor(p,mode));const fill=chosen.size<can.length;
  chosen.clear();if(fill)for(const p of can)chosen.add(p.n);render()
 };
 $('assignModes').onclick=e=>{let b=e.target.closest('button');if(!b)return;mode=b.dataset.mode;reset();render()};
 confirm.onclick=async()=>{
  if(pending||!chosen.size)return;
  const targets=initial.filter(p=>chosen.has(p.n)).map(p=>({n:p.n,version:p.latest,epoch:p.owner.epoch}));
  confirm.disabled=true;
  const ok=await post('assignment',{mode,targets},isPeer()?'Запрос сохранён. Ждём основной Mac.':mode==='claim'?'На этом Mac · '+targets.length:'Освобождено · '+targets.length);
  if($('takeParts')!==confirm)return;
  if(ok){closeModal();filter='all';showLists()}
  else{warn('assignError',$('toast').textContent);render()}
 };
 render();
 if(single)list.querySelector('[data-number="'+n+'"]')?.scrollIntoView({block:'center'})
}
$('chooseParts').onclick=()=>ownershipPanel();
function observerActions(p){
 const o=p.owner;
 const count=p.notes.filter(x=>x.state==='draft'&&!x.author).length;
 const pending=p.notes.some(x=>x.state==='sending'),sent=p.notes.some(x=>x.state==='delivered');
 let status=o?.pending?'Ждём подтверждения распределения.':o?.held?'Монтирует '+o.name+'. Здесь можно передать замечания.':'Часть свободна. Возьми её в работу для монтажа на этом Mac.';
 if(pending)status='Замечания сохранены до подключения Диска.';
 else if(sent)status='Замечания уже на Диске.';
 if(o?.info)status=o.info;
 return '<p>'+esc(status)+'</p><button class="send" id="suggest" '+(count&&latest()?'':'disabled')+'>'+icon('send')+'Передать замечания'+(count?' · '+count:'')+'</button>'
}

function sessionProvider(p,job){
 const ready=data.cloud?.readyParts?.[p.n]===lastV(p)?.v;
 return '<div class="sessionEngine"><span>'+esc(engineName(p,true))+(data.cloud?' · '+(ready?'На Диске':'Ждёт Диск'):' · На Mac')+'</span>'+
 (mine(p)?'<button class="plain" id="changeEngine">Сменить</button>':'')+'</div>'
}
function incoming(){
 return !data?.cloud?[]:ordered().filter(mine).flatMap(p=>p.notes.filter(z=>['draft','received'].includes(z.state)&&z.author).map(z=>({p,z})))
}
function teamInbox(){
 if(!part||!pauseForTools())return;
 const rows=incoming();
 if(!rows.length){toast('Все входящие разобраны');return}
 panel('Правки команды','<div class="teamform"><p>Отметь, что передать в монтаж. Замечания к одной части уйдут вместе. Твои черновики останутся на месте.</p>'+
 '<div class="row"><button id="incomingAll" class="plain">Выбрать к текущим версиям</button><div class="grow"></div><span class="hint" id="incomingCount"></span></div>'+
 '<div class="incomingList">'+rows.map(({p,z})=>{
  const label=p.versions.find(x=>x.id===z.version)?.label||'';
  const timing=z.whole?'Весь фрагмент':(z.lane==='raw'?'Исходник':'Монтаж')+' · '+tc(z.at,true)+(z.until?' – '+tc(z.until-1,true):'');
  return '<div class="incomingLine"><label><input type="checkbox" value="'+z.id+'" '+(p.approved?'disabled':'')+'><div>'+
   '<b>'+number(p.n)+' · '+esc(p.title)+'</b><small>'+esc(z.author)+' · '+esc(label)+' · '+timing+'</small><p>'+esc(z.text)+'</p>'+
   (p.approved?'<strong>Сначала верни часть в работу</strong>':p.latest!==z.version?'<strong>К предыдущей версии</strong>':'')+
   '</div></label><button class="plain" data-open="'+z.id+'">Показать</button></div>'
 }).join('')+'</div><p id="inboxError" class="warn" hidden></p>'+
 '<div class="row"><div class="grow"></div><button id="sendSelected" class="primary" disabled>Отправить на правку</button></div></div>','wide');
 const selected=new Set();
 const box=$('sendSelected'),all=$('incomingAll');
 function paint(){
  const count=selected.size;
  $('incomingCount').textContent='Выбрано '+count+' из '+rows.length;
  all.textContent=count?'Снять выбор':'Выбрать к текущим версиям';
  box.disabled=!count||count>500;
  box.textContent='Отправить на правку'+(count?' · '+count:'');
  warn('inboxError',count>500?'Отправь до 500 замечаний за один раз.':'');
 }
 const list=document.querySelector('.incomingList');
 list.onchange=e=>{let id=+e.target.value;if(e.target.checked)selected.add(id);else selected.delete(id);paint()};
 list.onclick=e=>{
  const b=e.target.closest('button[data-open]');if(!b)return;
  const {p,z}=rows.find(r=>r.z.id===+b.dataset.open);
  closeModal();openPart(p.n,z.version,z.lane,z.at)
 };
 all.onclick=()=>{
  const choosing=!selected.size;
  selected.clear();
  if(choosing)rows.filter(r=>!r.p.approved&&r.p.latest===r.z.version).forEach(r=>selected.add(r.z.id));
  for(let b of list.querySelectorAll('input'))b.checked=selected.has(+b.value);
  paint()
 };
 box.onclick=async()=>{
  if(pending||!selected.size)return;
  const selection=rows.filter(r=>selected.has(r.z.id)).map(({p,z})=>({id:z.id,latest:p.latest,version:z.version,nonce:z.nonce,text:z.text}));
  if(new TextEncoder().encode(JSON.stringify(selection)).length>510000){warn('inboxError','Слишком много текста. Отправь в два приёма.');return}
  box.disabled=true;
  const ok=await post('dispatch',{selection},'Передано в монтаж · '+selection.length);
  if($('sendSelected')!==box)return;
  if(ok){closeModal();setTab(true)}
  else{paint();warn('inboxError',$('toast').textContent)}
 };
 paint()
}
$('inbox').onclick=teamInbox;

function teamHeader(){
 const el=$('cloud'),d=data?.cloud;
 let flag=!d?'off':d.paused?'paused':d.error||!d.authorized?'warn':d.pending?'sync':'ok';
 el.dataset.status=flag;
 el.querySelector('span').textContent=d?(isPeer()?'Соавтор':'Диск'):'Диск';
 el.title=d?(d.paused?'Обмен на паузе':d.error||d.pending||(d.last?'Синхронизировано · '+timeStr(d.last):'Диск подключён')):'Совместная работа · ⌘G';
 ownerTools();
 $('provider').hidden=!part;
 $('provider').querySelector('span').textContent=engineName(mine(part)?part:null);
 $('provider').title='На этом Mac · '+engineName(mine(part)?part:null);
 $('bulk').disabled=!data?.parts?.length;
 const count=incoming().length;
 $('inbox').hidden=!count;
 $('inbox').querySelector('span').textContent=count;
}
function pauseForTools(){
 if(importing)return false;
 v.pause();rememberFrame();saveDraft();return true
}
function providerDialog(){
 if(!part||!pauseForTools())return;
 const target=n,old=part,project=data.provider,scope=data.cloud?'Все мои части':'Весь проект';
 panel('Провайдер монтажа','<div class="teamform"><div class="switch teamseg" id="engineScope"><button class="selected" data-i="one">Фрагмент '+number(n)+'</button><button data-i="project">'+scope+'</button></div>'+
 '<p id="engineHint"></p><div id="engines"></div><p class="hint">Провайдер получит задачу и доступ к материалам этой части на Mac. Для каждого провайдера сохраняется своя история. Запущенные и поставленные в очередь задачи продолжат работу с прежним выбором.</p>'+
 '<p id="engineError" class="warn" role="status" hidden></p><div class="row"><button id="checkTools" class="plain">Проверить вход</button><div class="grow"></div><button id="applyEngine" class="primary">Применить</button></div></div>');
 let whole=!mine(old),selection=whole?project:old.provider||'',tools=[],checking=false,check=0;
 if(whole){
  const [one,all]=$('engineScope').children;
  one.disabled=true;one.classList.remove('selected');all.classList.add('selected')
 }
 const host=$('engines');
 function render(){
  if($('engines')!==host)return;
  $('engineHint').textContent=whole?'Заменит выбор для этого проекта только на твоём Mac. У других участников настройки сохранятся.':'Выбор для «'+old.title+'». В проекте по умолчанию '+engines[project]+'.';
  let items=(whole?[]:[['','Как в проекте']]).concat(Object.entries(engines).filter(x=>x[0]!=='local'));
  host.innerHTML=items.map(([id,label])=>{
   const t=tools.find(x=>x.key===id);
   let status=!id?engines[project]:!t?'Проверяю…':!t.installed?'Не установлен':t.signedIn===true?'Вход выполнен':t.signedIn===false?'Нужен вход':'Не удалось проверить вход';
   let link=t&&!t.installed&&native?'<button class="setup" data-docs="'+id+'">Установка</button>':t?.installed&&t.signedIn===false?'<button class="setup" data-login="'+id+'">Войти</button>':'';
   return '<div class="engineRow '+(selection===id?'active':'')+'"><button role="radio" aria-checked="'+(selection===id)+'" data-pick="'+id+'"><i></i><span>'+label+'<small>'+esc(status)+(id&&!whole&&old.sessions.includes(id)?' · Есть история':'')+'</small></span></button>'+link+'</div>'
  }).join('');
  $('applyEngine').disabled=!!selection&&tools.some(t=>t.key===selection&&!t.installed)
 }
 async function refreshAuth(){
  if(checking)return;
  checking=true;
  const i=++check;
  try{const r=await library({action:'providers'});if(i===check){tools=r.providers;render()}}
  catch(e){if($('engines')===host)warn('engineError',e.message)}
  finally{checking=false}
 }
 $('engineScope').onclick=e=>{let b=e.target.closest('button');if(!b)return;whole=b.dataset.i==='project';for(const bt of $('engineScope').children)bt.classList.toggle('selected',bt===b);selection=whole?project:old.provider||'';render()};
 host.onclick=async e=>{
  let b=e.target.closest('button');if(!b)return;
  if(b.hasAttribute('data-pick')){selection=b.dataset.pick;render()}
  if(b.dataset.docs)native?.postMessage({action:'providerDocs',key:b.dataset.docs});
  if(b.dataset.login){
   b.disabled=true;
   try{await library({action:'providerLogin',provider:b.dataset.login});warn('engineError','Заверши вход в браузере и нажми «Проверить вход».')}
   catch(err){warn('engineError',err.message)}
   finally{b.disabled=false}
  }
 };
 $('checkTools').onclick=refreshAuth;
 $('applyEngine').onclick=async()=>{
  if(pending)return;
  const saved=await post('provider',{n:whole?null:target,provider:selection,reset:whole},engines[selection||project]+' · '+(whole?scope:'фрагмент '+number(target)));
  if(saved&&$('engines')===host)closeModal()
 };
 render();refreshAuth()
}
$('provider').onclick=providerDialog;
function warn(id,text){
 let el=$(id);if(!el)return;
 el.hidden=!text;el.textContent=text
}

let cloudFolder='',loginTimer,dialogMode;
const cloudCall=(action,extras={})=>library({action,key:projectKey,...extras});
function syncFolderSelected(path){
 if(!$('driveAddress')||!$('dialog').open)return;
 cloudFolder=path;$('driveAddress').value=path;warn('cloudError','')
}
function drawCloudState(){
 if(!$('cloudState')||!data?.cloud||!$('dialog').open)return;
 const s=data.cloud;
 const host=s.role==='host';
 $('cloudState').innerHTML='<div class="row"><b>'+esc(host?'Основной Mac':'Соавтор')+'</b><div class="grow"></div><span class="statusline">'+Object.keys(s.readyParts||{}).length+' / '+data.parts.length+' частей</span></div><p>'+
  esc(s.paused?'Синхронизация на паузе':s.error||s.pending||(!s.authorized?'Войди в Google для обмена':s.last?'Последняя проверка · '+timeStr(s.last):'Подключаю папку…'))+'</p>';
 $('cloudState').classList.toggle('needs',!!s.error||!s.authorized);
}
$('dialog').addEventListener('close',()=>{clearInterval(loginTimer);dialogMode=''});
function openCloud(mode){
 if(!pauseForTools())return;
 clearInterval(loginTimer);
 cloudFolder='';
 let attached=data?.cloud,settings=!!attached&&mode!=='join';
 let creating=mode==='host'&&!!data&&!attached;
 let newJoin=!settings&&!creating;
 dialogMode=settings?'settings':creating?'host':'join';
 let title=settings?'Совместная работа':creating?'Создать на Диске':'Открыть с Диска';
 const name=settings?attached.name:(localStorage.getItem('montage-author')||'');

 const existing=!!data&&!attached;
 let chooser=existing?'<div class="switch teamseg"><button id="doJoin" class="'+(newJoin?'selected':'')+'">Подключиться</button><button id="doHost" class="'+(creating?'selected':'')+'">Создать общий проект</button></div>':'';
 let address=settings?
  '<div id="cloudState" class="statusBox"></div>'+(attached.link?'<div class="row linkBox"><input id="cloudUrl" readonly aria-label="Ссылка на проект" value="'+esc(attached.link)+'"><button class="secondary" id="copyLink">Копировать</button></div>':'<p>Папка в Finder. За передачу в облако отвечает клиент Диска.</p>'):
  '<p>'+(creating?'Выбери пустую папку. Туда попадут текущие монтажи, версии с исходниками, отправленные правки и обложки. Этот Mac будет распределять части и собирать выпуск. Каждый монтирует выбранные части у себя.':'Вставь ссылку на папку проекта с файлом «Монтажная.json». Видео загружаются по мере просмотра. Для отправки правок нужны права редактора.')+'</p>'+
  '<label>Папка проекта<input id="driveAddress" autocomplete="off" placeholder="https://drive.google.com/drive/folders/…"></label>'+
  (native?'<button id="locateDrive" class="plain">'+icon('folder')+' Выбрать папку Диска в Finder</button>':'');
 panel(title,'<div class="teamform" id="cloudDialog">'+chooser+address+
  '<label>Имя рядом с правками<input spellcheck="false" id="myName" maxlength="48" placeholder="Например, Рома" value="'+esc(name)+'"></label>'+
  '<div id="authBox" '+(settings&&!attached.link?'hidden':'')+'><div class="row"><span id="authHint">Проверяю Google…</span><div class="grow"></div><button id="loginDrive" class="secondary" hidden>Войти в Google</button></div><p id="authHelp" class="hint" hidden></p></div>'+
  (settings?'<p class="hint">В «Моих частях» можно взять и освободить фрагменты. Монтаж выполняет только Mac, за которым закреплена часть. Для нового выбора нужен основной Mac в сети.</p>':'')+
  '<p id="cloudError" class="warn" role="status" hidden></p><div class="row cloudActions">'+(settings?'<button id="pauseCloud" class="plain">'+(attached.paused?'Продолжить':'Пауза')+'</button><button id="anotherCloud" class="plain">Другой проект</button>':'')+
  '<div class="grow"></div><button class="primary" id="connectDrive">'+(settings?'Синхронизировать':creating?'Создать на Диске':'Открыть проект')+'</button></div></div>');
 const box=$('cloudDialog'),current=()=>$('dialog').open&&$('cloudDialog')===box;
 if($('driveAddress'))$('driveAddress').oninput=()=>cloudFolder='';
 if($('locateDrive'))$('locateDrive').onclick=()=>native.postMessage({action:'syncFolder'});
 if($('doJoin'))$('doJoin').onclick=()=>openCloud('join');
 if($('doHost'))$('doHost').onclick=()=>openCloud('host');
 if($('anotherCloud'))$('anotherCloud').onclick=()=>openCloud('join');
 if($('copyLink'))$('copyLink').onclick=async()=>{
  if(native)native.postMessage({action:'copyCloud',url:attached.link});
  else {try{await navigator.clipboard.writeText(attached.link)}catch{$('cloudUrl').select();return}}
  toast('Ссылка скопирована');$('copyLink').textContent='Готово'
 };
 if($('pauseCloud'))$('pauseCloud').onclick=async()=>{
  try{await cloudCall('cloudSync',{pause:!attached.paused});await refresh(true);if(current())openCloud()}
  catch(e){warn('cloudError',e.message)}
 };
 drawCloudState();
 let busy=false;
 async function checkLogin(start=false,force=false){
  if(!current()||busy||$('authBox').hidden)return;
  busy=true;
  try{
   let s=await cloudCall(start?'cloudLogin':'cloudStatus',{refresh:force});
   if(!current())return;
   if(s.busy&&native){
    const c=await cloudCall('cloudChallenge');
    if(c.challenge&&current())native.postMessage({action:'googleLogin',url:c.challenge})
   }
   if(!current())return;
   $('loginDrive').hidden=s.busy||s.authorized;
   $('authHint').textContent=s.busy?'Заверши вход в браузере…':s.authorized?'Google Диск подключён':'Нужен вход в Google';
   $('authHelp').hidden=s.authorized;
   $('authHelp').textContent=(s.installed?'':'Загрузится клиент Google с проверкой подписи. ')+'Google запросит доступ ко всему Диску. Монтажная использует выбранную папку. Для папки в Finder отдельный вход не нужен.';
   if(s.error)warn('cloudError',s.error);
   clearInterval(loginTimer);
   if(s.busy)loginTimer=setInterval(()=>checkLogin(),1200);
   else if(s.authorized&&settings&&!attached.authorized){await cloudCall('cloudSync');await refresh(true)}
  }catch(e){if(current())warn('cloudError',e.message)}
  finally{busy=false}
 }
 $('loginDrive').onclick=()=>{warn('cloudError','');checkLogin(true)};
 $('connectDrive').onclick=async()=>{
  const b=$('connectDrive'),label=b.textContent;
  let who=$('myName').value.trim(),url=$('driveAddress')?.value.trim();
  if(!who){$('myName').focus();warn('cloudError','Укажи своё имя для правок.');return}
  if(!settings&&!url){$('driveAddress').focus();warn('cloudError','Вставь ссылку на общую папку.');return}
  b.disabled=true;b.textContent=settings?'Сохраняю…':'Подключаю…';warn('cloudError','');
  try{
   let body={name:who,...(cloudFolder?{mirror:cloudFolder}:{url})};

   if(settings)body.pause=false;
   const result=await cloudCall(settings?'cloudSync':creating?'cloudHost':'cloudJoin',body);
   localStorage.setItem('montage-author',who);
   if(newJoin){if(current())switchProject(result.id);return}
   await refresh(true);
   if(current()){closeModal();toast('Синхронизация запущена')}
  }catch(e){if(current())warn('cloudError',e.message)}
  finally{b.disabled=false;b.textContent=label}
 };
 checkLogin(false,true)
}
$('cloud').onclick=()=>openCloud(data&&!data.cloud?'host':'settings');
$('joinQuick').onclick=()=>openCloud('join');
$('screenmsg').onclick=e=>{if(isPeer()){e.stopPropagation();showVideo(target)}};
setInterval(()=>{if($('dialog').open&&$('cloudDialog'))drawCloudState()},2000);

let editDraft=null;
function imagePreview(source){
 let w=source.videoWidth||source.naturalWidth,h=source.videoHeight||source.naturalHeight;
 if(!w||!h)throw Error('Не удалось прочитать кадр.');
 let c=document.createElement('canvas'),s=Math.max(640/w,360/h);
 c.width=640;c.height=360;
 const paint=c.getContext('2d',{alpha:false});
 paint.drawImage(source,(640-w*s)/2,(360-h*s)/2,w*s,h*s);
 return c.toDataURL('image/jpeg',.84)
}
window.massEdit=()=>{
 if(!data||!version||!pauseForTools())return;
 const initial=ordered().map(p=>({n:p.n,version:p.latest,approved:p.approved,ready:!!lastV(p)?.v,title:p.title,mine:mine(p),who:who(p)}));
 const selected=new Set([n]);
 let kind='instruction',jpeg='',busy=false;
 const canManage=true;
 panel('Массовые правки','<div class="bulkEditor teamform"><div class="batchControls"><b>Что изменить</b>'+
  '<div class="switch teamseg" id="batchTypes"><button class="selected" data-kind="instruction">Задание</button><button data-kind="caption">Надпись</button>'+
  (canManage?'<button data-kind="cover">Обложка</button>':'')+'</div>'+
  '<div id="taskBody"><textarea id="batchText" rows="4" maxlength="6000" placeholder="Например, оставь на экране рассказчика и реакцию зрителя"></textarea>'+
  '<div id="captionLayout" hidden><label>Позиция<select id="placement"><option value="top">Сверху</option><option value="bottom">Снизу</option><option value="corner">Справа сверху</option></select></label>'+
  '<label>Время<select id="span"><option value="first">Первые 3 секунды</option><option value="whole">Весь фрагмент</option><option value="last">Последние 3 секунды</option></select></label></div>'+
  '<p class="hint" id="batchHint"></p></div>'+
  '<div hidden id="artBody"><div class="batchPicture" id="coverPreview"><span>16 : 9</span></div>'+
  '<input type="file" accept="image/jpeg,image/png,image/webp,image/heic" hidden id="coverInput"><div class="row"><button id="pickCover" class="secondary">Из файла</button><button id="frameCover" class="secondary">Текущий кадр</button></div>'+
  '<button class="plain" id="resetCover">Вернуть исходные обложки</button><p class="hint">Обложка появится на карточках у всей команды. Кадры в самом видео сохранятся.</p></div></div>'+
  '<div class="batchTargets"><div class="row"><b id="batchCount"></b><div class="grow"></div><button id="onePart" class="plain">Текущая</button><button id="allParts" class="plain">Все</button></div>'+
  '<div id="checklist"></div></div></div><div class="batchFoot"><p class="warn" role="status" id="batchError" hidden></p>'+
  '<div class="row"><span id="batchSummary"></span><div class="grow"></div><button class="secondary" id="batchSave">В черновики</button><button class="primary" id="batchSend"></button></div></div>','wide');
 const edit=$('batchText');
 const cover=()=>kind==='cover'||kind==='resetCover';
 const can=p=>p.ready&&(p.mine&&!p.approved||cover()&&p.approved&&!isPeer());
 function render(){
  const targets=initial.filter(can);
  let count=targets.filter(x=>selected.has(x.n)).length;
  $('batchCount').textContent='Выбрано '+count+' из '+targets.length;
  $('batchSummary').textContent=cover()?'Только карточки':data.cloud?'Можно менять свои части':'Утверждённые части защищены';
  $('batchSave').hidden=cover();
  $('batchSave').disabled=$('batchSend').disabled=busy||!count||(!cover()&&!edit.value.trim())||(kind==='cover'&&!jpeg);
  $('batchSend').textContent=busy?'Сохраняю…':(kind==='resetCover'?'Вернуть':cover()?'Применить':'Отправить')+(count?' · '+count:'');
  $('onePart').disabled=!initial.some(p=>p.n===n&&can(p));
  $('allParts').textContent=count===targets.length?'Снять все':'Все';
  $('batchHint').textContent=(kind==='caption'?'Текст уйдёт монтажёру вместе с позицией и временем. ':'Задание относится ко всему фрагменту. ')+'Каждая часть получит отдельное задание на этом Mac. Остальные черновики останутся на месте.';
  $('artBody').hidden=!cover();$('taskBody').hidden=cover();$('captionLayout').hidden=kind!=='caption';
  $('coverPreview').innerHTML=kind==='resetCover'?'<span>Как в монтаже</span>':jpeg?'<img alt="Новая обложка" src="'+esc(jpeg)+'">':'<span>Выбери обложку</span>'
 }
 function list(){
  $('checklist').innerHTML=initial.map(p=>'<label class="batchPick" title="'+esc(data.cloud?p.who:p.title)+'"><input type="checkbox" data-id="'+p.n+'" '+(can(p)&&selected.has(p.n)?'checked':'')+' '+(can(p)?'':'disabled')+'><span>'+number(p.n)+'</span><strong>'+esc(p.title)+'</strong>'+(p.approved?icon('ok'):'')+'</label>').join('');
  render()
 }
 $('checklist').onchange=e=>{let i=+e.target.dataset.id;if(e.target.checked)selected.add(i);else selected.delete(i);render()};
 $('onePart').onclick=()=>{selected.clear();selected.add(n);list()};
 $('allParts').onclick=()=>{let any=initial.some(p=>can(p)&&!selected.has(p.n));selected.clear();if(any)initial.filter(can).forEach(p=>selected.add(p.n));list()};
 $('batchTypes').onclick=e=>{
  let b=e.target.closest('button');if(!b)return;
  kind=b.dataset.kind;for(const x of $('batchTypes').children)x.classList.toggle('selected',x===b);
  edit.placeholder=kind==='caption'?'Точный текст надписи':'Опиши правку для выбранных частей';
  edit.maxLength=kind==='caption'?180:6000;
  if(!initial.some(p=>can(p)&&selected.has(p.n))&&initial.some(p=>p.n===n&&can(p)))selected.add(n);
  list()
 };
 edit.oninput=render;
 $('pickCover').onclick=()=>$('coverInput').click();
 $('frameCover').onclick=()=>{try{jpeg=imagePreview(v);kind='cover';render()}catch(e){warn('batchError',e.message)}};
 $('resetCover').onclick=()=>{kind='resetCover';render()};
 $('coverInput').onchange=async e=>{
  let f=e.target.files?.[0];if(!f)return;
  let pic=new Image(),url=URL.createObjectURL(f);
  try{pic.src=url;await pic.decode();jpeg=imagePreview(pic);kind='cover';render()}
  catch{warn('batchError','Не удалось прочитать картинку. Выбери JPEG или PNG.')}
  finally{URL.revokeObjectURL(url)}
 };
 async function go(send){
  if(busy)return;
  let targets=initial.filter(x=>selected.has(x.n)&&can(x)).map(({n,version})=>({n,version}));
  if(!targets.length)return;
  busy=true;render();warn('batchError','');
  let done=await post('batch',{targets,kind,send,batch:crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2),text:edit.value.trim(),
    span:$('span').value,placement:$('placement').value,jpeg:kind==='cover'?jpeg.split(',')[1]:null},(cover()?'Обложки обновлены':send?'Отправлено на правку':'Сохранено в черновики')+' · '+targets.length);
  busy=false;
  if(done){closeModal();setTab(false)}
  else{warn('batchError',$('toast').textContent);render()}
 }
 $('batchSave').onclick=()=>go(false);$('batchSend').onclick=()=>go(true);
 list();edit.focus()
};
$('bulk').onclick=massEdit;
