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
 w.eval(fs.readFileSync('studio/web/team.js','utf8')+'\nwindow.updateTeam=teamHeader;');
 w.updateTeam();
 return {w,get,dom};
}

test('older host offers exclusive requests without pretending takeover is possible', t=>{
 const {w,get,dom}=editor(true); t.after(()=>dom.window.close());
 w.data.parts[2].owner={held:true,legacy:true,name:'Таня'};
 get('chooseParts').click();
 assert.equal(get('takeParts').disabled,false);
 assert.equal(get('assignModes').querySelector('[data-mode=takeover]:not([hidden]):enabled'),null);
 assert.match(get('assignHint').textContent,/основно.*Mac/i);
 assert.equal(get('assignList').querySelector('[data-number="2"]').disabled,true);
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
 assert.equal(get('takeParts').disabled,true);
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
