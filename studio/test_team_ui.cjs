// Run from the repository root with Node 22+ and jsdom 27 (see README).
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');

function editor(legacy=false){
 const dom=new JSDOM(fs.readFileSync('studio/web/index.html','utf8'),{runScripts:'outside-only'});
 const w=dom.window;
 const get=id=>w.document.getElementById(id);
 w.data={cloud:{role:'peer',authorized:true,last:1},parts:['Интро','Вопрос','Финал'].map((title,n)=>({
  title,n,latest:1,notes:[],jobs:[],owner:{held:false,mine:false,epoch:0,legacy}
 }))};
 Object.assign(w,{part:w.data.parts[0],n:0,$:get,esc:String,icon:()=>'',timeStr:String,number:String,
  ordered:()=>w.data.parts,importing:false,v:{pause(){}},rememberFrame(){},saveDraft(){},pending:false,
  panel(title,body){get('dialogbody').innerHTML=body;get('dialog').open=true}});
 w.latest=()=>true;
 w.tc=x=>String(x);
 w.eval(fs.readFileSync('studio/web/team.js','utf8')+'\nObject.assign(window,{delivery:{labelOwner,transferStatus},providerDialog,sessionProvider,updateTeam:teamHeader,observerActions,noteDispatch,dispatchNote,takeoverRow,bindTakeover,enterEditor,progressCard:typeof progressCard==="function"?progressCard:null});');
 w.updateTeam();
 return {w,get,dom};
}

test('one click starts local editing or joins a teammate even when the publisher is offline', async t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 const calls=[];
 w.post=async(action,body)=>{calls.push({action,body});return true};
 w.data.cloud.paused=true;w.updateTeam();
 await get('partOwner').onclick();
 assert.equal(calls.length,1);
 assert.equal(calls[0].action,'assignment');
 assert.equal(calls[0].body.mode,'claim');
 assert.equal(calls[0].body.targets[0].n,0);
 assert.equal(get('dialog').open,false);
 w.part=w.data.parts[2];w.n=2;
 w.part.owner={held:true,legacy:true,name:'Таня',epoch:1};
 w.updateTeam();
 assert.equal(get('partOwner').disabled,false);
 await get('partOwner').onclick();
 assert.equal(calls[1].body.mode,'join');
 assert.equal(calls[1].body.targets[0].n,2);
 assert.equal(get('dialog').open,false);
 get('chooseParts').click();
 get('assignModes').querySelector('[data-mode=join]').click();
 assert.equal(get('takeParts').disabled,false);
 assert.doesNotMatch(get('assignHint').textContent,/запрос|подтвердит/i);
 assert.equal(get('assignList').querySelector('[data-number="2"]').disabled,false);
});

test('open picker follows incoming changes and preserves only unchanged deliberate choices',t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 get('chooseParts').click();
 const row=n=>get('assignList').querySelector('[data-number="'+n+'"]');
 row(1).click();
 w.data.parts=w.data.parts.map(p=>p.n?{...p}:{...p,owner:{held:true,epoch:1,name:'Таня'}});
 w.updateTeam();
 assert.equal(row(0).disabled,true);
 assert.equal(row(1).checked,true);
 assert.equal(get('assignList').querySelectorAll('input:checked').length,1);
 w.data.parts[1].latest=2; w.updateTeam();
 assert.equal(row(1).checked,false);
 assert.equal(get('takeParts').disabled,true);
 row(2).click(); w.data.cloud.paused=true;w.updateTeam();
 assert.equal(get('takeParts').disabled,false);
});

test('search by editor or fragment limits bulk selection to visible matches',t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 get('chooseParts').click();
 const input=get('assignSearch');
 assert.ok(input);
 input.value='воп';input.dispatchEvent(new w.Event('input'));
 get('assignAll').click();
 assert.deepEqual([...get('assignList').querySelectorAll('input:checked')].map(e=>e.dataset.number),['1']);
 input.value='';input.dispatchEvent(new w.Event('input'));
 assert.equal(get('assignList').querySelectorAll('input:checked').length,1);
});

test('on first connection the team waits for the current roster before assigning',t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 w.data.cloud.last=null; w.updateTeam();
 get('chooseParts').click();
 assert.equal(get('takeParts').disabled,true);
 w.data.cloud.last=1;w.updateTeam();
 assert.equal(get('takeParts').disabled,false);
});

