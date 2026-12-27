"use strict";

// Only annotate the fresh UI snapshot. Shared edition numbers and media names
// must stay unchanged when two cuts have the same number.
function distinguishVersions(parts){
 for(const p of parts){
  const groups=new Map();
  for(const x of p.versions||[]){
   if(!groups.has(x.label))groups.set(x.label,[]);
   groups.get(x.label).push(x);
  }
  for(const [label,rows] of groups){
   if(rows.length<2)continue;
   const times=rows.map(x=>new Date(x.stamp).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}));
   rows.forEach((x,i)=>{
    const time=times[i];
    const suffix=times.indexOf(time)===times.lastIndexOf(time)?time:time+' №'+x.id;
    x.label=label+' · '+suffix;
   });
  }
 }
}

function historyActions() {
 const old=version.id!==part.latest;
 const lock=part.busy||part.jobs.some(j=>j.id)||part.fork||part.owner?.loading||part.owner?.pending;
 const alternatives=part.versions.filter(x=>x.v&&x.id!==part.latest);
 $('history').innerHTML=part.versions.map(x=>{
  const selected=x.id===version.id, current=x.id===part.latest;
  const name=esc(x.label)+(x.archive?' · локальный архив':'')+(x.by?' · '+esc(x.by):'')+(x.merged?' · слияние':'')+(current?' · текущая':'');
  const desc=esc(prose(x.summary).slice(0,120));
  return '<section><button class="'+(selected?'sel':'')+'" data-vid="'+x.id+'"><span>'+name+
   '<small>'+esc(timeStr(x.stamp))+' · '+tc(x.frames)+'</small>'+(desc?'<small>'+desc+'</small>':'')+
   '</span>'+(selected?icon('check'):'')+'</button>'+
   (x.v&&!current?'<button class="restoreLink" data-restore="'+x.id+'" '+(lock?'disabled':'')+'>'+
    icon('undo')+'Восстановить '+esc(x.label)+'</button>':'')+'</section>'
 }).join('');
 $('history').onclick=e=>{
  const choice=e.target.closest('button');
  if(choice?.dataset.vid)openPart(n,+choice.dataset.vid);
  else if(choice?.dataset.restore)restoreVersion(+choice.dataset.restore)
 };
 $('version').title='История версий'+(alternatives.length?' и откат':'');
 $('oldver').hidden=!old;
 $('oldver').innerHTML='<button id="latest">К текущей · '+esc(lastV(part)?.label)+' '+icon('right')+'</button>'+
  (old&&version.v?'<button class="restoreLink" '+(lock?'disabled':'')+'>'+icon('undo')+'Восстановить '+esc(version.label)+'</button>':'');
 $('latest').onclick=()=>openPart(n);
 const back=$('oldver').querySelector('.restoreLink');
 if(back)back.onclick=()=>restoreVersion(version.id);
 $('animations').hidden=!version.v;
}

function returnActions(){
 const restoring=part.jobs.find(j=>j.revision==='restoreVersion');
 if(restoring)return '<p class="approved-info">'+icon('busy')+'Готовлю копию для проверки</p><p>До завершения сохранится утверждение '+esc(lastV(part)?.label)+'.</p>'+
  (restoring.state==='queued'?'<button class="linkbtn" id="cancelJob">'+icon('undo')+'Отменить восстановление</button>':'');
 const options=part.versions.filter(x=>x.v&&x.id!==part.latest);
 const lock=part.busy||part.jobs.some(j=>j.id&&j.state==='running');
 const desc=part.approved===version.id?'Утверждено · '+esc(version.label):'Утверждена '+esc(lastV(part)?.label);
 return '<p class="approved-info">'+icon('ok')+desc+'</p>'+
    '<button id="reopen" class="secondary returnWork" '+(lock?'disabled':'')+'>'+icon('undo')+'Вернуть в работу</button>'+
    (!latest()&&version.v?'<button class="linkbtn" id="restoreHere" '+(lock?'disabled':'')+'>'+icon('undo')+'Восстановить '+esc(version.label)+'</button>':
      options.length?'<button class="linkbtn" id="rollback">'+icon('stack')+'Откатить к другой версии…</button>':'')
}

