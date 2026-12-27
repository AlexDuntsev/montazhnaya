"""One review database and job dispatcher per local project, served by the same loopback server."""
import importlib,types,threading,math,logging,concurrent.futures,traceback
import reviewdb as pitch
import providers,collaboration,batches,ownership,styleguide
from reviewdb import Path,ROOT,DATA,SUPPORT,Conflict,require,enc,load,atomic_json,now,uuid,os,sys,re
HOME=SUPPORT/'Проекты'
HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
CASES={};TICKETS={};LOCK=threading.RLock();STARTED=False
CODE=Path(__file__).resolve().parent
IMPORTS=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='prepare')
FORMATS={'.mkv','.avi','.mov','.mp4','.webm','.mts','.m2ts','.mxf','.m4v','.mpeg','.mpg','.ts','.3gp'}
class Context:
 def __init__(self,key='',start=False):
  self.key=key;self.start=start;self.team=None;self.jobs=None;self.importing=None
  if key:
   require(re.fullmatch('[a-f0-9]{32}',key),'Неверный проект')
   root=HOME/key
   require(root.is_dir()and not root.is_symlink() and (root/'project.json').is_file(),'Проект не найден')
   cfg=load(root/'project.json')
   require(cfg['id']==key and Path(cfg['root'])==root,'Перемещён каталог проекта')
   pkg=types.ModuleType('montage_'+key)
   pkg.__path__=[str(CODE)];pkg.config=cfg
   sys.modules[pkg.__name__]=pkg
   self.db=importlib.import_module(pkg.__name__+'.reviewdb')
   self.worker=importlib.import_module(pkg.__name__+'.workers')
   self.project=importlib.import_module(pkg.__name__+'.project')
   self.db.init()
  else:
   self.db=pitch
   import workers
   self.worker=workers
   import project
   self.project=project
  self.peer=bool((self.db.BOARD or {}).get('peer'))
  if self.start:self.jobs=self.worker.Dispatcher()
 def recover(self):
  collaboration.restore(self)
  if self.jobs and (not self.peer or self.team):self.jobs.recover()
  if self.key and self.start and self.status()['state']=='working':self.resume()
 def status(self):
  if not self.key:return {'state':'ready'}
  fn=self.db.ROOT/'import.json'
  return load(fn) if fn.is_file()else {'state':'working','done':0,'total':len(self.db.BOARD['parts'])}
 def resume(self):
  with LOCK:
   if self.importing and not self.importing.done():return
   if self.status()['state']=='ready':return
   self.project.progress('working',self.status().get('done',0),'Подготовка видео')
   self.importing=IMPORTS.submit(self.project.prepare,self.jobs)
 def snapshot(self):
  d=self.db.snapshot()
  import accent,humor
  if accent.available(self.db):
   import intent
   d['localHumor']=humor.enabled(self.db)
   if intent.local(self.db):d['editorProfile']=dict(model=providers.STUDIO_MODEL,effort=providers.STUDIO_EFFORT)
  if self.team:
   d['cloud']=self.team.status()
   if self.peer:collaboration.peer_status(self.db,d)
   ownership.view(self,d)
  d['guide']=styleguide.snapshot(self,d)
  d['import']=self.status();d['key']=self.key
  out=self.db.DATA/'assembled.json'
  if out.exists():
   receipt=load(out)
   if receipt.get('versions')==[d['parts'][i]['approved']for i in d['order']]and receipt.get('sequence')==d['order'] and Path(receipt['path']).is_file():
    d['final']=dict(frames=receipt['frames'],name=Path(receipt['path']).name)
  return d
 def act(self,body):
  try:
   action=body.get('action')
   if action=='humorAdvisor':
    import accent,humor
    require(accent.available(self.db) and type(body.get('enable')) is bool,'Выбери проект на T9.')
    f=self.db.SUPPORT/'Локальный редактор.json'
    previous=load(f) if f.is_file() and not f.is_symlink() else {}
    if not isinstance(previous,dict) or previous.get('root')!=str(self.db.ROOT):previous={}
    self.db.atomic_json(f,dict(previous,root=str(self.db.ROOT),humor=humor.MODEL if body['enable'] else '',
                               studio=bool(body['enable'] or previous.get('studio') or previous.get('humor')==humor.MODEL)))
    return {'enabled':humor.enabled(self.db)}
   if action in ('animate','restoreVersion','returnToWork','accentPass'):
    import revisions
    return revisions.action(self,body)
   if action=='guide':return styleguide.save(self,body)
   if action=='assignment':
    require(self.team,'Подключите проект к Диску.')
    return ownership.change(self,body)
   if action=='resolve':
    require(self.team,'Подключите проект к Диску.')
    import reconcile
    return reconcile.resolve(self,body)
   if action=='batch':return batches.apply(self,body)
   if action=='dispatch':return batches.dispatch_received(self,body)
   if self.peer:
    require(self.team,'Не удалось подключить общую папку.')
    require(action in ('save','amend','discard','submit','suggest','cancel','provider','retryEdit','recheck') and
            not body.get('approve'),'Выпуск утверждает автор на основном Mac.')
   if action=='suggest':
    require(self.team,'Подключите проект к Диску.')
    if self.peer:
     result=collaboration.queue_batch(self.db,self.team.cfg,body)
    else:
     with self.db.tx(True) as c:
      n=body.get('n')
      p=self.db.get(c,n)
      require(body['version']==p['latest'] and not p['approved'],'Откройте свежую версию.')
      require(c.execute("UPDATE notes SET author=? WHERE n=? AND state='draft' AND author IS NULL",
                        (self.team.cfg['name'],n)).rowcount,'Сначала сохраните замечания.')
      self.db.log(c,n,'sent','Замечания переданы команде.',p['latest'])
     result={}
    self.team.wake.set()
    return result
   if self.team and not self.peer and action=='approve':
    import branches
    branches.check_before_publish(self.team,body.get('n'))
   result=self.db.act(body)
   if self.team and action not in ('save','amend'):self.team.wake.set()
   if result.get('job') and self.jobs:self.jobs.kick()
   return result
  except self.db.Conflict as e:raise Conflict(str(e))from e