test('team mode exposes separate counts and searches the current editor by name',t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.data.parts[2].owner={held:true,name:'Таня',epoch:1};
 get('chooseParts').click();
 const join=get('assignModes').querySelector('[data-mode=join]');
 assert.match(join.textContent,/1/);
 join.click();
 const input=get('assignSearch');
 input.value='ТАНЯ';input.dispatchEvent(new w.Event('input'));
 assert.equal(get('assignList').querySelectorAll('input').length,1);
 assert.equal(get('assignList').querySelector('input').dataset.number,'2');
});

test('the editor distinguishes running edits from sending feedback and isolates the current part',async t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 w.part.notes=[{state:'draft',id:1,version:1,text:'Стук'}];
 get('outbox').innerHTML=w.observerActions(w.part);
 assert.match(get('startHere').textContent,/монтаж/i);
 assert.match(get('suggest').textContent,/команд/i);
 assert.doesNotMatch(get('outbox').textContent,/запроси|основной Mac/i);
 for(const p of w.data.parts){
  p.versions=[{id:1,label:'v01'}];
  p.notes.push({id:p.n+2,state:'received',version:1,author:'Автор',at:10,text:p.title});
 }
 w.part.notes.shift();
 w.part.notes[0].state='delivered';
 get('outbox').innerHTML=w.observerActions(w.part);
 assert.match(get('startHere').textContent,/Взять в работу/i);
 assert.equal(get('suggest'),null);
 assert.equal(get('inbox'),null);
 assert.equal(get('chooseHere'),null);
 for(const p of w.data.parts)p.owner.mine=true;
 const z=w.part.notes[0],calls=[];
 w.post=async(...args)=>{calls.push(args);return true};w.setTab=()=>{};
 assert.match(w.noteDispatch(w.part,z),/В монтаж/);
 await w.dispatchNote(w.part,w.data.parts[1].notes[0]);
 assert.equal(calls.length,0);
 await w.dispatchNote(w.part,z);
 assert.equal(calls.length,1);
 assert.equal(calls[0][0],'dispatch');
 assert.equal(calls[0][1].selection.length,1);
 assert.equal(calls[0][1].selection[0].id,z.id);
 z.version=0;assert.match(w.noteDispatch(w.part,z),/Применить к v01/);
 w.part.approved=1;assert.equal(w.noteDispatch(w.part,z),'');
});

test('takeover sits inside feedback for an occupied part and only changes its assignment',async t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 let calls=[];
 w.post=async(...args)=>{calls.push(args);return true};
 const render=()=>{
  get('outbox').innerHTML=w.observerActions(w.part);
  w.bindTakeover(w.part);
 };
 w.part.notes=[{state:'delivered',id:1,version:1,author:'Саша',text:'Стук'}];
 render();
 assert.equal(get('takeoverHere'),null);
 w.part.owner={held:true,legacy:true,epoch:3,name:'Саша'};
 render();
 assert.equal(get('takeoverHere').textContent,'Перехватить');
 assert.match(get('outbox').textContent,/Саша/);
 assert.equal(get('startHere').textContent,'Работать вместе');
 assert.equal(get('suggest'),null);
 await get('takeoverHere').onclick();
 assert.equal(calls.length,1);
 assert.equal(calls[0][0],'assignment');
 assert.equal(calls[0][1].mode,'takeover');
 assert.deepEqual(JSON.parse(JSON.stringify(calls[0][1].targets)),[{n:0,version:1,epoch:3}]);
 assert.equal(get('dialog').open,false);
 assert.equal(w.part.notes[0].state,'delivered');
 assert.equal(get('takeoverHere').disabled,true);
 w.part.owner.people=['Саша','Я'];w.part.owner.mine=true;
 w.part.owner.info='Состав изменился. Проверьте выбор.';
 get('outbox').innerHTML=w.takeoverRow(w.part);
 assert.ok(get('takeoverHere'));
 assert.match(get('outbox').textContent,/Состав изменился/);
 assert.match(get('outbox').textContent,/Саша/);
 w.part.owner.people=['Я'];get('outbox').innerHTML=w.takeoverRow(w.part);
 assert.equal(get('takeoverHere'),null);
 w.part.owner.mine=false;w.part.owner.people=['Саша'];w.part.approved=1;
 get('outbox').innerHTML=w.takeoverRow(w.part);
 assert.equal(get('takeoverHere'),null);
 w.part.approved=null; w.data.cloud.paused=true;render();
 assert.equal(get('takeoverHere').disabled,false);
 assert.equal(get('startHere').disabled,false);
 w.data.cloud.paused=false;render();
 const old=get('takeoverHere');
 w.part={...w.part,latest:3};w.data.parts[0]=w.part;
 await old.onclick();
 assert.equal(calls.length,1);
});