function rollbackMenu(){
 const choices=part.versions.filter(x=>x.v&&x.id!==part.latest);
 const p=part;
 v.pause();
 modal('Откатить к другой версии','<div class="msg"><p>'+esc(part.title)+' · сейчас '+esc(lastV(part).label)+
  '</p><p>Выбери монтаж для просмотра. Восстановление создаст новую версию. Все комментарии останутся при своих версиях.</p></div>'+
  '<div class="dlglist rollbackChoices">'+choices.map(x=>'<button class="itemlink" data-old="'+x.id+'">'+
   '<img src="'+esc(route('/media/'+x.id+'/poster'))+'" alt=""><span><b>'+esc(x.label)+' · '+tc(x.frames)+'</b>'+
   '<small>'+(x.archive?'Локальный архив · ':'')+esc(x.by?x.by+' · ':'')+esc(timeStr(x.stamp))+'</small></span>'+icon('right')+'</button>').join('')+'</div>');
 document.querySelectorAll('[data-old]').forEach(b=>b.onclick=()=>openPart(p.n,+b.dataset.old))
}

function reopen(){
 const p=part, target={n:p.n,version:p.latest};
 v.pause();
 confirmAction('Вернуть в работу?', '<p><b>'+esc(p.title)+' · '+esc(lastV(p).label)+'</b></p>'+
  '<p>Утверждение снимется. Можно будет оставить правки и продолжить монтаж. Файлы и история сохранятся. Для выпуска понадобится новое утверждение.</p>',
  'Вернуть в работу',async()=>{
   if(await post('returnToWork',target,'Часть снова в работе')&&n===p.n){
    if(!latest())openPart(p.n);
    setTab(false)
   }
  })
}

function restoreVersion(vid){
 const p=part, source=p.versions.find(x=>x.id===vid);
 if(!source?.v||p.latest===vid)return;
 menus();v.pause();
 const body={n:p.n,version:p.latest,approved:p.approved,source:vid,target:p.owner?assignmentTarget(p):undefined};
 const extra=p.approved?'Утверждение снимется, когда новая копия будет готова. Для выпуска понадобится новое согласование.':
  p.owner?.held&&!p.owner.mine?'Ты подключишься к работе вместе с '+esc(p.owner.name)+'.':'';
 const title='Восстановить '+source.label+'?';
 confirmAction(title,'<div class="restoreCard"><img src="'+esc(route('/media/'+vid+'/poster'))+'" alt="">'+
   '<div><b>'+esc(p.title)+' · '+esc(source.label)+'</b><small>'+tc(source.frames)+' · '+esc(timeStr(source.stamp))+'</small></div></div>'+
   '<p>Копия этого монтажа станет новой версией на проверке. Текущая '+esc(lastV(p).label)+
   ' и все правки сохранятся в истории.</p>'+(extra?'<p>'+extra+'</p>':''),
   'Восстановить '+source.label,async()=>{
    if(await post('restoreVersion',body,'Восстанавливаю '+source.label+' в новой версии')&&n===p.n)setTab(true)
   })
}

function openAnimations(){
 if(!version?.v)return;
 v.pause();
 let at=frame();
 if(raw()){
  const span=rawSpan(at);
  if(span?.[2]==null){toast('Этого момента нет в монтаже. Выбери кадр на вкладке «Монтаж».');return}
  at=span[2]+at+version.source-span[0]
 }
 const length=!raw()&&end!=null&&anchor!=null?end-anchor:0;
 const settings={project:projectKey,n,version:version.id,frame:length?anchor:at,length};
 if(native){native.postMessage({action:'animations',...settings});return}
 const href='/animations.html?'+new URLSearchParams(settings);
 const pop=window.open(href,'motion-'+scope,'popup,width=1210,height=790');
 if(pop)pop.focus();
 else modal('Анимации','<div class="msg"><p>Браузер заблокировал отдельное окно.</p>'+
  '<a class="restoreLink" href="'+esc(href)+'" target="_blank" rel="noopener">Открыть библиотеку в новой вкладке</a></div>')
}
$('animations').onclick=openAnimations;
async function showAnimation(message){
 if(message.project!==projectKey||!Number.isInteger(message.n)||!Number.isInteger(message.frame))return;
 await refresh(true);
 const p=data?.parts?.[message.n];
 if(p?.versions.some(v=>v.id===message.version&&v.revisionJob))openPart(message.n,message.version,'film',message.frame)
}
window.addEventListener('message',e=>{
 if(e.origin===location.origin&&e.data?.action==='showAnimation')showAnimation(e.data)
});
