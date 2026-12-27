"use strict";
const engines={codex:'Codex',claude:'Claude Code',antigravity:'Antigravity',local:'На Mac'};
const personalCount=p=>p.notes.filter(z=>z.state==='draft'&&!z.author).length;
const isPeer=()=>data?.cloud?.role==='peer';
const engineKey=p=>p?.provider||data?.provider||'codex';
const engineName=(p,current=false)=>engines[current?(p?.jobs.find(j=>['edit','resolve','restore'].includes(j.kind))?.provider||engineKey(p)):engineKey(p)]||'Сессия';
const noteLabel=(z,done)=>({draft:z.author?'От соавтора':'Черновик',sending:'На этом Mac',delivered:'Ждёт запуска',received:'Ждёт запуска',
 sent:part.jobs.some(j=>j.id===z.job&&j.state==='queued')?'В очереди':'В работе',done:done?'Учтено · '+esc(done):'Учтено'})[z.state]||'';
const mine=p=>!data?.cloud||!!p?.owner?.mine&&!p.owner.pending;
const who=p=>p?.owner?.people?.length>1?p.owner.name:p?.owner?.mine?'Моя часть':p?.owner?.name||'Свободно';
const blockedForReview=p=>!!p?.owner&&!!(p.fork||p.owner.pending||p.owner.taking||p.owner.waiting||p.owner.loading||p.owner.people?.length>1||p.owner.held&&!p.owner.mine);
function transferStatus(p,d=data?.cloud){
 if(!d||p?.latest==null)return null;
 const v=lastV(p),t=d.transfer?.n===p.n&&d.transfer.v===v?.v?d.transfer:null;
 if(!v)return null;
 const number=d.readyParts?.[p.n],was=Number.isInteger(number)&&number!==v.v?' Раньше на Диске — v'+num(number)+'.':'';
 const mirror=d.target==='folder';
 // Old servers do not know a digest per tip. A version number by itself
 // cannot prove delivery when two people have made different v02 cuts.
 const known=d.matched?.[p.n]===v.v&&!p.owner?.waiting;
 const missing=!!p.owner?.waiting||!!t||(!known&&!p.owner?.loading&&p.owner?.mine&&!!v.localEdit);
 const at=d.last?' Последняя сверка — '+timeStr(d.last)+'.':'';
 const state=(kind,text,title)=>({kind,text,title:v.label+' · '+title});
 if(d.paused&&missing)return state('paused','На паузе','Передача остановлена. Продолжи её в настройках Диска.'+was);
 if((d.error||!d.authorized)&&missing)return state('warn','Ждёт отправки',(d.error||'Войди в Google для передачи.')+was);
 if(t){
  if(t.step==='publish')return state('sync','Публикую '+v.label,'Файлы сверены. Передаю команде новую версию.'+was);
  const step=t.step==='verify'?'Сверяю':'Загружаю',file=t.lane==='film'?'монтаж':'запись с исходником';
  return state('sync',step+' '+t.index+'/'+t.total,step+' '+file+' · '+t.index+' из '+t.total+'.'+was);
 }
 if(missing)return state('sync','В очереди',v.label+' сохранена. Передача начнётся автоматически.'+was);
 if(known&&d.last&&!d.error&&!d.paused&&d.authorized&&d.fresh!==false){
  return state('ok',(mirror?'В папке':'На Диске')+' · '+v.label,
   (mirror?'Копия в папке Finder. Облачную передачу выполняет Google Диск.':'Файлы и запись этой версии доступны команде на Диске.')+at);
 }
 if(known)return state('paused','Сверка ожидается',d.error||'Проверю доступность после подключения.'+at);
 return null
}
function labelOwner(p){
 if(!p?.owner)return '';
 const o=p.owner,delivery=transferStatus(p);
 const live=o.activity?.length?'В работе · '+o.activity.map(a=>a.name).join(', '):'';
 const show=delivery&&(delivery.kind!=='ok'||o.mine)&&!p.fork&&!o.pending&&!o.loading&&(!live||delivery.kind!=='ok');
 const msg=p.fork?'Конфликт · '+p.fork.heads.length+' '+(p.fork.heads.length<5?'версии':'версий'):o.pending?'Сверяю с Диском…':o.loading?'Получаю ветку…':show?delivery.text:p.approved?'':live||(o.people?.length>1?o.name:o.mine?'У меня':o.held?o.name:'');
 if(!msg)return '';
 const kind=p.fork?'conflict':show?'delivery '+delivery.kind:o.mine?'mine':'';
 const tip=show?delivery.title+(o.name?' Монтаж · '+o.name:''):msg;
 return '<span class="byline '+kind+'" title="'+esc(tip)+'">'+esc(msg)+'</span>'
}
const actions={
 claim:['Взять в работу','Начинай сразу на этом Mac. Если часть уже монтируют, выбери «Вместе».','Все свободные','Взять в работу'],
 join:['Работать вместе','Подключись к занятой части. Каждый монтирует у себя. Если версии разойдутся, их можно будет сравнить и объединить.','Все доступные','Подключиться'],
 takeover:['Перехватить','Ты продолжишь монтаж один. У прежних участников сохранятся черновики. Если монтаж уже идёт, его результат появится отдельной версией.','','Перехватить'],
 release:['Освободить','Ты выйдешь из работы над выбранными частями. Остальные участники смогут продолжить монтаж. Версии останутся в истории.','Все мои','Освободить']
};
const availableFor=(p,mode)=>{
 const o=p?.owner;
 if(!o||!p.latest||o.pending||o.taking||p.busy||p.approved)return false;
 if(mode==='release')return o.mine&&!o.waiting&&!p.jobs.some(j=>j.id);
 if(mode==='join')return o.held&&!o.mine;
 if(mode==='takeover')return o.held&&(!o.mine||o.people?.length>1);
 return !o.held
};
const assignmentTarget=p=>({n:p.n,version:p.latest,epoch:p.owner.epoch,root:p.owner.root,head:p.owner.head,roster:p.owner.roster});
const initializing=()=>isPeer()&&!data.cloud.last;
async function startHere(p){
 if(pending||initializing()||p.n!==n||!pauseForTools())return false;
 const mode=p.owner.held?'join':'claim';
 if(!availableFor(p,mode))return false;
 return post('assignment',{mode,targets:[assignmentTarget(p)]},mode==='join'?'Работаем вместе · '+number(p.n):'В работе на этом Mac · '+number(p.n))
}
function ownerTools(){
 const a=$('chooseParts'),b=$('partOwner'),d=data?.cloud;
 a.hidden=b.hidden=!d||!part;
 if(!d||!part)return;
 const count=data.parts.filter(p=>p.owner?.mine).length;
 a.querySelector('span').textContent=count?'Мои части · '+count:'Распределение частей';
 const o=part.owner;
 b.hidden=!!part.approved||!o;
 if(b.hidden)return;
 b.classList.toggle('mine',o.mine);
 b.classList.toggle('locked',o.held&&!o.mine);
 const p=part;
 b.textContent=o.pending?'Освобождаю…':o.taking?'Моя часть':o.mine?(o.waiting?(transferStatus(p)?.text||'В очереди'):o.people?.length>1?'Вместе · '+o.people.length:'Моя часть'):o.held?'Работать вместе':'Взять в работу';
 b.disabled=o.pending||initializing()||(!o.mine&&!availableFor(part,o.held?'join':'claim'));
 b.title=o.info||(initializing()?'Загружаю проект с Диска':o.pending?'Сверяю выбор с Диском':o.mine?'Участники и передача части':o.held?'Подключиться к монтажу · '+o.name:'Сразу начать монтаж на этом Mac');
 b.onclick=()=>o.mine?ownershipPanel('release',true):startHere(p);
}
let updateAssignments=null,updateBatch=null;
$('dialog').addEventListener('close',()=>{updateAssignments=null;updateBatch=null});
function ownershipPanel(mode='claim',single=false){
 if(!part||!data?.cloud||!pauseForTools())return;
 let initial=ordered(),notice='';
 const chosen=new Set();
 const identity=p=>JSON.stringify([p.latest,p.owner?.epoch,p.owner?.root,p.owner?.head,p.owner?.roster,p.owner?.legacy]);
 const signature=()=>JSON.stringify([!!data.cloud.last,data.cloud.paused,data.cloud.error,ordered().map(p=>[p.n,p.title,p.latest,p.owner,p.approved,p.busy,p.jobs.some(j=>j.id)])]);
 let previous=signature();
 let identities=new Map(initial.map(p=>[p.n,identity(p)]));
 const read=t=>initial.find(p=>p.n===t);
 function reset(){
  chosen.clear();notice='';
  if(visible().some(p=>p.n===n)&&availableFor(read(n),mode)&&mode!=='takeover')chosen.add(n)
 }
 panel('Распределение частей','<div class="teamform assignPanel"><div class="switch teamseg" id="assignModes">'+
 Object.entries(actions).map(([m,t])=>'<button data-mode="'+m+'">'+t[0]+'</button>').join('')+'</div>'+
 '<p id="assignHint"></p><input type="search" id="assignSearch" aria-label="Поиск по номеру, названию или участнику" placeholder="Номер, название или участник" autocomplete="off"><div class="row"><b id="assignCount"></b><div class="grow"></div><button id="assignOne" class="plain">Текущая</button><button id="assignAll" class="plain">Все свободные</button></div>'+
 '<div id="assignList"></div><p id="assignError" class="warn" hidden></p>'+
 '<div class="row"><span class="hint" id="coord" aria-live="polite"></span><div class="grow"></div><button class="primary" id="takeParts"></button></div></div>','wide');
 const confirm=$('takeParts'),list=$('assignList');
 const search=$('assignSearch');
 function visible(){
  const q=search.value.trim().toLowerCase();
  return initial.filter(p=>[number(p.n),p.title,p.owner?.name].join(' ').toLowerCase().includes(q))
 }
 function render(){
  const legacy=initial.every(p=>p.owner?.legacy);
  const item=actions[mode];
  const shown=visible();
  const can=shown.filter(p=>availableFor(p,mode));
  for(const b of $('assignModes').children){
   const key=b.dataset.mode;
   const total=shown.filter(p=>availableFor(p,key)).length;
   b.textContent=actions[key][0]+' · '+total;
   b.classList.toggle('selected',b.dataset.mode===mode);
   b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
  }
  $('assignHint').textContent=item[1];
  const offline=data.cloud.paused||data.cloud.error||!data.cloud.authorized;
  const entering=mode!=='release';
  const warning=initializing()?'Загружаю проект с Диска…':!entering&&offline?'Для передачи части подключи Диск.':'';
  const names=[...new Set(initial.filter(p=>chosen.has(p.n)).map(p=>p.owner.name))].join(', ');
  $('coord').textContent=warning||notice||(offline?'Работай с загруженными файлами. Изменения уйдут после подключения.':mode==='takeover'?(names?'Монтаж · '+names:'Отметь части, которые хочешь забрать.'):legacy?'Новые версии видны участникам с обновлённым приложением.':'Диск синхронизирует изменения в фоне.');
  $('assignCount').textContent='Выбрано '+chosen.size+' из '+can.length;
  $('assignOne').hidden=!!search.value.trim();
  $('assignOne').disabled=!availableFor(read(n),mode);
  $('assignAll').hidden=!item[2];
  $('assignAll').disabled=!can.length;
  $('assignAll').textContent=chosen.size&&chosen.size===can.length?'Снять выбор':search.value.trim()?'Все найденные':item[2];
  confirm.textContent=item[3]+(chosen.size?' · '+chosen.size:'');
  confirm.disabled=!chosen.size||pending||!!warning;
  const scroll=list.scrollTop;
  list.innerHTML=shown.map(p=>{
    const o=p.owner||{};
    const state=o.pending?'Синхронизация…':p.approved?'Утверждено':o.waiting?(transferStatus(p)?.text||'В очереди'):p.fork?'Конфликт · '+who(p):o.activity?.length?'В работе · '+who(p):who(p);
    const enabled=availableFor(p,mode);
    const options=mode==='claim'&&availableFor(p,'join')?'<button class="joinHere" data-join="'+p.n+'">Вместе</button>':'';
    return '<div class="assignRow"><label class="batchPick"><input type="checkbox" data-number="'+p.n+'" '+(chosen.has(p.n)?'checked':'')+' '+(enabled?'':'disabled')+'><span>'+number(p.n)+'</span><strong>'+esc(p.title)+'</strong><em class="'+(o.mine?'mine':'')+'">'+esc(state)+'</em></label>'+options+'</div>'
  }).join('')||'<p class="hint">Нет совпадений</p>';
  list.scrollTop=scroll
 }
 updateAssignments=()=>{
  if($('assignList')!==list||!$('dialog').open)return;
  const next=signature();
  if(next===previous)return;
  previous=next;
  const latest=ordered();
  const before=chosen.size;
  for(const id of chosen){
   const item=latest.find(p=>p.n===id);
   if(!item||!availableFor(item,mode)||identity(item)!==identities.get(id))chosen.delete(id)
  }
  initial=latest;
  const shown=new Set(visible().map(p=>p.n));
  for(const id of chosen)if(!shown.has(id))chosen.delete(id);
  identities=new Map(initial.map(p=>[p.n,identity(p)]));
  if(chosen.size<before)notice='Состав или версия изменились. Проверь выбор.';
  render()
 };
 search.oninput=()=>{
  const ids=new Set(visible().map(p=>p.n));
  for(const id of chosen)if(!ids.has(id))chosen.delete(id);
  notice='';render()
 };
 list.onclick=e=>{
  const b=e.target.closest('[data-join]');
  if(!b)return;
  mode='join';notice='';chosen.clear();chosen.add(+b.dataset.join);render()
 };
 list.onchange=e=>{notice='';const i=+e.target.dataset.number;e.target.checked?chosen.add(i):chosen.delete(i);render()};
 $('assignOne').onclick=()=>{chosen.clear();if(availableFor(read(n),mode))chosen.add(n);render()};
 $('assignAll').onclick=()=>{
  notice='';const can=visible().filter(p=>availableFor(p,mode));const fill=chosen.size<can.length;
  chosen.clear();if(fill)for(const p of can)chosen.add(p.n);render()
 };
 $('assignModes').onclick=e=>{let b=e.target.closest('button');if(!b)return;mode=b.dataset.mode;reset();render()};
 confirm.onclick=async()=>{
  if(pending||!chosen.size)return;
  const targets=initial.filter(p=>chosen.has(p.n)).map(assignmentTarget);
  confirm.disabled=true;
  const ok=await post('assignment',{mode,targets},(mode!=='release'?'Можно монтировать · ':'Освобождаю части · ')+targets.length);
  if($('takeParts')!==confirm)return;
  if(ok){closeModal();filter='all';showLists()}
  else{warn('assignError',$('toast').textContent);render()}
 };
 reset();render();
 if(single)list.querySelector('[data-number="'+n+'"]')?.scrollIntoView({block:'center'})
}
$('chooseParts').onclick=()=>ownershipPanel();
function takeoverRow(p){
 const o=p.owner;
 const older=o?.mine&&o.activity?.filter(x=>x.previousGuide).map(x=>x.name);
 const warning=older?.length?'<p class="handoffHint">Другой стиль в работе · '+esc(older.join(', '))+'</p>':'';
 if(o?.taking)return '<p class="handoffHint">Часть у тебя. '+(data.cloud.paused||data.cloud.error||!data.cloud.authorized?'Состав обновится после подключения.':'Обновляю состав на Диске.')+'</p>'+warning;
 if(!o?.held||p.approved||(o.mine&&!(o.people?.length>1)))return '';
 const label=o.people?.length>1?o.people.join(', '):'Монтирует '+o.name;
 const enabled=!initializing()&&availableFor(p,'takeover');
 const hint=o.pending?'Сверяю состав с Диском.':data.cloud.paused||data.cloud.error||!data.cloud.authorized?'Можно начать сразу. Состав обновится после подключения.':
  o.legacy?'Соавтор со старой версией сможет продолжить свой монтаж.':
  'У соавторов сохранятся черновики и начатые версии.';
 return '<div class="handoff"><div class="handoffRow"><span title="'+esc(o.name)+'">'+esc(label)+'</span>'+
  '<button class="secondary" id="takeoverHere" '+(enabled?'':'disabled')+' aria-describedby="takeoverHint">'+
  (o.pending?'Сверяю…':'Перехватить')+'</button></div><p id="takeoverHint">'+esc(hint)+'</p>'+
  (o.mine&&o.info?'<p role="status" class="warn">'+esc(o.info)+'</p>':'')+warning+'</div>'
}
function bindTakeover(p){
 const button=$('takeoverHere');
 if(!button)return;
 const target=assignmentTarget(p);
 button.onclick=async()=>{
  if(pending||button.disabled||n!==target.n||initializing()||!availableFor(part,'takeover'))return;
  if(JSON.stringify(target)!==JSON.stringify(assignmentTarget(part)))return;
  if(!pauseForTools())return;
  button.disabled=true;button.textContent='Перехватываю…';
  const ok=await post('assignment',{mode:'takeover',targets:[target]},'Часть у тебя. Можно монтировать.');
  if(!ok&&button===$('takeoverHere')){button.textContent='Перехватить';button.disabled=false}
 }
}
function progressCard(p){
 if(p.approved)return '';
 const tasks=p.jobs.filter(j=>['edit','resolve'].includes(j.kind));
 const active=tasks.find(j=>j.state==='running'),job=active||tasks.find(j=>j.state==='queued');
 const waiting=teamNotes(p).length;
 const drafts=personalCount(p);
 const sent=p.notes.filter(z=>z.state==='sent');
 const status=(style,text)=>'<div role="status" class="editState '+style+'"><i aria-hidden="true"></i>'+esc(text)+'</div>';
 if(job){
  const label=active?'В работе':'В очереди';
  const engine=job.id===0?'У соавтора':engines[job.provider]||engineName(p);
  const count=sent.filter(z=>z.job===job.id).length;
  const queued=active?tasks.filter(j=>j.state==='queued').length:0;
  return status(active?'editing':'queued',[label,engine,count||null].filter(Boolean).join(' · '))+
   (queued?'<p>Ещё в очереди · '+queued+'</p>':'')+
   (job.previousGuide?(job.id===0?'<p>У соавтора в работе другая версия стиля выпуска.</p>':
     '<p>Стиль изменился после запуска. Новые правила получит следующая сессия.</p>'):'')
 }
 if(p.error)return status('failed','Монтаж остановлен');
 if(sent.length)return status('editing','В работе у команды · '+sent.length);
 const ready=p.versions?.find(v=>v.id===p.latest);
 if(ready?.revisionJob||ready?.merged)return status('finished','Готово к просмотру · '+ready.label)+
  (waiting||drafts?'<p>Отдельные правки ждут запуска · '+(waiting+drafts)+'</p>':'');
 if(waiting||drafts)return status('waiting','Монтаж не запущен');
 if(p.latest&&p.notes.some(z=>z.state==='done'&&z.resolved===p.latest)){
  const label=p.versions.find(v=>v.id===p.latest)?.label;
  return status('finished','Готово к просмотру'+(label?' · '+label:''))
 }
 return ''
}
function ownSelection(p){
 const notes=teamNotes(p);
 if(!latest()||p.approved||p.busy||p.error||p.fork||p.jobs.length||personalCount(p)||!notes.length||notes.length>500||
    notes.some(z=>!z.ownDelivery||z.version!==p.latest))return null;
 const rows=notes.map(z=>({id:z.id,latest:p.latest,version:z.version,nonce:z.nonce,text:z.text,refs:z.refs}));
 return new Blob([JSON.stringify(rows)]).size<510000?rows:null
}
async function dispatchHere(target,selection){
 if(pending||!selection||n!==target.n||!mine(part)||part.latest!==target.latest||!latest())return;
 if($('note').value.trim()){toast('Сохрани набранный комментарий');return}
 if(!pauseForTools())return;
 if(await post('dispatch',{selection},'Отправлено в монтаж · '+selection.length)&&n===target.n)setTab(true)
}
function observerActions(p){
 const o=p.owner;
 const count=personalCount(p);
 const team=teamNotes(p).length;
 const sending=p.notes.some(x=>x.state==='sending'),sent=p.notes.some(x=>x.state==='delivered');
 const enter=o?.held?'Работать вместе':'Взять в работу';
 const own=!o?.held&&ownSelection(p);
 const title=o?.held?enter:count?'Начать монтаж · '+count:own?'Взять и запустить · '+own.length:enter;
 let status=count?(o?.held?'Личные правки · '+count:'Проверь комментарии перед отправкой.'):
  sending?'Замечания сохранены на Mac.':own?'Твои правки на Диске · '+own.length:sent?'Замечания на Диске · '+team:
  team?'Замечания · '+team:o?.held?'':'Начинай сразу на этом Mac.';
 if(count&&!latest())status='Для отправки открой текущую версию. Таймкоды сохранятся.';
 if(o?.pending)status='Сверяю состав с Диском.';
 if(o?.info&&!o.mine)status=o.info;
 const can=availableFor(p,o?.held?'join':'claim')&&!initializing()&&(o?.held||!count||latest());
 return takeoverRow(p)+progressCard(p)+(status?'<p>'+esc(status)+'</p>':'')+'<button class="send" id="startHere" '+(can?'':'disabled')+'>'+title+'</button>'+
   (count?'<button class="linkbtn" id="suggest" '+(latest()?'':'disabled')+'>Только передать команде · '+count+'</button>':'')
}
async function enterEditor(){
 const target=part,vid=version.id;
 if(target.owner.held)return startHere(target);
 if($('note').value.trim()){toast('Сохрани набранный комментарий');return}
 const selection=ownSelection(target);
 if(!await startHere(target)||part.n!==target.n||version.id!==vid||!mine(part))return;
 if(selection)return dispatchHere(target,selection);
 if(personalCount(part)&&latest())send(false);
}

