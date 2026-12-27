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
 w.eval(fs.readFileSync('studio/web/team.js','utf8')+'\nObject.assign(window,{updateTeam:teamHeader,observerActions,teamInbox,takeoverRow,bindTakeover,enterEditor,progressCard:typeof progressCard==="function"?progressCard:null});');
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

test('the editor distinguishes running edits from sending feedback and isolates the current part',t=>{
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
 assert.match(get('startHere').textContent,/правки/i);
 assert.equal(get('suggest'),null);
 for(const p of w.data.parts)p.owner.mine=true;
 w.teamInbox(0);
 assert.equal(get('dialogbody').querySelectorAll('.incomingLine').length,1);
 assert.match(get('dialogbody').textContent,/Интро/);
 assert.doesNotMatch(get('dialogbody').textContent,/Финал/);
 get('incomingAll').click();
 assert.match(get('sendSelected').textContent,/1$/);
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

test('one click on a free part opens only its incoming notes after a fresh assignment',async t=>{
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
 assert.equal(get('dialogbody').querySelectorAll('.incomingLine').length,1);
 assert.match(get('dialogbody').textContent,/Интро/);
 assert.equal(get('sendSelected').disabled,true);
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