test('claiming a part never opens a team dialog or runs another author’s notes',async t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.version={id:1};
 for(const p of w.data.parts){
  p.versions=[{id:1,label:'v01'}];
  p.notes.push({id:p.n+1,state:'received',version:1,author:'Саша',text:p.title});
 }
 w.data.parts[2].owner.mine=true;
 let calls=[];
 w.post=async(action,body)=>{
  calls.push(action);
  assert.equal(body.mode,'claim');
  await Promise.resolve();
  w.data.parts[0]=w.part={...w.part,owner:{mine:true,held:true,epoch:1}};
  return true;
 };
 await w.enterEditor();
 assert.deepEqual(calls,['assignment']);
 assert.equal(get('dialog').open,false);
 assert.equal(w.part.notes.length,1);
 assert.equal(get('sendSelected'),null);
});

test('feedback tells delivery, a queued edit and an active session apart',t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.part.notes=[{state:'received',id:10,author:'Саша',text:'Звук',version:1}];
 const status=()=>{get('outbox').innerHTML=w.progressCard(w.part);return get('outbox').textContent};
 assert.match(status(),/Монтаж не запущен/);
 w.part.notes[0].state='sent';w.part.notes[0].job=7;
 w.part.jobs=[{id:7,kind:'edit',state:'queued',provider:'codex'}];
 assert.match(status(),/В очереди/);
 assert.doesNotMatch(status(),/В работе/);
 w.part.jobs[0].state='running';
 assert.match(status(),/В работе.*Codex/);
 assert.equal(get('outbox').querySelector('.live'),null,'The 7px header dot cannot contain a status label');
 assert.doesNotMatch(status(),/не запущен/);
 w.part.owner={held:true,mine:true,taking:true,people:['Я','Саша']};
 assert.doesNotMatch(w.takeoverRow(w.part),/Перехватить|подтвер|Жду/);
});

test('style batch can start on free and occupied parts without asking another Mac',async t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.version={label:'v01',id:1};w.lastV=p=>p.versions[0];
 w.setTab=()=>{};w.closeModal=()=>{};w.warn=()=>{};
 w.data.guide={rules:[{key:'a',text:'Заголовок',rev:'1',by:'А'}],pending:false,stamp:'one'};
 w.data.cloud.paused=true;
 w.data.parts.forEach(p=>{p.versions=[{id:1,v:1}]});
 w.data.parts[1].owner={epoch:2,root:'R',roster:'roster',head:'head',held:true,mine:false,name:'Рома'};
 w.data.parts[2].approved=1;
 w.updateTeam();
 const calls=[];
 w.post=async(action,body)=>{calls.push({action,body});return true};
 get('styleGuide').click();get('guideBatch').click();
 const row=i=>get('checklist').querySelector('[data-id="'+i+'"]');
 assert.equal(calls.length,0);
 assert.match(get('batchText').value,/оформление/);
 assert.equal(row(0).disabled,false);
 assert.equal(row(1).disabled,false);
 assert.equal(row(2).disabled,true);
 assert.equal(row(1).checked,false);
 assert.match(get('checklist').textContent,/Рома/);
 assert.match(get('batchSend').textContent,/запустить/i);
 row(1).click();
 assert.match(get('batchSummary').textContent,/вместе/i);
 w.data.parts[1].owner.epoch++;
 w.updateTeam();
 assert.equal(row(1).checked,false);
 assert.equal(row(0).checked,true);
 assert.match(get('batchText').value,/оформление/);
 row(1).click();
 await get('batchSend').onclick();
 assert.equal(calls.length,1);assert.equal(calls[0].action,'batch');
 const body=calls[0].body;
 assert.equal(body.send,true);
 assert.deepEqual(Array.from(body.targets,p=>p.enter),['claim','join']);
 assert.equal(body.targets[1].epoch,3);
 assert.equal(body.targets[1].roster,'roster');
});