function sessionProvider(p,job){
 if(job?.revision)return '<div class="sessionEngine"><span>'+(job.revision==='animate'?'Вставка анимации':'Восстановление версии')+' · На Mac</span></div>';
 const delivery=transferStatus(p);
 const label=mine(p)&&engineName(p,true)==='Codex'&&data.editorProfile?.model==='gpt-6.3-astra'?
  'Astra 6.3 · High'+(data.localHumor?' + Opus 5.6':''):engineName(p,true);
 return '<div class="sessionEngine"><span>'+esc(label)+(data.cloud?' · '+esc(delivery?.text||'Сверяю версию'):' · На Mac')+'</span>'+
 (mine(p)?'<button class="plain" id="changeEngine">Сменить</button>':'')+'</div>'
}
const teamNotes=p=>p.notes.filter(z=>['draft','received','delivered','sending'].includes(z.state)&&z.author&&!z.job);
function noteDispatch(p,z){
 if(!data.cloud||!mine(p)||!latest()||p.approved||p.busy||p.error||p.fork||p.jobs.length||
    !z.author||z.job||!['draft','received','delivered'].includes(z.state))return '';
 const v=p.versions.find(x=>x.id===p.latest);
 if(!v)return '';
 const title=z.version===p.latest?'В монтаж':'Применить к '+v.label;
 return '<button class="plain" data-action="dispatch" title="Отправить только это замечание в монтаж">'+esc(title)+'</button>'
}
function dispatchNote(p,z){
 if(p!==part||!p.notes.includes(z)||!noteDispatch(p,z))return;
 return dispatchHere(p,[{id:z.id,latest:p.latest,version:z.version,nonce:z.nonce,text:z.text,refs:z.refs}])
}

