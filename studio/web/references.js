"use strict";
// Comments keep their recording time, independent of receipt time and the playhead.
const clipGlyph='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m20 11-8.5 8.5a6 6 0 0 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7l-8.5 8.5a2 2 0 0 1-2.9-2.9L14 5.6"/></svg>';
const refTypes='.png,.jpg,.jpeg,.gif,.webp,.heic,.heif,.avif,.mp4,.mov,.m4v,.webm,.mp3,.m4a,.aac,.wav,.ogg,.flac,.pdf';
const refFormat=file=>file.name.split('.').pop().toLowerCase();
const refURL=(r,download=false)=>route('/media/reference/'+r.sha+'.'+refFormat(r)+(download?'?download=1':''));
const sizeLabel=s=>s<1048576?Math.ceil(s/1024)+' КБ':(s/1048576).toFixed(1).replace('.',',')+' МБ';
const refUploads=new Set();
const draftRefs=(key=draftKey())=>JSON.parse(localStorage.getItem(key+'-refs')||'[]');
const refBusy=()=>refUploads.has(draftKey());
function dateTag(stamp,original){
 const d=new Date(stamp);
 if(!stamp||isNaN(d.getTime()))return '';
 const date=d.toLocaleDateString('ru-RU',{day:'numeric',month:'short',...(d.getFullYear()!==new Date().getFullYear()?{year:'numeric'}:{})});
 const time=d.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
 const full=x=>new Date(x).toLocaleString('ru-RU');
 const title=original?'Создано '+full(original)+' · Изменено '+full(stamp):full(stamp);
 return '<time datetime="'+d.toISOString()+'" title="'+esc(title)+'">'+(original?'Изм. ':'')+esc(date+' · '+time)+'</time>'
}
function versionCredit(x){
 if(!x?.v)return '';
 const who=x.by||(!data.cloud&&x.localEdit?'Вы':'');
 const title=x.archive?'Локальный архив':who?'На проверку · <b>'+esc(who)+'</b>':data.cloud?'Автор не указан':'';
 return [title,dateTag(x.stamp)].filter(Boolean).join(' · ')
}
function refButtons(refs=[],editable=false){
 if(!refs.length)return '';
 return '<div class="refChips">'+refs.map((r,i)=>{
  const title=esc(r.name+' · '+sizeLabel(r.size));
  return '<span class="refChip"><button type="button" class="refOpen" data-action="ref" data-ref="'+i+'" title="'+title+'">'+
   '<em>'+esc(refFormat(r).toUpperCase())+'</em><span>'+esc(r.name)+'</span></button>'+
   (editable?'<button class="refRemove" data-remove="'+i+'" aria-label="Открепить '+esc(r.name)+'">'+icon('close')+'</button>':'')+'</span>'
 }).join('')+'</div>'
}
function noteDetails(z,done){
 const by=z.author||data.cloud?.name||'Вы';
 const source=z.whole?'Вся часть':(z.lane==='raw'?'Исходник':'Монтаж')+(z.src!=null?' · '+tc(z.src,true):'');
 return refButtons(z.refs)+'<div class="refBy"><b>'+esc(by)+'</b>'+dateTag(z.edited||z.stamp,z.edited?z.stamp:null)+'</div>'+
  '<div class="meta"><span class="'+z.state+'">'+noteLabel(z,done)+'</span><span>'+esc(source)+'</span></div>'
}
function showReference(r){
 if(!r)return;
 v.pause();
 const win=$('refPreview'),ext=refFormat(r),url=esc(refURL(r));
 const sample=ext==='pdf'?'<p>Сохрани PDF, чтобы открыть его в «Просмотре».</p>':
  ['mp3','m4a','aac','wav','ogg','flac'].includes(ext)?'<audio controls preload="metadata" src="'+url+'"></audio>':
  ['mp4','mov','m4v','webm'].includes(ext)?'<video controls playsinline preload="metadata" src="'+url+'"></video>':
  '<img alt="Референс" src="'+url+'">';
 win.innerHTML='<div class="modalhead"><h2>'+esc(r.name)+'</h2><button class="icon" aria-label="Закрыть">'+icon('close')+'</button></div>'+
  '<div class="refBody">'+sample+'</div><footer><span>'+esc(ext.toUpperCase()+' · '+sizeLabel(r.size))+'</span>'+
  '<a class="secondary" download="'+esc(r.name)+'" href="'+esc(refURL(r,true))+'">Сохранить копию</a></footer>';
 win.querySelector('button').onclick=()=>win.close();
 const media=win.querySelector('video,audio,img');
 if(media)media.onerror=()=>{win.querySelector('.refBody').textContent='Предпросмотр недоступен. Проверь подключение к Диску или сохрани копию.'};
 if(native)win.querySelector('a').onclick=e=>{
  e.preventDefault();native.postMessage({action:'saveReference',project:projectKey,name:r.name,sha:r.sha})
 };
 win.onclick=e=>{if(e.target===win)win.close()};
 win.onclose=()=>{win.querySelector('video,audio')?.pause();win.replaceChildren()};
 win.showModal()
}
async function uploadRefs(files,existing,add){
 let total=existing.reduce((s,f)=>s+f.size,0);
 const unique=new Set(existing.map(r=>r.sha));
 for(const f of files){
  if(unique.size>=8||total+f.size>512*1024*1024)throw Error('До 8 файлов суммарно до 512 МБ на правку.');
  const result=await fetch(route('/api/reference'),{method:'POST',headers:{'X-Pitch-Request':token,
   'Content-Type':'application/octet-stream','X-Reference-Name':encodeURIComponent(f.name)},body:f});
  const item=await result.json();
  if(!result.ok)throw Error(item.error||'Не удалось прикрепить файл.');
  if(!unique.has(item.sha)){unique.add(item.sha);total+=item.size;add(item)}
 }
}
function selectRefs(callback){
 const input=document.createElement('input');
 input.type='file';input.multiple=true;input.accept=refTypes;
 input.onchange=()=>callback([...input.files]);
 input.click()
}
function fileZone(area,receive){
 area.ondragover=e=>{if(!e.dataTransfer.types.includes('Files'))return;e.preventDefault();area.classList.add('refDrag')};
 area.ondragleave=e=>{if(!area.contains(e.relatedTarget))area.classList.remove('refDrag')};
 area.ondrop=e=>{e.preventDefault();area.classList.remove('refDrag');if(e.dataTransfer.files.length)receive([...e.dataTransfer.files])};
 area.onpaste=e=>{if(e.clipboardData?.files.length){e.preventDefault();receive([...e.clipboardData.files])}}
}
function renderDraftRefs(){
 const files=draftRefs();
 $('attached').innerHTML=refButtons(files,true)+(refBusy()?'<small>Копирую на этот Mac…</small>':
   files.length&&data.cloud?'<small>Команда увидит файлы после отправки.</small>':'');
 $('attach').disabled=refBusy()||files.length>=8;
 $('note').placeholder=files.length?'Как использовать референс?':'Что поправить в этом месте?'
}
function storeDraftRefs(key,files){
 if(files.length)localStorage.setItem(key+'-refs',JSON.stringify(files));else localStorage.removeItem(key+'-refs');
 if(key===draftKey()){renderDraftRefs();syncForm();saveDraft()}
}
async function attachFiles(files,key=draftKey()){
 if(refUploads.has(key)||!files.length)return;
 if(key===draftKey()&&anchor==null)setPoint();
 refUploads.add(key);
 if(key===draftKey()){renderDraftRefs();syncForm();saveDraft()}
 try{await uploadRefs(files,draftRefs(key),item=>storeDraftRefs(key,[...draftRefs(key),item]))}
 catch(e){toast(e.message||'Ошибка копирования референса.',5000)}
 finally{refUploads.delete(key);if(key===draftKey()){renderDraftRefs();syncForm();saveDraft()}}
}
$('attach').innerHTML=clipGlyph+'<span>Рефы</span>';
$('attach').onclick=()=>{
 if(!version||version.archive||part.approved||pending||refBusy())return;
 v.pause();if(anchor==null)setPoint();
 const key=draftKey();selectRefs(files=>attachFiles(files,key))
};
$('attached').onclick=e=>{
 const b=e.target.closest('button');
 if(!b)return;
 const list=draftRefs();
 if(b.dataset.remove!=null){list.splice(+b.dataset.remove,1);storeDraftRefs(draftKey(),list)}
 else showReference(list[+b.dataset.ref])
};
fileZone($('compose'),files=>attachFiles(files));
function amendNote(z){
 const attachments=[...(z.refs||[])];
 const target=n;
 let copying=false;
 modal('Правка · '+tc(z.at,true),'<div class="msg"><textarea rows="5" maxlength="6000" id="amended">'+esc(z.text)+'</textarea>'+
  '<div id="amendedRefs"></div><p id="amendError" class="failed" role="status" hidden></p>'+
  '<div class="row"><button id="amendAttach" class="plain attach">'+clipGlyph+'Рефы</button><div class="grow"></div>'+
  '<button class="primary" id="applyEdit">Сохранить</button></div></div>');
 const box=$('amendedRefs'),save=$('applyEdit'),text=$('amended'),attach=$('amendAttach');
 function paint(){
  box.innerHTML=refButtons(attachments,true)+(copying?'<small>Копирую файлы…</small>':'');
  save.disabled=copying||!text.value.trim();
  attach.disabled=copying||attachments.length>=8
 }
 async function receive(files){
  if(copying)return;
  copying=true;paint();
  try{await uploadRefs(files,attachments,item=>attachments.push(item))}
  catch(e){if(box.isConnected)warn('amendError',e.message)}
  finally{copying=false;paint()}
 }
 box.onclick=e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.remove!=null){attachments.splice(+b.dataset.remove,1);paint()}
  else showReference(attachments[+b.dataset.ref])
 };
 fileZone(box.closest('.msg'),receive);attach.onclick=()=>selectRefs(receive);
 text.oninput=paint;text.focus();paint();
 save.onclick=async()=>{
  if(pending||copying||!text.value.trim()||target!==n)return;
  save.disabled=true;
  const ok=await post('amend',{n:target,version:z.version,id:z.id,text:text.value.trim(),refs:attachments},'Замечание обновлено');
  if(!box.isConnected)return;
  if(ok)closeModal();else{warn('amendError',$('toast').textContent);paint()}
 }
}