def init(start):
 global STARTED
 with LOCK:
  STARTED=start
  if pitch.HAS_PITCH:CASES['']=Context('',start)
  for cfg in HOME.glob('*/project.json'):
   key=cfg.parent.name
   if not re.fullmatch('[a-f0-9]{32}',key):continue
   try:CASES[key]=Context(key,start)
   except Exception:logging.exception('Не удалось открыть проект %s',key)
  for c in CASES.values():c.recover()
def get(key):
 with LOCK:c=CASES.get(key)
 require(c is not None,'Проект не найден')
 return c
def catalog():
 with LOCK:cases=list(CASES.values())
 out=[]
 for c in cases:
  with c.db.tx()as x:
   row=c.db.one(x,'SELECT COUNT(*) AS count,COUNT(approved) AS accepted,MAX(touched) AS stamp FROM parts')
   row['jobs']=x.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]
  out.append(dict(id=c.key,title=c.db.PROJECT,folder=c.db.DESK.name,status=c.status(),**row))
 return {'projects':sorted(out,key=lambda a:-(a['stamp'] or 0))}
def safe(s,l=85):
 return re.sub(r'[\x00-\x1f/\\:]+',' ',str(s)).strip(' .')[:l].strip()
def mpinfo(file):
 import av
 try:
  with av.open(str(file),options={'protocol_whitelist':'file,crypto,data'})as c:
   s=next((v for v in c.streams.video if v.cctx.width>0 and v.cctx.height>0),None)
   if s is None:return
   seconds=float(s.duration*s.time_base) if s.duration else float(c.duration or 0)/av.time_base
   if not math.isfinite(seconds)or not 0.1<=seconds<=86400:return
   return dict(frames=round(seconds*30),width=s.cctx.width,height=s.cctx.height,audio=bool(c.streams.audio))
 except Exception:return