function cloudIndicator(d){
 if(!d)return {kind:'off',label:'Диск',tip:'Совместная работа · ⌘G'};
 const folder=d.target==='folder';
 const backlog=d.queued?' В очереди — '+d.queued+'.':'';
 const last=d.last?' Последняя сверка — '+timeStr(d.last)+'.':'';
 if(d.paused)return {kind:'paused',label:'Пауза',tip:'Передача на паузе.'+backlog+last};
 if(d.error||!d.authorized)return {kind:'warn',label:'Нет связи',tip:(d.error||'Войди в Google для обмена.')+backlog+last};
 if(d.pending)return {kind:'sync',label:d.transfer?'Передача':'Сверка',tip:d.pending+backlog};
 if(d.queued)return {kind:'sync',label:'В очереди',tip:'Ждут передачи · '+d.queued+last};
 if(d.verified)return {kind:'ok',label:folder?'В папке':'На Диске',tip:(folder?'Проверена папка Finder. Загрузку в облако выполняет Диск.':'Общие изменения сверены с Google Диском.')+last};
 return {kind:'sync',label:'Сверка',tip:'Ожидаю подтверждения.'+last}
}
function teamHeader(){
 const el=$('cloud'),d=data?.cloud,status=cloudIndicator(d);
 el.dataset.status=status.kind;
 el.querySelector('span').textContent=status.label;
 el.title=status.tip;
 el.setAttribute('aria-label','Совместная работа · '+status.tip);
 ownerTools();
 updateAssignments?.();
 updateBatch?.();
 $('provider').hidden=!part;
 $('provider').querySelector('span').textContent=engineName(mine(part)?part:null);
 $('provider').title='На этом Mac · '+engineName(mine(part)?part:null);
 $('bulk').disabled=!data?.parts?.length;
 guideHeader();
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
 (typeof data.localHumor==='boolean'?'<section class="adviser"><div><strong>Разбор правок с Opus</strong><small>Claude Code · Opus 5.6</small></div><button id="advisorSwitch" class="plain" role="switch" aria-label="Разбор правок с Opus на этом Mac" aria-checked="'+data.localHumor+'">'+(data.localHumor?'Включено':'Выключено')+'</button><p class="hint">При выборе Codex сверяем реплику и контекст каждой отправленной правки. Opus получает обезличенное описание сцены и типы правок без видео, имён и текста комментариев. Ход работы смотри во вкладке «Сессия». Astra сверит каждую правку после монтажа, затем сохранит версию. На это нужны дополнительные запросы к обоим провайдерам.</p></section>':'')+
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
   if(id==='codex'&&data.editorProfile?.model==='gpt-6.3-astra'&&data.editorProfile?.effort==='high')label='Codex · Astra 6.3 · High';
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
 const adv=$('advisorSwitch');
 if(adv)adv.onclick=async()=>{
  if(pending)return;
  const enable=adv.getAttribute('aria-checked')!=='true';
  adv.disabled=true;
  const ok=await post('humorAdvisor',{enable},enable?'Разбор правок с Opus 5.6 включён на этом Mac':'Совместный разбор с Opus отключён');
  if(ok){adv.setAttribute('aria-checked',String(enable));adv.textContent=enable?'Включено':'Выключено'}
  adv.disabled=false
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
 const status=cloudIndicator(s);
 const confirmed=Object.keys(s.matched||{}).length;
 const count=data.parts.reduce((n,p)=>n+p.notes.filter(z=>z.state==='draft'&&!z.author).length,0);
 const transfer=s.transfer&&data.parts.find(p=>p.n===s.transfer.n);
 const info=transfer&&transferStatus(transfer,s);
 const head=s.head?'Снимок '+s.head.slice(0,8):'';
 const target=s.target==='folder'?'Папка Finder':'Google Диск';
 const privateInfo=count?'Личные черновики · '+count+'. Команда увидит их после отправки.':'Личные черновики остаются на этом Mac до отправки.';
 $('cloudState').dataset.sync=status.kind;
 $('cloudState').innerHTML='<div class="row"><b>'+esc(host?'Основной Mac':'Соавтор')+'</b><div class="grow"></div><span class="statusline">'+(confirmed+' / '+data.parts.length)+' частей сверено</span></div><p role="status">'+esc(status.tip)+'</p>'+
   (info?'<p>'+esc(transfer.title+' · '+info.title)+'</p>':'')+
   '<small>'+esc([target,head].filter(Boolean).join(' · '))+'</small><small>'+esc(privateInfo)+'</small>';
 $('cloudState').classList.toggle('needs',status.kind==='warn');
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
  '<p>'+(creating?'Выбери пустую папку. Туда попадут текущие монтажи, версии с исходниками, отправленные правки и обложки. Команда берёт части самостоятельно. Каждый монтирует у себя. Ты утверждаешь версии и собираешь выпуск.':'Вставь ссылку на папку проекта с файлом «Монтажная.json». Видео загружаются по мере просмотра. Для отправки правок нужны права редактора.')+'</p>'+
  '<label>Папка проекта<input id="driveAddress" autocomplete="off" placeholder="https://drive.google.com/drive/folders/…"></label>'+
  (native?'<button id="locateDrive" class="plain">'+icon('folder')+' Выбрать папку Диска в Finder</button>':'');
 panel(title,'<div class="teamform" id="cloudDialog">'+chooser+address+
  '<label>Имя рядом с правками<input spellcheck="false" id="myName" maxlength="48" placeholder="Например, Рома" value="'+esc(name)+'"></label>'+
  '<div id="authBox" '+(settings&&!attached.link?'hidden':'')+'><div class="row"><span id="authHint">Проверяю Google…</span><div class="grow"></div><button id="loginDrive" class="secondary" hidden>Войти в Google</button></div><p id="authHelp" class="hint" hidden></p></div>'+
  (settings?'<p class="hint">Любой редактор может взять часть, подключиться к другому монтажёру или перехватить работу. Если получатся две версии, открой «Сравнить» и выбери, как их объединить.</p>':'')+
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
 const readTargets=()=>ordered().map(p=>{
  const mode=p.owner?.held?'join':'claim';
  const enter=data.cloud&&!mine(p)&&!initializing()&&availableFor(p,mode)?mode:null;
  const target=enter?{...assignmentTarget(p),enter}:{n:p.n,version:p.latest};
  return {n:p.n,target,enter,approved:p.approved,ready:!!lastV(p)?.v&&!p.busy,
          fork:!!p.fork,title:p.title,mine:mine(p),who:who(p)}
 });
 let initial=readTargets();
 const selected=new Set(initial.filter(p=>p.n===n&&p.enter!=='join').map(p=>p.n));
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
 const can=p=>p.ready&&(cover()?(p.approved?!isPeer():p.mine):!p.approved&&!p.fork&&(p.mine||p.enter));
 function render(){
  const targets=initial.filter(can);
  const chosen=targets.filter(x=>selected.has(x.n)),count=chosen.length;
  const free=chosen.filter(x=>x.enter==='claim').length,shared=chosen.filter(x=>x.enter==='join').length;
  const entry=[free?'Взять · '+free:'',shared?'Вместе · '+shared:''].filter(Boolean).join('   ');
  $('batchCount').textContent='Выбрано '+count+' из '+targets.length;
  $('batchSummary').textContent=cover()?'Только карточки':entry||'Утверждённые части защищены';
  $('batchSave').hidden=cover();
  $('batchSave').disabled=$('batchSend').disabled=busy||!count||(!cover()&&!edit.value.trim())||(kind==='cover'&&!jpeg);
  $('batchSend').textContent=busy?'Сохраняю…':(kind==='resetCover'?'Вернуть':cover()?'Применить':
    shared?'Подключиться и запустить':free?'Взять и запустить':'Запустить монтаж')+(count?' · '+count:'');
  $('onePart').disabled=!initial.some(p=>p.n===n&&can(p));
  $('allParts').disabled=!targets.length;
  $('allParts').textContent=count&&count===targets.length?'Снять все':'Все';
  $('batchHint').textContent=(kind==='caption'?'Позиция и время уйдут вместе с текстом. ':'Задание относится ко всему фрагменту. ')+
   'Для каждой части откроется своя сессия на этом Mac. '+
   (entry?'При запуске ты возьмёшь свободные части и подключишься к занятым. Черновики остаются личными.':'Остальные черновики останутся на месте.');
  $('artBody').hidden=!cover();$('taskBody').hidden=cover();$('captionLayout').hidden=kind!=='caption';
  $('coverPreview').innerHTML=kind==='resetCover'?'<span>Как в монтаже</span>':jpeg?'<img alt="Новая обложка" src="'+esc(jpeg)+'">':'<span>Выбери обложку</span>'
 }
 function list(){
  $('checklist').innerHTML=initial.map(p=>{
   const state=!data.cloud||p.approved?'':p.fork&&!cover()?'Конфликт':cover()||!p.enter?p.who:
      p.enter==='join'?'Вместе · '+p.who:'Взять';
   return '<label class="batchPick" title="'+esc(p.title+(state?' · '+state:''))+'"><input type="checkbox" data-id="'+p.n+'" '+(can(p)&&selected.has(p.n)?'checked':'')+' '+(can(p)?'':'disabled')+'><span>'+number(p.n)+'</span><strong>'+esc(p.title)+'</strong>'+(p.approved?icon('ok'):state?'<small>'+esc(state)+'</small>':'')+'</label>'
  }).join('');
  render()
 }
 updateBatch=()=>{
  if(!$('dialog').open||$('batchText')!==edit){updateBatch=null;return}
  if(busy)return;
  const next=readTargets();
  if(JSON.stringify(next)===JSON.stringify(initial))return;
  const kept=new Map(next.map(p=>[p.n,JSON.stringify(p)]));
  let removed=false;
  for(const p of initial)if(kept.get(p.n)!==JSON.stringify(p)&&selected.delete(p.n))removed=true;
  initial=next;list();
  if(removed)warn('batchError','Версия или состав изменились. Проверь снятые отметки перед запуском.')
 };
 $('checklist').onchange=e=>{let i=+e.target.dataset.id;if(e.target.checked)selected.add(i);else selected.delete(i);render()};
 $('onePart').onclick=()=>{selected.clear();selected.add(n);list()};
 $('allParts').onclick=()=>{let any=initial.some(p=>can(p)&&!selected.has(p.n));selected.clear();if(any)initial.filter(can).forEach(p=>selected.add(p.n));list()};
 $('batchTypes').onclick=e=>{
  let b=e.target.closest('button');if(!b)return;
  kind=b.dataset.kind;for(const x of $('batchTypes').children)x.classList.toggle('selected',x===b);
  edit.placeholder=kind==='caption'?'Точный текст надписи':'Опиши правку для выбранных частей';
  edit.maxLength=kind==='caption'?180:6000;
  for(const p of initial)if(!can(p))selected.delete(p.n);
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
  if(busy||pending||$('batchText')!==edit)return;
  const targets=initial.filter(x=>selected.has(x.n)&&can(x)).map(p=>p.target);
  if(!targets.length)return;
  busy=true;render();warn('batchError','');
  let done=await post('batch',{targets,kind,send,batch:crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2),text:edit.value.trim(),
    span:$('span').value,placement:$('placement').value,jpeg:kind==='cover'?jpeg.split(',')[1]:null},(cover()?'Обложки обновлены':send?'Отправлено на правку':'Сохранено в черновики')+' · '+targets.length);
  busy=false;
  if($('batchText')!==edit||!$('dialog').open)return;
  if(done){closeModal();setTab(false)}
  else{warn('batchError',$('toast').textContent);updateBatch?.();render()}
 }
 $('batchSave').onclick=()=>go(false);$('batchSend').onclick=()=>go(true);
 list();edit.focus()
};
$('bulk').onclick=massEdit;

// The guide is an explicit choice, independent of ownership and draft submission.
function guideHeader(){
 const rules=data?.guide?.rules||[],button=$('styleGuide');
 button.disabled=!data?.parts?.length;
 button.querySelector('span').textContent=rules.some(x=>x.conflict)?'Сверить':new Set(rules.map(x=>x.key)).size||'';
 button.classList.toggle('needsReview',rules.some(x=>x.conflict));
 if($('dialog').open&&$('guideList')){
  $('guideDelivery').textContent=guideDelivery();
  $('guideRefresh').hidden=$('guideList').dataset.stamp===data.guide?.stamp
 }
}
function guideDelivery(){
 if(!data.cloud)return 'Правила этого проекта';
 if(data.guide?.pending)return 'Сохранено на Mac · ждёт синхронизации';
 if(!data.cloud.last||data.cloud.paused||data.cloud.error||!data.cloud.authorized)return 'Локальная копия · Диск недоступен';
 return 'Общий проект · Google Диск'
}
function guidePanel(){
 if(!part||!version||!pauseForTools())return;
 const {rules=[],stamp=''}=data.guide||{};
 const groups=new Map();
 for(const r of rules){
  if(!groups.has(r.key))groups.set(r.key,[]);
  groups.get(r.key).push(r)
 }
 const card=(r,i)=>{
  const pin=r.pin;
  const src=pin?number(pin.n)+' · '+pin.label+' · '+tc(pin.at,true):'';
  return '<article class="guideRule'+(r.conflict?' conflict':'')+'">'+
   (pin?'<button data-zoom="'+i+'" class="guideImage" title="Увеличить кадр"><img alt="Кадр '+esc(src)+'" src="'+esc(route('/media/guide/'+r.rev))+'"><small>'+esc(src)+'</small></button>':'')+
   '<div><p>'+esc(r.text||'Правило снято')+'</p><div class="row"><small>'+esc(r.by)+'</small>'+
   '<button class="plain" data-change="'+i+'">'+(r.conflict?'Выбрать вариант':'Изменить')+'</button></div></div></article>'
 };
 let cards='';
 for(const group of groups.values()){
  if(group.length>1)cards+='<p class="warn">Два редактора изменили одно правило. Выбери вариант для следующих сессий.</p>';
  cards+=group.map(r=>card(r,rules.indexOf(r))).join('')
 }
 const ok=rules.some(r=>!r.conflict);
 panel('Стиль выпуска','<div class="teamform guideForm">'+
  '<div class="row"><div><b>Для всех частей</b><p class="hint" id="guideDelivery">'+esc(guideDelivery())+'</p></div><div class="grow"></div><button class="primary" id="guideNew">+ Правило</button></div>'+
  '<p>Каждая новая сессия получает эти правила и кадры. Уже запущенные задачи и готовые версии сохраняются.</p>'+
  '<button class="secondary" id="guideRefresh" hidden>Обновить список правил</button>'+
  '<div id="guideList" data-stamp="'+esc(stamp)+'">'+(cards||'<div class="guideEmpty">Закрепи общий приём монтажа. Например, где размещать подпись и как показывать реакцию. К правилу можно добавить кадр из монтажа.</div>')+'</div>'+
  (ok?'<div class="row guideFoot"><small>Нужно обновить готовый монтаж?</small><div class="grow"></div><button class="secondary" id="guideBatch">Выбрать части</button></div>':'')+'</div>','wide');
 $('guideNew').onclick=()=>guideForm(null,[]);
 $('guideRefresh').onclick=guidePanel;
 $('guideList').onclick=e=>{
  const change=e.target.closest('[data-change]'),zoom=e.target.closest('[data-zoom]');
  if(change){const r=rules[+change.dataset.change];guideForm(r,groups.get(r.key))}
  if(zoom){
   const r=rules[+zoom.dataset.zoom];
   panel('Кадр из монтажа','<div class="teamform guideForm"><img class="guideLarge" alt="Образец" src="'+esc(route('/media/guide/'+r.rev))+'"><p>'+esc(r.text)+'</p><button class="secondary" id="guideBack">К правилам</button></div>','wide');
   $('guideBack').onclick=guidePanel
  }
 };
 if($('guideBatch'))$('guideBatch').onclick=()=>{
  massEdit();
  if(!$('batchText'))return;
  $('batchText').value='Сверь оформление с правилами и образцами из стиля выпуска. Исправь только расхождения. Сохрани речь, исходные реакции, монтаж и звук в остальных местах.';
  $('batchText').oninput()
 }
}
function guideForm(rule,group){
 const target={n,version:version.id},at=raw()?null:frame();
 const pinned=rule?.pin;
 const label=at==null?'Для примера открой «Монтаж»':'Прикрепить кадр · '+number(n)+' · '+version.label+' · '+tc(at,true);
 const deleted=rule&&!rule.text;
 const shared=data.cloud?'Правило и прикреплённый кадр увидит команда на Диске.':'Правило сохранится в этом проекте.';
 panel(rule?.conflict?'Объединить изменения':rule?'Изменить правило':'Новое правило',
  '<div class="teamform guideForm"><p>'+shared+' Сохранение не запускает монтаж.</p>'+
  (deleted?'<p>Выбран вариант с удалением этого правила.</p>':
   '<label>Что должно повторяться во всех частях<textarea rows="5" maxlength="2000" id="guideText" placeholder="Например, показывай подсказку в правом нижнем углу"></textarea></label>'+
   (pinned?'<label class="optin"><input type="checkbox" checked id="guideKeep">Оставить прежний образец</label>':'')+
   '<label class="optin"><input type="checkbox" id="guidePin" '+(at==null?'disabled':'')+'>'+esc(label)+'</label><img hidden alt="Образец правила" id="guidePreview">')+
  '<p class="warn" id="guideError" hidden role="status"></p><div class="row guideFoot"><button class="plain" id="guideBack">Назад</button>'+
  (rule&&!rule.conflict?'<button class="plain" id="guideDrop">Убрать</button>':'')+
  '<div class="grow"></div><button class="primary" id="guideSave">'+(deleted?'Убрать правило':'Сохранить')+'</button></div></div>');
 const edit=$('guideText'),save=$('guideSave'),pin=$('guidePin'),keep=$('guideKeep'),preview=$('guidePreview');
 $('guideBack').onclick=guidePanel;
 if(edit){
  edit.value=rule?.text||'';
  edit.oninput=()=>{save.disabled=!edit.value.trim()};
  const previewFrame=()=>{
   preview.hidden=true;
   if(keep?.checked){preview.src=route('/media/guide/'+rule.rev);preview.hidden=false}
   else if(pin.checked&&v.videoWidth&&n===target.n&&version.id===target.version&&frame()===at){
    try{preview.src=imagePreview(v);preview.hidden=false}catch{}
   }
  };
  if(keep)keep.onchange=()=>{if(keep.checked)pin.checked=false;previewFrame()};
  pin.onchange=()=>{if(pin.checked&&keep)keep.checked=false;previewFrame()};
  edit.oninput();previewFrame();edit.focus()
 }
 async function apply(remove){
  if(pending)return;
  const body={...target,text:edit?.value.trim()||'',remove};
  if(rule){body.key=rule.key;body.parents=group.map(r=>r.rev)}
  if(!remove&&pin?.checked&&at!=null)body.frame=at;
  else if(!remove&&keep?.checked)body.keep=rule.rev;
  save.disabled=true;if($('guideDrop'))$('guideDrop').disabled=true;
  const ok=await post('guide',body,remove?'Правило убрано':'Стиль выпуска сохранён');
  if($('guideSave')!==save||!$('dialog').open)return;
  if(ok)guidePanel();
  else{
   save.disabled=false;if($('guideDrop'))$('guideDrop').disabled=false;
   warn('guideError',$('toast').textContent)
  }
 }
 save.onclick=()=>apply(!!deleted);
 if($('guideDrop'))$('guideDrop').onclick=()=>{
  $('guideDrop').textContent='Убрать для всех';
  $('guideDrop').onclick=()=>apply(true)
 }
}
$('styleGuide').onclick=guidePanel;

// Keep the review player paused while comparing. Only one version is audible.
function renderFork(){
 const row=$('branchBar'),fork=part?.fork;
 row.hidden=!fork;
 if(!fork)return;
 const working=part.jobs.some(j=>j.kind==='resolve');
 row.innerHTML='<span>'+icon('stack')+'<b>'+(working?'Объединяю версии':'Конфликт версий')+'</b><small>'+esc(fork.heads.map(x=>x.by).join(' · '))+'</small></span><strong>Сравнить '+icon('right')+'</strong>';
 row.onclick=()=>compareFork()
}
function cleanupFork(){
 for(let item of document.querySelectorAll('#forkPanel video')){
  item.pause();item.removeAttribute('src');item.load()
 }
}
$('dialog').addEventListener('close',cleanupFork);
function compareFork(){
 if(!part?.fork||!pauseForTools())return;
 const initial=part, fork=initial.fork, ids=fork.heads.map(x=>x.id), [first]=fork.heads;
 const local=mine(initial), waiting=initial.jobs.some(j=>j.id)||initial.owner?.loading||initial.busy;
 const can=local&&!waiting;
 const prefs=fork.heads.length>2?'<label class="forkSelect">С какой версией сравнить<select id="chooseSide">'+fork.heads.slice(1).map((x,i)=>'<option value="'+(i+1)+'">'+esc(x.by+' · '+x.label+' · '+tc(x.frames,true))+'</option>').join('')+'</select></label>':'';
 panel('Конфликт версий','<div class="teamform" id="forkPanel">'+
  '<div class="row forkHeading"><b>'+number(initial.n)+' · '+esc(initial.title)+'</b><div class="grow"></div><button id="openAncestor" class="plain"></button></div>'+prefs+
  '<div class="forkCards" id="sides"></div>'+
  (can?'<label class="forkNote">Что сохранить при слиянии <span>· необязательно</span><textarea rows="2" id="mergeNote" maxlength="3000" placeholder="Например, оставь начало из А и реакцию в конце из Б"></textarea></label>':'')+
  '<p id="forkHint"></p><p id="forkError" class="warn" role="status" hidden></p>'+
  '<div class="row forkFoot"><span class="hint">Обе версии останутся в истории.</span><div class="grow"></div>'+
  (local?'<button class="primary" id="mergeBranches" '+(waiting?'disabled':'')+'></button>':'<button class="primary" id="joinFork">'+(initial.owner.held?'Работать вместе':'Взять в работу')+'</button>')+
  '</div></div>','wide');
 let other=fork.heads[1];
 const root=$('forkPanel'),sides=$('sides'),cta=$('mergeBranches');
 function card(x,i){
  const media=route('/media/'+x.vid+'/film');
  const letter=i?'Б':'А';
  const when=tc(x.frames,true);
  return '<section><div class="row"><i>'+letter+'</i><b>'+esc(x.by)+'</b><span>'+esc(x.label)+' · '+when+'</span></div>'+
   '<video preload="none" playsinline controls src="'+esc(media)+'" poster="'+esc(route('/media/'+x.vid+'/poster'))+'" aria-label="Версия '+letter+'"></video>'+
   '<p>'+esc(x.delta||prose(x.summary).slice(0,200))+'</p>'+
   '<div class="row"><button class="plain" data-view="'+i+'">'+(x.point!=null?'К первой правке':'В плеере')+'</button><div class="grow"></div>'+
   (can?'<button class="secondary" data-keep="'+i+'">Оставить '+letter+'</button>':'')+'</div></section>'
 }
 function explain(){
  const algorithm=other.pair?.automatic&&!$('mergeNote')?.value.trim();
  const help=!local?'Чтобы объединить версии на своём Mac, подключись к работе над частью.':waiting?'Дождись завершения текущей работы.':algorithm?
    'Правки совместимы. Монтажная объединит их на этом Mac без вызова провайдера. С уточнением задачу получит агент.':
    (other.pair?.reason?other.pair.reason+' ':'')+engineName(initial)+' получит копии двух веток и общей версии. Результат появится на проверке.';
  $('forkHint').textContent=help;
  if(cta)cta.textContent=waiting?'В работе…':algorithm?'Объединить на Mac':'Объединить агентом'
 }
 function draw(){
  cleanupFork();
  const base=other.pair?.base||fork.base;
  $('openAncestor').textContent='Общая версия · '+base.label+' '+tc(base.frames,true);
  $('openAncestor').onclick=()=>openPart(initial.n,base.vid);
  sides.innerHTML=card(first,0)+card(other,1);
  for(const video of sides.querySelectorAll('video')){
   video.onplay=()=>{for(const other of sides.querySelectorAll('video'))if(other!==video)other.pause()};
   video.onerror=()=>{if(video.hasAttribute('src'))warn('forkError','Не удалось получить видео. Проверь подключение к Диску.')}
  }
  explain()
 }
 async function run(pick){
  if(pending||!can)return;
  const mode=pick?'pick':'merge',parents=[first.id,other.id];
  const body={mode,n:initial.n,version:initial.latest,parents,heads:ids,root:initial.owner.root,chosen:pick?.id,instruction:$('mergeNote').value.trim()};
  const buttons=root.querySelectorAll('button,select');
  for(const b of buttons)b.disabled=true;
  const pass=await post('resolve',body,pick?'Выбранная версия сохранена':'Объединяю на этом Mac');
  if($('forkPanel')!==root)return;
  if(pass){closeModal();if(pick)openPart(initial.n);else setTab(true)}
  else{warn('forkError',$('toast').textContent);for(const b of buttons)b.disabled=false}
 }
 sides.onclick=e=>{
  const b=e.target.closest('button');
  if(!b)return;
  if(b.dataset.view!=null){const x=+b.dataset.view?other:first;openPart(initial.n,x.vid,'film',x.point||0)}
  if(b.dataset.keep!=null)run(+b.dataset.keep?other:first)
 };
 if($('chooseSide'))$('chooseSide').onchange=e=>{other=fork.heads[+e.target.value];draw()};
 if($('mergeNote'))$('mergeNote').oninput=explain;
 if(cta)cta.onclick=()=>run(null);
 if($('joinFork'))$('joinFork').onclick=()=>{cleanupFork();ownershipPanel(initial.owner.held?'join':'claim',true)};
 draw()
}