test('guide pins only an explicit film frame and never dispatches feedback',async t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.version={label:'v02',id:7};w.raw=()=>false;w.frame=()=>39;w.route=s=>s;
 w.data.guide={rules:[],pending:false,stamp:'old'};
 w.data.cloud.paused=true;
 w.part.notes=[{state:'draft',text:'частное замечание'}];
 w.updateTeam();
 const calls=[];
 w.post=async(action,body)=>{calls.push({action,body});return true};
 get('styleGuide').click();
 assert.doesNotMatch(get('dialogbody').textContent,/частное замечание/);
 get('guideNew').click();
 assert.equal(get('guideSave').disabled,true);
 get('guideText').value='Справа внизу';get('guideText').dispatchEvent(new w.Event('input'));
 assert.equal(get('guideSave').disabled,false);
 assert.equal(get('guidePin').checked,false);
 get('guidePin').click();
 await get('guideSave').onclick();
 assert.equal(calls.length,1);assert.equal(calls[0].action,'guide');
 assert.equal(calls[0].body.frame,39);assert.equal(calls[0].body.version,7);
 assert.equal(calls[0].body.text,'Справа внизу');
 w.raw=()=>true;
 get('styleGuide').click();get('guideNew').click();
 assert.ok(!get('guidePin')||get('guidePin').disabled);
 assert.equal(w.part.notes[0].state,'draft');
});

test('one click runs only this Mac’s delivered notes on the displayed version',async t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 w.version={id:1};w.setTab=()=>{};w.toast=()=>{};
 w.part.notes=[{id:11,state:'received',author:'Имя',ownDelivery:true,nonce:'own-note-999',text:'Тише',version:1}];
 get('outbox').innerHTML=w.observerActions(w.part);
 assert.match(get('startHere').textContent,/Взять и запустить.*1/);
 const calls=[];
 w.post=async(action,body)=>{
  calls.push([action,body]);
  if(action==='assignment'){
   w.data.parts[0]=w.part={...w.part,owner:{mine:true,held:true,epoch:1}};
   w.part.notes.push({id:12,state:'received',author:'Имя',text:'Соавтор',version:1});
  }
  return true
 };
 await w.enterEditor();
 assert.deepEqual(calls.map(c=>c[0]),['assignment','dispatch']);
 assert.deepEqual(Array.from(calls[1][1].selection,x=>x.id),[11]);
 w.part.owner={held:false,mine:false,epoch:2};
 get('outbox').innerHTML=w.observerActions(w.part);
 assert.doesNotMatch(get('startHere').textContent,/запустить/i);
 w.part.notes.pop();w.part.notes[0].version=2;
 get('outbox').innerHTML=w.observerActions(w.part);
 assert.doesNotMatch(get('startHere').textContent,/запустить/i);
});

