"use strict";

const $=id=>document.getElementById(id);
const query=new URLSearchParams(location.search);
const project=query.get('project')||'', n=Number(query.get('n')), vid=Number(query.get('version'));
const url=path=>path+(project?'?project='+encodeURIComponent(project):'');
const token=document.querySelector('[name="local-token"]').content;
const headers={'X-Pitch-Request':token};
const film=$('film'),stage=$('stage'),layer=$('layer'),canvas=$('sprite').getContext('2d');
const num=v=>String(v).padStart(2,'0');
const tc=f=>num(Math.floor(f/1800))+':'+num(Math.floor(f/30)%60)+':'+num(f%30);
const clamp=(v,l,h)=>Math.max(l,Math.min(v,h));
const even=v=>Math.round(v/2)*2;
const clipTime=()=>Math.floor(30*film.currentTime+0.001);
const catalog=[
 ['ring','Обводка','accent'],['arrow','Стрелка','accent'],
 ['underline','Подчёркивание','accent'],['target','Фокус','accent'],
 ['impact','Вспышка','reaction'],['bolt','Молния','reaction'],
 ['sparkle','Искры','reaction'],['question','Что?!','reaction'],
 ['plus','Плюс один','reaction'],['confetti','Конфетти','reaction']
];
const directions=['Слева вверху','Сверху','Справа вверху','Слева','По центру','Справа','Слева внизу','Снизу','Справа внизу'];
let part,version,sheet,chosen='ring',start=0,length=48,size=420,x=750,y=330,where=4;
let looping=true,drag=null,canPlay=false,rendering=false,jobId=null,jobOutput=null;
let playSeq=0,editSeq=0,ready=false;
const limit=()=>version.frames-1;
const spec=()=>({effect:chosen,start,frames:length,x,y,size});
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
const setStatus=(text,bad=false)=>{$('status').classList.toggle('problem',bad);$('status').textContent=text};
const state=async()=>{
 const res=await fetch(url('/api/state'),{headers,cache:'no-store'});
 if(!res.ok)throw Error('Не удалось открыть проект. Открой «Анимации» заново.');
 return (await res.json()).parts[n]
};