def inspect(paths):
 require(isinstance(paths,list)and 0<len(paths)<=200,'Выберите видео или папку с видео.')
 files=[];seen=set()
 def add(p):
  if p.suffix.lower()not in FORMATS or p.is_symlink()or not p.is_file():return
  p=p.resolve()
  if p not in seen:seen.add(p);files.append(p)
  require(len(files)<=200,'Выберите до 200 исходников за один раз.')
 for path in paths:
  require(isinstance(path,str)and Path(path).is_absolute(),'Неверный путь к исходнику')
  p=Path(path)
  if p.is_file():add(p)
  elif p.is_dir():
   for d,dirs,names in os.walk(p):
    dirs[:]=sorted(x for x in dirs if not x.startswith('.')and not x.endswith(('.app','.bundle','.photoslibrary')))
    for name in sorted(names,key=lambda x:[int(z)if i%2 else z.casefold() for i,z in enumerate(re.split('(\\d+)',x))]):
     if not name.startswith('.'):add(Path(d)/name)
 items=[];bad=[]
 for p in files:
  info=mpinfo(p)
  if not info:bad.append(p.name);continue
  t=p.stat();token=uuid.uuid4().hex;item=dict(token=token,name=p.name,tag=f'{t.st_dev}/{t.st_ino}',**info)
  with LOCK:TICKETS[token]=(dict(item,path=str(p),stamp=t.st_mtime_ns,size=t.st_size),now())
  items.append(item)
 with LOCK:
  for k in list(TICKETS):
   if now()-TICKETS[k][1]>86400000:del TICKETS[k]
 require(items,'Не нашёл читаемых видео в выбранных файлах.')
 return {'items':items,'rejected':bad}
def create(body):
 provider=body.get('provider','codex')
 require(isinstance(provider,str) and provider in providers.NAMES,'Выберите провайдера.')
 title=safe(body.get('title',''),54);brief=str(body.get('brief','')).strip()
 require(title and len(brief)<=4000,'Проверьте название и описание проекта.')
 key=uuid.uuid4().hex;root=HOME/key
 items=body.get('items');require(isinstance(items,list)and 0<len(items)<=200,'Нужен хотя бы один ролик.')
 parts=[];assets=[];already=set()
 for it in items:
  require(isinstance(it,dict),'Неверная запись')
  with LOCK:file=TICKETS.get(it.get('token'),[None])[0]
  require(file is not None,'Снова выберите ролики для импорта.')
  p=Path(file['path'])
  require(p.is_file()and p.stat().st_size==file['size'] and p.stat().st_mtime_ns==file['stamp'],'Исходник изменился. Выберите его заново.')
  require(file['tag']not in already,'Уберите повторяющиеся исходники.')
  already.add(file['tag'])
  cuts=it.get('cuts',[])
  require(isinstance(cuts,list)and len(cuts)<=499 and all(type(t)==int and 0<t<file['frames']for t in cuts)and sorted(set(cuts))==cuts,'Точки разреза нужно задать по порядку внутри ролика.')
  bounds=[0]+cuts+[file['frames']];base=safe(it.get('title')or p.stem,64)or 'Видео'
  require(not cuts or min(b-a for a,b in zip(bounds,bounds[1:]))>=10,'Слишком короткий отрезок между разрезами.')
  for j,(a,b)in enumerate(zip(bounds,bounds[1:])):
   parts.append(dict(title=base+(f' · {j+1}'if cuts else ''),asset=len(assets),start=a,stop=b))
  assets.append({k:v for k,v in file.items()if k not in ('token','tag')})
 require(0<len(parts)<=500,'В проект можно добавить от 1 до 500 фрагментов.')
 out=Path(os.environ.get('PITCH_PROJECTS_DIR',Path.home()/'Desktop/Монтажная'))/title
 out.parent.mkdir(exist_ok=True,parents=True)
 try:out.mkdir(mode=0o700)
 except FileExistsError:
  out=out.with_name(title+' · '+key[:6]);out.mkdir(mode=0o700)
 root.mkdir(mode=0o700)
 cfg=dict(id=key,title=title,brief=brief,provider=provider,root=str(root),desk=str(out),created=now(),assets=assets,parts=parts,editFirst=body.get('editFirst') is True)
 atomic_json(root/'project.json',cfg)
 with LOCK:
  ctx=Context(key,STARTED);CASES[key]=ctx
 ctx.resume()
 return {'id':key,'count':len(parts)}
def action(body):
 a=body.get('action')
 if a in ('cloudStatus','cloudLogin','cloudChallenge','cloudJoin','cloudHost','cloudSync'):
  return collaboration.action(sys.modules[__name__],body)
 if a=='providerLogin':
  key=body.get('provider')
  require(type(key)is str and key in providers.NAMES and providers.begin_login(key),'Установите выбранный клиент и повторите.')
  return {'status':'started'}
 if a=='providers':return {'providers':providers.status()}
 if a=='inspect':return inspect(body.get('paths'))
 if a=='create':return create(body)
 if a=='retry':
  c=get(body.get('key'));require(c.key and c.status()['state']=='error','Нет прерванного импорта.')
  c.resume();return {'id':c.key}
 raise Conflict('Неизвестный запрос к проектам')