test('peer can preview an archived film without changing approval and restore just that version',async t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 const current={id:31,v:3,label:'v03',stamp:1234,frames:2400,by:'Монтажёр'};
 const old={id:9,v:1,label:'v01',stamp:1111,frames:1800,archive:1};
 Object.assign(w.part,{latest:31,approved:31,versions:[current,old]});
 const posted=[];
 let confirm;
 Object.assign(w,{version:current,menus(){},setTab(){},prose:x=>x||'',lastV:p=>p.versions.find(x=>x.id===p.latest),
  latest:()=>w.version.id===w.part.latest,route:x=>x,assignmentTarget:()=>({n:0,version:31,epoch:1}),
  openPart(n,vid){assert.equal(n,0);w.version=vid===old.id?old:current},
  confirmAction(title,text,label,callback){confirm={title,text,label,callback}},
  post:async(a,body)=>{posted.push([a,body]);return true}
 });
 w.eval(fs.readFileSync('studio/web/revisions.js','utf8')+'\nObject.assign(window,{historyActions,returnActions,reopen,restoreVersion});');
 w.historyActions();
 get('outbox').innerHTML=w.returnActions();
 assert.equal(get('reopen').textContent,'Вернуть в работу');
 assert.ok(get('rollback'));
 assert.match(get('history').textContent,/v01 · локальный архив/);
 assert.equal(get('history').querySelectorAll('[data-restore]').length,1);
 get('history').querySelector('[data-vid="9"]').click();
 w.historyActions();
 get('outbox').innerHTML=w.returnActions();
 assert.equal(get('restoreHere').textContent,'Восстановить v01');
 assert.equal(posted.length,0);
 get('history').querySelector('[data-restore="9"]').click();
 assert.match(confirm.text,/Утверждение снимется, когда новая копия будет готова/);
 assert.equal(posted.length,0);
 await confirm.callback();
 assert.equal(posted.length,1);
 assert.equal(posted[0][0],'restoreVersion');
 assert.equal(posted[0][1].source,9);
 assert.equal(posted[0][1].approved,31);
 assert.equal(posted[0][1].version,31);
 w.part.jobs=[{id:7,revision:'restoreVersion',state:'running'}];
 w.historyActions();
 assert.ok(get('history').querySelector('[data-restore="9"]').disabled);
 assert.doesNotMatch(w.returnActions(),/id="reopen"/);
});

test('comments show date, edit time and attachment, version credit never guesses the sender',t=>{
 const {w,get,dom}=editor(true);t.after(()=>dom.window.close());
 w.noteLabel=()=>'';w.data.cloud.name='Автор комментария';
 w.eval(fs.readFileSync('studio/web/references.js','utf8')+'\nObject.assign(window,{versionCredit,noteDetails,dateTag});');
 const d=Date.UTC(2026,1,18,14,30);
 const host=get('reviewAuthor');
 host.innerHTML=w.versionCredit({v:2,by:'Редактор',stamp:d});
 assert.match(host.textContent,/На проверку · Редактор/);
 assert.equal(host.querySelector('time').dateTime,new Date(d).toISOString());
 host.innerHTML=w.versionCredit({v:2,stamp:0,localEdit:true});
 assert.equal(host.textContent,'Автор не указан');
 assert.match(w.versionCredit({v:1,archive:true}),/Локальный архив/);
 host.innerHTML=w.noteDetails({stamp:d,edited:d+2000,state:'received',refs:[{name:'Пример.jpg',size:1500}]});
 assert.match(host.textContent,/Автор комментария/);
 assert.match(host.textContent,/Пример.jpg/);
 assert.match(host.querySelector('time').title,/Создано .*Изменено/);
 assert.equal(host.querySelector('time').dateTime,new Date(d+2000).toISOString());
});

test('motion preview matches frame index, preserves active time input, stops insert on a newer version',t=>{
 const dom=new JSDOM(fs.readFileSync('studio/web/animations.html','utf8'),{
  url:'http://localhost/animations.html?n=0&version=6&frame=20&length=21',runScripts:'outside-only'});
 t.after(()=>dom.window.close());
 const w=dom.window,get=id=>w.document.getElementById(id);
 const seen=[];
 w.matchMedia=()=>({matches:true});
 get('sprite').getContext=()=>({clearRect(){},drawImage:(img,x,y)=>seen.push(x/360+8*y/360)});
 w.eval(fs.readFileSync('studio/web/animations.js','utf8').replace(/\ninit\(\);\s*$/,'')+
  '\npart={latest:6,jobs:[]};version={v:2,frames:90,id:6};ready=true;canPlay=true;'+
  'Object.assign(window,{defaults,displayCatalog,draw,spec,part,controls,position})');
 w.displayCatalog();
 assert.equal(get('library').querySelectorAll('button').length,10);
 w.defaults();
 assert.equal(w.spec().frames,21);
 for(let i=19;i<=41;i++)w.draw(i);
 assert.deepEqual(seen,Array.from({length:21},(_,i)=>Math.floor(48*i/21)));
 w.position(1803,-24);assert.equal(w.spec().x,1500);assert.equal(w.spec().y,0);
 get('start').focus();get('start').value='00:01:';w.controls();
 assert.equal(get('start').value,'00:01:');
 assert.equal(get('insert').disabled,false);
 w.part.latest=7;w.controls();
 assert.equal(get('insert').disabled,true);
 assert.match(get('status').textContent,/предыдущая версия/);
});