function displayCatalog(group='all'){
 const shown=catalog.filter(t=>group==='all'||group===t[2]);
 $('count').textContent=shown.length;
 $('library').classList.toggle('filtered',group!=='all');
 $('library').innerHTML=shown.map(([id,label])=>
  '<button class="tile" data-effect="'+id+'" aria-pressed="'+(id===chosen)+'"><img draggable="false" alt="" src="/motion/'+id+'-thumb.png"><span>'+label+'</span></button>').join('');
 $('categories').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.group===group)))
}
function choose(id){
 chosen=id;
 document.querySelectorAll('.tile').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.effect===chosen)));
 const image=new Image();
 sheet=image;ready=false;
 controls();
 image.onload=()=>{
  if(image!==sheet)return;
  ready=image.naturalWidth===2880&&image.naturalHeight===2160;
  if(!ready){setStatus('Повреждён файл анимации.',true);return}
  controls();if(canPlay)preview()
 };
 image.onerror=()=>{if(image===sheet)setStatus('Не удалось открыть эту анимацию.',true)};
 image.src='/motion/'+id+'.png'
}
function stop(){
 playSeq++;film.pause()
}
function seek(f){
 if(!canPlay)return;
 const at=clamp(f,0,limit());
 film.currentTime=at/30;draw(at)
}
function preview(){
 if(!canPlay||!ready||rendering)return;
 if(reduced){stop();seek(start+Math.floor(length/2))}
 else play(true)
}
function play(fromStart=false){
 if(!canPlay||rendering)return;
 const seq=++playSeq;
 if(fromStart||clipTime()<start||clipTime()>=start+length-1)seek(start);
 const step=(_,meta)=>{
  if(seq!==playSeq||film.paused)return;
  const frame=meta?Math.round(meta.mediaTime*30):clipTime();
  if(frame>=start+length){
   if(looping)seek(start);
   else{stop();seek(start+length-1);return}
  }else draw(frame);
  requestFrame(step)
 };
 film.play().then(()=>{if(seq===playSeq)requestFrame(step)}).catch(()=>{
  if(seq===playSeq){seek(start+Math.floor(length/2));setStatus('Нажми «Воспроизвести» для просмотра.')}
 })
}
function requestFrame(callback){
 if(film.requestVideoFrameCallback)film.requestVideoFrameCallback(callback);
 else requestAnimationFrame(callback)
}
function toggle(){if(film.paused)play();else stop()}
function playIcon(){
 $('play').setAttribute('aria-label',film.paused?'Воспроизвести':'Пауза');
 $('play').querySelector('path').setAttribute('d',film.paused?'M6 4v16l13-8Z':'M6 4h4v16H6zM14 4h4v16h-4z')
}
function draw(frame){
 if(!version)return;
 frame=clamp(frame,0,limit());
 $('time').textContent=tc(frame);
 $('seek').value=frame;
 $('cursor').style.left=(100*frame/limit())+'%';
 canvas.clearRect(0,0,360,360);
 if(!ready||frame<start||frame>=start+length)return;
 const index=Math.floor(48*(frame-start)/length);
 canvas.drawImage(sheet,index%8*360,Math.floor(index/8)*360,360,360,0,0,360,360)
}
function position(left,top,align=-1){
 x=clamp(even(left),0,1920-size);y=clamp(even(top),0,1080-size);where=align;
 Object.assign(layer.style,{left:100*x/1920+'%',top:100*y/1080+'%',width:100*size/1920+'%',height:100*size/1080+'%'});
 $('align').querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===align)))
}
function align(i){
 const inset=Math.min(48,(1080-size)/2);
 position([inset,960-size/2,1920-size-inset][i%3],[inset,540-size/2,1080-size-inset][Math.floor(i/3)],i)
}
function updateSliders(){
 for(const [id,value] of [['duration',length],['size',size]]){
  const el=$(id);
  el.value=value;
  el.style.setProperty('--value',(100*(value-el.min)/(el.max-el.min))+'%')
 }
 $('pixels').textContent=size+' пкс';
 $('seconds').textContent=(length/30).toLocaleString('ru-RU',{maximumFractionDigits:2})+' с · '+length+' к.';
 if(document.activeElement!==$('start'))$('start').value=tc(start);
 $('range').style.left=100*start/version.frames+'%';
 $('range').style.width=100*length/version.frames+'%';
 $('earlier').disabled=start===0;
 $('later').disabled=start>=version.frames-length;
 $('selection').textContent=catalog.find(t=>t[0]===chosen)[1]+' · '+tc(start)+' – '+tc(start+length-1)
}
function controls(){
 if(!part||!version)return;
 updateSliders();
 if(rendering)return;
 const reason=part.latest!==vid?'Это предыдущая версия. Сначала восстанови её в истории.':
    part.approved?'Для вставки нажми «Вернуть в работу» в правках.':
    part.fork?'Сначала сравни параллельные версии.':
    part.busy||part.jobs.some(j=>j.id)||part.owner?.pending||part.owner?.loading?'Версия обновляется. Повтори после завершения.':'';
 $('insert').disabled=!!reason||!canPlay||!ready;
 const join=part.owner?.held&&!part.owner.mine;
 setStatus(reason||(join?'Подключишься к работе вместе с '+part.owner.name+'. Создастся новая версия.':
 'Перетащи анимацию в кадре. Вставка создаст новую версию.'),!!reason)
}
function changeStart(at){
 if(!canPlay||rendering)return;
 start=clamp(at,0,version.frames-length);
 controls();preview()
}
function defaults(){
 const wanted=Number(query.get('length'))||48, at=Number(query.get('frame'))||0;
 start=clamp(Math.trunc(at),0,version.frames-6);
 length=clamp(Math.trunc(wanted),6,Math.min(180,version.frames-start));
 if(!Number(query.get('length'))&&length<18){
  length=Math.min(18,version.frames);
  start=version.frames-length
 }
 size=420;align(4);controls()
}
function still(){
 stop();seek(start+Math.floor(length*0.46))
}
function pointer(e){
 const b=stage.getBoundingClientRect();
 return [(e.clientX-b.left)*1920/b.width,(e.clientY-b.top)*1080/b.height]
}
function setup(){
 $('categories').onclick=e=>{
  const b=e.target.closest('button');
  if(b)displayCatalog(b.dataset.group)
 };
 $('library').onclick=e=>{
  const b=e.target.closest('button');
  if(b&&version&&!rendering)choose(b.dataset.effect)
 };
 $('loop').onclick=()=>{
  looping=!looping;
  $('loop').setAttribute('aria-pressed',String(looping));
  if(film.paused&&looping)play(true)
 };
 $('play').onclick=toggle;
 $('seek').oninput=e=>{stop();seek(+e.target.value)};
 $('restart').onclick=()=>{if(rendering||!version)return;defaults();preview()};
 $('place').onclick=()=>{
  if(!canPlay||rendering)return;
  const at=clamp(clipTime(),0,version.frames-6);
  length=Math.min(length,version.frames-at);
  changeStart(at)
 };
 $('earlier').onclick=()=>changeStart(start-1);
 $('later').onclick=()=>changeStart(start+1);
 $('start').onkeydown=e=>{if(e.key==='Enter')e.target.blur()};
 $('start').onchange=e=>{
  const m=/^(\d{1,4}):([0-5]\d):([0-2]\d)$/.exec(e.target.value.trim());
  const frame=m?+m[1]*1800+(+m[2])*30+(+m[3]):-1;
  if(frame<0||frame>version.frames-6){
   e.target.value=tc(start);setStatus('Введи время в формате ММ:СС:КК в пределах монтажа.',true);return
  }
  length=Math.min(length,version.frames-frame);changeStart(frame)
 };
 $('duration').oninput=e=>{
  length=+e.target.value;start=Math.min(start,version.frames-length);
  controls();still()
 };
 $('duration').onchange=preview;
 $('size').oninput=e=>{
  const prev=size;
  size=+e.target.value;
  if(where<0)position(x+(prev-size)/2,y+(prev-size)/2);
  else align(where);
  controls();still()
 };
 $('size').onchange=preview;
 directions.forEach((name,i)=>{
  const b=document.createElement('button');b.title=name;b.setAttribute('aria-label',name);
  b.onclick=()=>{if(rendering||!canPlay)return;align(i);preview()};$('align').append(b)
 });
 stage.onpointerdown=e=>{
  if(!canPlay||e.button!==0||rendering)return;
  e.preventDefault();
  const [a,b]=pointer(e),inside=layer.contains(e.target);
  drag={id:e.pointerId,x:inside?a-x:size/2,y:inside?b-y:size/2,resume:!film.paused};
  stage.setPointerCapture(e.pointerId);
  layer.classList.add('dragging');
  layer.focus({preventScroll:true});still();position(a-drag.x,b-drag.y)
 };
 stage.onpointermove=e=>{
  if(!drag||e.pointerId!==drag.id)return;
  const [a,b]=pointer(e);
  position(a-drag.x,b-drag.y)
 };
 stage.onlostpointercapture=()=>{
  layer.classList.remove('dragging');
  if(drag?.resume)preview();drag=null
 };
 layer.onkeydown=e=>{
  if(rendering||!canPlay)return;
  const step=e.shiftKey?30:2,dir={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,-step],ArrowDown:[0,step]}[e.key];
  if(dir){e.preventDefault();position(x+dir[0],y+dir[1]);still()}
 };
 document.addEventListener('keydown',e=>{
  if(e.code==='Space'&&!e.target.matches('input,button')){e.preventDefault();toggle()}
 });
 film.onplay=film.onpause=playIcon;
 film.onseeked=()=>{if(film.paused)draw(clipTime())};
 film.onended=()=>{if(looping)play(true)};
 film.onerror=()=>{canPlay=false;controls();$('loading').hidden=false;$('loading').textContent='Видео недоступно. Проверь носитель и подключение к проекту.'};
 film.onloadeddata=()=>{canPlay=true;$('loading').hidden=true;controls();if(ready)preview()};
 window.addEventListener('pagehide',stop);
 $('insert').onclick=insert
}