test('publish card distinguishes queued, each lane, remote confirmation, delay, errors and Finder mirrors', t=>{
 const {w,get,dom}=editor();t.after(()=>dom.window.close());
 const p=w.data.parts[0],d=w.data.cloud;
 p.latest=83;p.versions=[{id:83,v:7,label:'v07',localEdit:true}];p.owner={held:true,mine:true,waiting:true};
 Object.assign(w,{lastV:item=>item.versions.find(v=>v.id===item.latest),num:x=>String(x).padStart(2,'0')});
 const {transferStatus:status,labelOwner}=w.delivery;
 Object.assign(d,{queued:1,readyParts:{0:6},matched:{},fresh:true,verified:false,target:'drive'});
 assert.equal(status(p).text,'В очереди');
 assert.match(status(p).title,/v06/);
 d.transfer={n:0,v:7,index:1,total:2,lane:'film',step:'upload'};
 assert.match(labelOwner(p),/Загружаю 1\/2/);
 d.transfer.step='verify';assert.match(labelOwner(p),/Сверяю 1\/2/);
 d.transfer.index=2;d.transfer.lane='raw';assert.match(labelOwner(p),/Сверяю 2\/2/);
 d.transfer.step='publish';assert.match(labelOwner(p),/Публикую v07/);
 d.error='Нет сети';assert.match(labelOwner(p),/Ждёт отправки/);
 d.error='';d.paused=true;assert.match(labelOwner(p),/На паузе/);
 Object.assign(d,{paused:false,transfer:null,readyParts:{0:7}});
 p.owner.waiting=false;assert.doesNotMatch(labelOwner(p),/На Диске/);
 Object.assign(d,{queued:0,matched:{0:7},verified:true});
 assert.match(labelOwner(p),/На Диске · v07/);
 w.updateTeam();assert.equal(get('cloud').dataset.status,'ok');
 d.fresh=false;assert.doesNotMatch(status(p).text,/На Диске/);
 d.fresh=true;d.target='folder';assert.match(status(p).text,/В папке/);
 d.error='Диск недоступен';w.updateTeam();assert.equal(get('cloud').dataset.status,'warn');
});


test('native updater only offers a real release, blocks unfinished operations and saves before restart',async t=>{
 const {w,get,dom}=editor();t.after(()=>dom.window.close());
 let sent=[],saved=[],requests=[];
 Object.assign(w,{native:{postMessage(q){sent.push(q.action)}},standaloneLibrary:false,version:{id:4},refBusy:()=>false,
  rememberFrame:()=>saved.push('frame'),saveDraft:()=>saved.push('draft'),toast(){},
  library:async q=>{requests.push(q.action);return {ready:true}}});
 const js=fs.readFileSync('studio/web/projects.js','utf8');
 w.eval(js.slice(js.indexOf('// The native controller supplies')));
 const button=get('installUpdate'),badge=get('appVersion');
 assert.doesNotMatch(fs.readFileSync('studio/web/app.js','utf8'),/· T9/);
 assert.equal(badge.textContent,'__APP_VERSION__');
 assert.equal(button.hidden,true);
 assert.equal(get('inbox'),null);
 assert.equal(button.parentElement,badge.parentElement);
 assert.deepEqual(sent,['releaseInfo']);
 badge.click();assert.deepEqual(sent,['releaseInfo','probeRelease']);
 for(const version of ['','not-a-version','<b>0.1.9</b>']){
  w.studioRelease({version,busy:false});assert.equal(button.hidden,true);
 }
 w.studioRelease({version:'0.1.9',busy:false});
 assert.equal(button.hidden,false);assert.equal(button.textContent.trim(),'Обновиться');
 assert.match(button.title,/0\.1\.9/);button.click();
 w.studioRelease({version:'0.1.9',busy:true});button.click();
 assert.deepEqual(sent,['releaseInfo','probeRelease','installRelease']);
 w.pending=true;
 assert.equal((await w.studioUpdateReady(true)).ready,false);
 assert.equal(requests.length,0);
 w.pending=false;
 assert.equal((await w.studioUpdateReady(false)).ready,true);
 assert.equal((await w.studioUpdateReady(true)).ready,true);
 assert.equal(w.document.body.inert,true);
 await w.studioCancelUpdate();
 assert.equal(w.document.body.inert,false);
 await w.studioBeforeQuit();
 assert.deepEqual(requests,['updateStatus','updatePrepare','updateCancel','flushOnQuit']);
 assert.equal(saved.length,8);
 w.native=null;w.studioRelease({version:'0.1.9'});assert.equal(button.hidden,true)
});

test('owner sees Astra high and optional second opinion only for an active local Codex editor', async t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 w.part.owner.mine=true;w.part.sessions=[];w.lastV=()=>null;
 w.data.provider='codex';w.data.localHumor=true;
 w.data.editorProfile={model:'gpt-6.3-astra',effort:'high'};
 w.library=async()=>({providers:[{key:'codex',installed:true,signedIn:true}]});
 w.providerDialog();await new Promise(r=>setTimeout(r,1));
 assert.match(get('engines').textContent,/Astra 6.3 · High/);
 assert.equal(get('advisorSwitch').getAttribute('aria-checked'),'true');
 assert.match(w.sessionProvider(w.part),/High \+ Opus 5.6/);
 w.data.localHumor=false;
 assert.doesNotMatch(w.sessionProvider(w.part),/Opus/);
 w.part.provider='claude';
 assert.doesNotMatch(w.sessionProvider(w.part),/Astra/);
 delete w.data.localHumor;delete w.data.editorProfile;
 w.providerDialog();await new Promise(r=>setTimeout(r,1));
 assert.equal(get('advisorSwitch'),null);
 assert.doesNotMatch(get('engines').textContent,/Astra/);
});

test('two v09 cuts have distinct actions, even when timestamps match',t=>{
 const {w,get,dom}=editor();t.after(()=>dom.window.close());
 const old={id:52,v:9,label:'v09',stamp:new Date(2026,11,27,13,31).getTime(),frames:3924};
 const current={...old,id:55,v:10,stamp:new Date(2026,11,27,13,52).getTime()};
 Object.assign(w.part,{latest:55,versions:[current,old]});
 const other=w.data.parts[1];
 other.versions=[{...old}];
 let confirmation,opened;
 Object.assign(w,{version:old,menus(){},prose:()=>'',lastV:p=>p.versions.find(x=>x.id===p.latest),
  route:x=>x,assignmentTarget:()=>({}),openPart:(n,id)=>opened=id??w.part.latest,
  confirmAction:(title,body)=>confirmation={title,body}});
 w.eval(fs.readFileSync('studio/web/revisions.js','utf8')+'\n window.distinguishVersions=distinguishVersions;distinguishVersions(data.parts);historyActions();');
 assert.equal(other.versions[0].label,'v09');
 assert.equal(current.label,'v09 · 13:52');
 assert.equal(old.label,'v09 · 13:31');
 assert.ok(get('latest').textContent.includes(current.label));
 get('latest').click();
 assert.equal(opened,55);
 assert.equal(get('history').querySelectorAll('[data-restore]').length,1);
 get('oldver').querySelector('.restoreLink').click();
 assert.ok(confirmation.title.includes(old.label));
 assert.ok(confirmation.body.includes(current.label));
 other.versions.push({...other.versions[0],id:99});
 w.eval('distinguishVersions(data.parts)');
 assert.notEqual(other.versions[0].label,other.versions[1].label);
});

test('unplugged media warns once, retains the draft and reconnects even on a 304',async t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 const calls=[],old=w.data;
 const source=fs.readFileSync('studio/web/app.js','utf8');
 const refresh=source.slice(source.indexOf('async function refresh('),source.indexOf('async function post('));
 const statuses=[503,503,304,304];
 Object.assign(w,{standaloneLibrary:false,stamp:'test',query:0,refreshing:false,offline:false,
  token:'demo',route:route=>route,toast:msg=>calls.push(msg),
  fetch:async()=>({status:statuses.shift(),json:async()=>({error:'Проверь диск'})})});
 get('note').value='Не отправлять';
 w.eval(refresh+'\nwindow.pollState=refresh;');
 for(let i=0;i<4;i++){await w.pollState();assert.equal(w.refreshing,false)}
 assert.deepEqual(calls,['Проверь диск','Связь восстановлена']);
 assert.equal(w.offline,false);
 assert.equal(get('note').value,'Не отправлять');
 assert.equal(w.data,old);
 assert.equal(w.stamp,'test');
});