function freeze(on){
 rendering=on;
 for(const id of ['library','stage','restart','categories'])$(id).inert=on;
 document.querySelector('.controls').inert=on;
 $('insert').disabled=on
}
function showResult(){
 const payload={action:'showAnimation',project,n,version:jobOutput.id,frame:start};
 const native=window.webkit?.messageHandlers?.mac;
 if(native){native.postMessage(payload);return}
 if(window.opener&&!window.opener.closed){window.opener.postMessage(payload,location.origin);window.close()}
 else location.href=url('/')+'#part='+n
}
async function insert(){
 if(jobOutput){showResult();return}
 if($('insert').disabled||rendering||!ready||!canPlay)return;
 stop();
 const {owner}=part;
 const target=owner&&{n,version:vid,epoch:owner.epoch,root:owner.root,head:owner.head,roster:owner.roster};
 const body={action:'animate',n,version:vid,animation:spec(),target};
 editSeq++;freeze(true);$('insert').textContent='Добавляю…';setStatus('Готовлю новую версию. Можно закрыть это окно.');
 try{
  const res=await fetch(url('/api/action'),{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const reply=await res.json();
  if(!res.ok||!reply.job)throw Error(reply.error||'Не удалось начать вставку.');
  jobId=reply.job
 }catch(e){
  freeze(false);$('insert').textContent='Вставить в монтаж';controls();setStatus(e.message,true)
 }
}
async function poll(){
 if(!part||jobOutput)return;
 const generation=editSeq;
 try{
  const fresh=await state();
  if(generation!==editSeq||!fresh)return;
  part=fresh;
  if(!rendering){controls();return}
  if(!jobId)return;
  const running=part.jobs.find(j=>j.id===jobId);
  if(running){setStatus(running.detail+' Можно закрыть это окно.');return}
  jobOutput=part.versions.find(v=>v.revisionJob===jobId);
  if(jobOutput){
   $('insert').textContent='Открыть '+jobOutput.label;
   $('insert').disabled=false;
   setStatus('Готово к проверке. Исходная версия осталась в истории.');
   return
  }
  freeze(false);jobId=null;
  $('insert').textContent='Вставить в монтаж';controls();
  setStatus(part.error?.detail||'Версия изменилась. Проверь историю фрагмента.',true)
 }catch(e){
  if(generation===editSeq)setStatus('Нет связи с приложением. Проверяю состояние…',true)
 }finally{
  if(!jobOutput)setTimeout(poll,rendering?1200:4500)
 }
}
async function init(){
 setup();displayCatalog();
 try{
  part=await state();
  version=part?.versions.find(v=>v.id===vid);
  if(!version?.v||version.frames<6)throw Error('Для анимации нужен готовый монтаж от 6 кадров.');
  $('part').textContent=part.title;
  $('edition').textContent=version.label;
  $('total').textContent=tc(version.frames);
  $('seek').max=limit();$('duration').max=Math.min(180,version.frames);
  defaults();choose(chosen);
  film.src=url('/media/'+vid+'/film');
  setTimeout(poll,1800)
 }catch(e){
  $('loading').textContent=e.message;freeze(true);setStatus('Открой окно заново из нужной версии.',true)
 }
}
init();