test('recheck is explicit, scoped to the current cut and shows the original count', t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 const js=fs.readFileSync('studio/web/app.js','utf8');
 w.eval(js.slice(js.indexOf('function recheckButton'),js.indexOf('async function refresh('))+
   '\nwindow.retryMarkup=recheckButton;');
 w.eval(js.slice(js.indexOf('const labels='),js.indexOf('const search='))+'\nwindow.renderState=stateLabel;');
 const el=get('dialogbody');
 el.innerHTML=w.renderState({state:'error',error:{recheck:1},drafts:3});
 assert.equal(el.textContent,'Проверка прервана · 1');
 el.innerHTML=w.renderState({state:'error',drafts:3});
 assert.equal(el.textContent,'Требует внимания');
 el.innerHTML=w.renderState({state:'notes',drafts:2});
 assert.equal(el.textContent,'Есть правки · 2');
 for(const recheck of [0,null,'1',-1])assert.equal(w.retryMarkup({recheck}),'');
 el.innerHTML=w.retryMarkup({recheck:1});
 assert.match(get('recheck').textContent,/ещё раз · 1$/);
 assert.match(el.textContent,/черновики останутся/);
 w.latest=()=>false;
 assert.equal(w.retryMarkup({recheck:1}),'');
});

test('slide review strip follows this version and the same original frames as the jump control',t=>{
 const {w,get,dom}=editor(); t.after(()=>dom.window.close());
 const js=fs.readFileSync('studio/web/app.js','utf8');
 Object.assign(w,{lane:'raw',version:{id:3,slides:true,raw_frames:300,source:900,spans:[
  [900,1000,null,'out'],[1000,1150,18,'cut'],[1050,1110,222,'other'],[1150,1200,168,'other']
 ]}});
 w.eval(js.split('\n')[1]+'\nconst raw=()=>lane==="raw";\n'+js.slice(js.indexOf('function rawSpan('),js.indexOf('function fitViewport('))+
        '\nwindow.draw=f=>sourceStrip(f,rawSpan(f))');
 const strip=get('sourceStrip'),status=get('sourceState'),detail=get('sourceDetail');
 assert.equal(strip.hidden,true);
 w.draw(0);
 assert.equal(strip.hidden,false);
 assert.equal(status.textContent,'Вырезано');
 assert.match(detail.textContent,/00:30:00.*00:33:10/);
 assert.equal(get('sourceCursor').getAttribute('transform'),'translate(38 0)');
 w.draw(100);
 assert.equal(status.textContent,'В монтаже');
 assert.equal(detail.textContent,'В ролике с  00:00:18');
 w.draw(160);
 assert.equal(status.textContent,'В монтаже');
 assert.equal(get('sourceUsed').getAttribute('d'),'M653 122H1575v13H653z');
 w.draw(250);
 assert.equal(status.textContent,'Другой микрофон');
 assert.equal(detail.textContent,'В ролике с  00:05:18');
 assert.equal(get('sourceOther').getAttribute('d'),'M1575 122H1882v13H1575z');
 w.version={...w.version,id:4,spans:[[900,1200,null,'out']]};
 w.draw(250);
 assert.equal(status.textContent,'Вырезано');
 assert.equal(get('sourceUsed').getAttribute('d'),'');
 assert.equal(get('sourceOut').getAttribute('d'),'M38 122H1882v13H38z');
 for(const [lane,generic,slides] of [['film',false,true],['raw',true,true],['raw',false,false]]){
  w.lane=lane;w.data.generic=generic;w.version.slides=slides;w.draw(110);assert.equal(strip.hidden,true)
 }
 w.part.events=[{type:'slides',version:4}];w.draw(110);assert.equal(strip.hidden,false);
 w.version={...w.version,spans:[]};w.draw(10);assert.equal(strip.hidden,true)
});
