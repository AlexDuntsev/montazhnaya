"""Локальная монтажная. Все события атомарны, версии и разметка закреплены за конкретным медиа."""
from pathlib import Path
import providers
import contextlib,sqlite3,json,os,uuid,time,re,hashlib,subprocess,shutil,tempfile,sys
INSTALL=Path(os.environ.get('PITCH_HOME',Path(__file__).resolve().parents[2])).resolve()
BOARD=getattr(sys.modules.get(__package__),'config',None)
GENERIC=bool(BOARD)
ROOT=Path(BOARD['root'])if GENERIC else INSTALL
PROJECT=BOARD['title'] if GENERIC else 'Питч вслепую'
SUPPORT=Path(os.environ.get('PITCH_SUPPORT',Path.home()/'Library/Application Support/Монтажная')).resolve()
Z=ROOT/'.work/long/rhythm/zoomcut'
HAS_PITCH=not GENERIC and (Z/'partnames.json').is_file()
DATA=ROOT/'Review' if GENERIC else Path(os.environ.get('PITCH_REVIEW_DATA',ROOT/'.work/review' if HAS_PITCH else SUPPORT/'Каталог')).resolve()
DESK=Path(BOARD['desk']) if GENERIC else Path(os.environ.get('PITCH_DESKTOP',Path.home()/'Desktop/Питч вслепую')).resolve()
if HAS_PITCH and ROOT.parent.parent==Path('/Volumes/T9') and 'PITCH_DESKTOP' not in os.environ:DESK=ROOT/'Просмотр'
BIN=Path(os.environ.get('PITCH_BIN',INSTALL/'.work/env/bin'))
MEDIA=DATA/'media'
for folder in (DATA,MEDIA,DATA/'jobs',DATA/'thumbs',DATA/'receipts'):folder.mkdir(mode=0o700,parents=True,exist_ok=True)
DB=DATA/'review.sqlite3'
def load(path):return json.loads(Path(path).read_text('utf-8'))
def enc(data):return json.dumps(data,ensure_ascii=False,separators=(',',':'))
def atomic_json(path,data):
 tmp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
 tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2));tmp.replace(path)
def sha(f):
 with Path(f).open('rb') as r:return hashlib.file_digest(r,'sha256').hexdigest()
def clone(source,dest,allow=False):
 source=Path(source);dest=Path(dest);dest.parent.mkdir(exist_ok=True,parents=True)
 if dest.exists() and sha(dest)==sha(source):return
 if dest.exists() and not allow:raise ValueError('Файл с этим именем уже существует')
 if dest.is_symlink():raise ValueError('Некорректный путь')
 with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.media-') as w:
  tmp=Path(w)/dest.name
  if subprocess.run(['/bin/cp','-c',str(source),str(tmp)],stderr=subprocess.DEVNULL).returncode:shutil.copy2(source,tmp)
  if sha(tmp)!=sha(source):raise IOError('Не удалось проверить копию')
  tmp.replace(dest)
def now():return time.time_ns()//1000000
def tc(f):return f'{f//1800:02}:{f//30%60:02}:{f%30:02}'
def sequence():
 if GENERIC:
  parts=list(range(len(BOARD['parts'])))
  order=BOARD.get('teamOrder',parts)
  if sorted(order)!=parts:raise ValueError('Некорректный порядок частей проекта')
  return list(order)
 parts=list(range(18))
 path=ROOT/'edit/episode/order.json'
 items=load(path)['sequence']if path.is_file()else[0,*range(9,17),*range(1,9),17]
 if sorted(items)!=parts or items[0]!=0 or items[-1]!=17:raise ValueError('Некорректный порядок выпуска')
 return items
def titles():
 if not GENERIC:return load(Z/'partnames.json')
 offset=int(BOARD.get('teamGeneric',True))
 numbers={n:i+offset for i,n in enumerate(sequence())}
 def safe(name):
  title=re.sub(r'[\x00-\x1f/\\:]+',' ',name).strip(' .') or 'Фрагмент'
  return title.encode()[:190].decode(errors='ignore')
 return [f"{numbers[n]:02} — "+safe(p['title']) for n,p in enumerate(BOARD['parts'])]
def short(n):return titles()[n].replace(' Преза —',' —')
def title(n):return BOARD['parts'][n]['title'] if GENERIC else short(n).split(' — ')[-1] if n not in (0,17)else short(n)[3:]
class Conflict(Exception):pass
def require(flag,message):
 if not flag:raise Conflict(message)
def db(*,create=False):
 # Only initialization can create a store. Losing an external drive between
 # requests must never leave a new, empty database at the old mount point.
 c=sqlite3.connect(DB.as_uri()+('?mode=rwc' if create else '?mode=rw'),uri=True,timeout=12,isolation_level=None)
 c.row_factory=sqlite3.Row
 c.execute('PRAGMA foreign_keys=ON')
 c.execute('PRAGMA busy_timeout=12000')
 return c
@contextlib.contextmanager
def tx(write=False):
 c=db()
 try:
  c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
  yield c
  c.commit()
 except Exception:c.rollback();raise
 finally:c.close()
def init():
 if not GENERIC and not HAS_PITCH:return
 with contextlib.closing(db(create=True))as c:
  c.execute('PRAGMA journal_mode=WAL')
  c.executescript("""
  CREATE TABLE IF NOT EXISTS parts(
   n INTEGER PRIMARY KEY CHECK(n>=0 AND n<=499),title TEXT NOT NULL, latest INTEGER, approved INTEGER,
   session TEXT, stage TEXT NOT NULL DEFAULT '', busy INTEGER NOT NULL DEFAULT 0, touched INTEGER NOT NULL DEFAULT 0,
   drive TEXT DEFAULT '', uploaded INTEGER);
  CREATE TABLE IF NOT EXISTS versions(
   id INTEGER PRIMARY KEY, n INTEGER NOT NULL REFERENCES parts(n),v INTEGER NOT NULL,label TEXT NOT NULL,
   path TEXT NOT NULL,first INTEGER NOT NULL,frames INTEGER NOT NULL,raw TEXT,raw_start INTEGER,raw_frames INTEGER,
   source INTEGER,spans TEXT,summary TEXT,sha TEXT,poster TEXT,stamp INTEGER NOT NULL, UNIQUE(n,v));
  CREATE TABLE IF NOT EXISTS jobs(
   id INTEGER PRIMARY KEY,n INTEGER NOT NULL REFERENCES parts(n),version INTEGER NOT NULL REFERENCES versions(id),
   state TEXT NOT NULL,kind TEXT NOT NULL,approve INTEGER DEFAULT 0,detail TEXT,stamp INTEGER,started INTEGER,ended INTEGER,output INTEGER,attempt INTEGER DEFAULT 0);
  CREATE TABLE IF NOT EXISTS revision_jobs(
   job INTEGER PRIMARY KEY REFERENCES jobs(id),kind TEXT NOT NULL,spec TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS notes(
   id INTEGER PRIMARY KEY,n INTEGER NOT NULL REFERENCES parts(n),version INTEGER NOT NULL REFERENCES versions(id),
   lane TEXT NOT NULL,at INTEGER NOT NULL,until INTEGER,src INTEGER,text TEXT NOT NULL,stamp INTEGER NOT NULL,
   state TEXT DEFAULT 'draft',job INTEGER REFERENCES jobs(id),resolved INTEGER,nonce TEXT UNIQUE);
  CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,n INTEGER REFERENCES parts(n),type TEXT,body TEXT,stamp INTEGER,version INTEGER);
  CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY);
  CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS guide_changes(
   rev TEXT PRIMARY KEY, entry TEXT NOT NULL, meta TEXT NOT NULL, jpeg BLOB, remote TEXT NOT NULL DEFAULT '');
  CREATE TABLE IF NOT EXISTS guide_runs(job INTEGER PRIMARY KEY, stamp TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS reference_files(sha TEXT,name TEXT,size INTEGER,PRIMARY KEY(sha,name));
  CREATE TABLE IF NOT EXISTS sessions(
   n INTEGER NOT NULL REFERENCES parts(n),provider TEXT NOT NULL,sid TEXT NOT NULL,
   PRIMARY KEY(n,provider),UNIQUE(provider,sid));
  CREATE INDEX IF NOT EXISTS ix_notes ON notes(n,version);
  CREATE INDEX IF NOT EXISTS ix_jobs ON jobs(state,n);
  CREATE INDEX IF NOT EXISTS ix_log ON events(n,id);
  CREATE UNIQUE INDEX IF NOT EXISTS ix_running ON jobs(n) WHERE state='running';
  """)
 with tx(True)as c:
  def migrate(table,field,kind):
   if field not in {x[1] for x in c.execute('PRAGMA table_info('+table+')')}:
    c.execute('ALTER TABLE '+table+' ADD COLUMN '+field+' '+kind)
  migrate('jobs','provider',"TEXT NOT NULL DEFAULT 'codex'")
  migrate('jobs','submitter','TEXT')
  migrate('versions','submitted_by','TEXT')
  migrate('versions','publisher_stamp','INTEGER')
  migrate('versions','local_archive','INTEGER NOT NULL DEFAULT 0')
  migrate('parts','provider','TEXT')
  migrate('notes','author','TEXT')
  migrate('notes','edited','INTEGER')
  migrate('notes','refs',"TEXT NOT NULL DEFAULT '[]'")
  migrate('notes','refs_local','INTEGER NOT NULL DEFAULT 0')
  migrate('notes','whole','INTEGER NOT NULL DEFAULT 0')
  migrate('parts','cover','TEXT')
  c.execute("INSERT OR IGNORE INTO preferences VALUES('provider',?)",((BOARD or {}).get('provider','codex'),))
  c.execute("INSERT OR IGNORE INTO sessions(n,provider,sid) SELECT n,'codex',session FROM parts WHERE session IS NOT NULL AND session!=''")
  for i in sequence():c.execute('INSERT OR IGNORE INTO parts(n,title,touched) VALUES(?,?,?)',(i,title(i),now()))
def log(c,n,kind,body,vid=None):
 c.execute('INSERT INTO events(n,type,body,stamp,version) VALUES(?,?,?,?,?)',(n,kind,body,now(),vid))
 if n is not None:c.execute('UPDATE parts SET touched=? WHERE n=?',(now(),n))
def select(c,query,args=()):return [dict(x)for x in c.execute(query,args)]
def one(c,q,args=()):
 x=c.execute(q,args).fetchone();return dict(x)if x else None
def get(c,n):
 p=one(c,'SELECT * FROM parts WHERE n=?',(n,));require(p,'Нет такого фрагмента');return p
def version(c,n,vid):
 v=one(c,'SELECT * FROM versions WHERE id=? AND n=?',(vid,n));require(v,'Нет такой версии');return v
def mark(n,body,busy=True):
 with tx(True)as c:
  get(c,n)
  c.execute('UPDATE parts SET stage=?,busy=? WHERE n=?',(body,int(busy),n))
  log(c,n,'work' if busy else 'info',body)
def paired_intro():
 return not GENERIC or not BOARD.get('teamGeneric',True)
def source_for(v,lane,at,c=None):
 if lane=='raw':return (v['source'] or 0)+at
 spans=json.loads(v['spans']or'[]')
 if c is not None and v['n']==0 and paired_intro():
  spans=branches.intro_maps(c).get(v['id'],spans)
 for l,r,x,tag in spans:
  if x is not None and x<=at<x+(r-l):return l+at-x
 return None
def probe(path):
 import av
 with av.open(str(path),options={'protocol_whitelist':'file'})as f:
  s=f.streams.video[0];a=f.streams.audio[0]
  require(s.frames>0 and s.average_rate==30,'Нужен ролик с частотой 30 кадров/с')
  require(abs(float(a.duration*a.time_base)-s.frames/30)<.065,'Длины звука и видео расходятся')
  return s.frames,s.cctx.width,s.cctx.height
def poster(path,at,dest):
 r=subprocess.run([BIN/'ffmpeg','-nostdin','-v','error','-y','-threads','2','-ss',str(at/30),'-protocol_whitelist','file','-i',path,'-frames:v','1','-vf','scale=416:234:force_original_aspect_ratio=decrease,pad=416:234:(ow-iw)/2:(oh-ih)/2','-q:v','3',dest])
 require(r.returncode==0 and dest.exists(),'Не удалось прочитать кадр')
import branches
def register(n,v,label,file,summary,raw=None,chapter=None,approved=False,drive='',first=0,frames=None,move_latest=True,thumb=36,job=None,transfer=None,portable_plan=None,direct=False,checked=None):
 import ownership
 base=MEDIA/f'{n:02}'/f'v{v:03}'
 if transfer is not None:
  with tx() as c:
   require(not one(c,'SELECT id FROM versions WHERE n=? AND v=?',(n,v)),'Эта версия уже зарегистрирована.')
  # An interrupted transfer may resume with the exact same bytes. Never replace local files.
  for src,dst in [(file,base/'film.mp4'),(raw,base/'review.mp4')]:
   if dst.exists() or dst.is_symlink():
    require(src and dst.is_file() and not dst.is_symlink() and sha(dst)==sha(src),'Номер версии уже занят локальным файлом.')
 base.mkdir(parents=True,exist_ok=True)
 file=Path(file);source=None;spans=[];rs=rf=0
 length,w,h=probe(file)
 if frames is None:frames=length-first
 require(first>=0 and frames>0 and first+frames<=length,'Неверная граница ролика')
 if v>0:require((w,h)==(1920,1080)and first==0 and length==frames,'Чистовой файл должен содержать один монтаж')
 digest=sha(file) if v else None
 if v>0:
  clone(file,base/'film.mp4');file=base/'film.mp4'
 if raw:
  raw=Path(raw);rf,_,_=probe(raw)
  if chapter:
   rs=chapter['a'];source=chapter['src'];spans=chapter['spans']
   require(rf==chapter['b'],'Карта и видео разных версий')
   rf-=rs
  clone(raw,base/'review.mp4');raw=base/'review.mp4'
  if chapter and portable_plan is not None:
   if chapter.get('slides'):atomic_json(base/'slide.json',{'layout':'slide02'})
  elif chapter and not GENERIC:
   plat=part_paths(n,v)[0]/'plate.json'
   if plat.is_file() and load(plat).get('layout')=='slide02':atomic_json(base/'slide.json',load(plat))
 if portable_plan is not None:
  atomic_json(base/'portable.json',dict(plan=portable_plan,source=source))
 img=base/'poster.jpg';poster(file,first+min(thumb,frames-1),img)
 with tx(True) as c:
  p=get(c,n)
  prev=one(c,'SELECT * FROM versions WHERE n=? AND v=?',(n,v))
  if prev:
   require(digest==prev['sha'],'Нельзя подменять согласованную версию')
   return prev['id']
  vid=c.execute('INSERT INTO versions(n,v,label,path,first,frames,raw,raw_start,raw_frames,source,spans,summary,sha,poster,stamp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(n,v,label,str(file),first,frames,str(raw)if raw else None,rs,rf,source,enc(spans),summary,digest,str(img),now())).lastrowid
  if job:
   c.execute("UPDATE versions SET submitted_by=(SELECT submitter FROM jobs WHERE id=? AND n=?) WHERE id=?",(job,n,vid))
  elif transfer:
   import collaboration
   c.execute("UPDATE versions SET submitted_by=?,stamp=? WHERE id=?",(collaboration.author(transfer['user']),collaboration.valid_int(transfer['version']['stamp'],10**16),vid))
  if move_latest:
   if job:
    j=one(c,"SELECT * FROM jobs WHERE id=? AND n=? AND state='running'",(job,n))
    require(j,'Сессия была остановлена. Монтаж сохранён отдельно.')
    if checked is not None:
     import intent
     intent.verify_commit(c,j,checked,digest,portable_plan)
    if j['kind']=='restore':
     import revisions
     revisions.commit_restore(sys.modules[__name__],c,j,p)
     p=get(c,n)
    if ownership.identity(c) and branches.pinned(c,job):
     raised=branches.capture(sys.modules[__name__],c,j,vid,portable_plan,(chapter or {}).get('slides'),direct)
     c.execute("UPDATE notes SET state='done',resolved=? WHERE job=?",(vid,job))
     c.execute("UPDATE jobs SET output=? WHERE id=?",(vid,job))
     if not raised:return vid
    else:
     ownership.guard(c,n)
     require(j['version']==p['latest'],'Базовая версия изменилась. Результат сохранён отдельно.')
   require(not p['approved'] or approved,'Сначала верните фрагмент на доработку')
   require(not p['latest'] or version(c,n,p['latest'])['v']<v,'Номер новой версии должен быть больше прежнего')
   if transfer is not None:
    ownership.record_cut(sys.modules[__name__],c,transfer,vid,p['latest'])
   elif portable_plan is not None and job and not (ownership.identity(c) and branches.pinned(c,job)):
    ownership.queue_cut(c,job,vid,p['latest'],portable_plan,(chapter or {}).get('slides',False))
   c.execute("UPDATE parts SET latest=?,approved=?,busy=0,stage='',drive=?,uploaded=? WHERE n=?",(vid,vid if approved else None,drive,vid if drive else None,n))
   if job:
    c.execute("UPDATE notes SET state='done',resolved=? WHERE job=?",(vid,job))
    c.execute("UPDATE jobs SET output=? WHERE id=?",(vid,job))
   if transfer is not None:branches.follow_handover(sys.modules[__name__],c,n)
   log(c,n,'approved' if approved else ('version' if v else 'draft'),summary,vid)
  return vid
def default_provider(c):
 return c.execute("SELECT value FROM preferences WHERE key='provider'").fetchone()[0]
def choose_provider(body):
 key=body.get('provider');n=body.get('n')
 require(isinstance(key,str)and(key in providers.NAMES or key=='' and type(n)==int),'Выберите провайдера.')
 with tx(True)as c:
  if n is None:
   c.execute("UPDATE preferences SET value=? WHERE key='provider'",(key,))
   if body.get('reset') is True:c.execute('UPDATE parts SET provider=NULL')
  else:
   require(type(n)==int,'Неверный номер фрагмента')
   get(c,n);c.execute('UPDATE parts SET provider=? WHERE n=?',(key or None,n))
 return {}
def export_job(c,n,vid,kind='edit',approve=False):
 import ownership
 if kind in ('edit','resolve'):ownership.guard(c,n)
 provider=(get(c,n)['provider'] or default_provider(c)) if kind in ('edit','resolve') else 'codex' if kind=='publish'else 'local'
 job=c.execute("INSERT INTO jobs(n,version,state,kind,approve,detail,stamp,provider) VALUES(?,?,'queued',?,?,?,?,?)",(n,vid,kind,int(approve),'Ожидает свободную сессию',now(),provider)).lastrowid
 if kind in ('edit','resolve','restore'):
  c.execute("UPDATE jobs SET submitter=(SELECT value FROM preferences WHERE key='actor') WHERE id=?",(job,))
 if kind=='edit' and ownership.identity(c):branches.bind(c,job,n)
 return job
def finish_job(c,jid,ok,body):
 job=one(c,'SELECT * FROM jobs WHERE id=?',(jid,));require(job and job['state']=='running','Задача уже остановлена')
 c.execute('UPDATE jobs SET state=?,detail=?,ended=? WHERE id=?',('done' if ok else 'failed',body,now(),jid))
 if not ok:c.execute("UPDATE notes SET state='draft',job=NULL WHERE job=? AND state='sent'",(jid,))
 log(c,job['n'],'info' if ok else 'error',body,job['output'] or job['version'])
def approve(c,n,vid):
 import ownership
 ownership.approval(c,n)
 p=get(c,n);require(p['latest']==vid and not p['approved'],'Утвердить можно только текущую версию')
 v=version(c,n,vid);require(v['v']>0 and v['sha'],'Это предварительная сборка')
 require(not p['busy'],'Дождитесь готовности текущей версии')
 require(not one(c,"SELECT id FROM notes WHERE n=? AND state IN ('draft','sent')",(n,)),'Есть открытые правки. Сначала отправьте или снимите их.')
 require(not one(c,"SELECT id FROM jobs WHERE n=? AND state IN ('running','queued')",(n,)),'По фрагменту ещё идёт работа')
 require(Path(v['path']).exists()and sha(v['path'])==v['sha'],'Не удалось проверить файлы')
 if ownership.identity(c):
  c.execute("UPDATE seats SET epoch=epoch+1,holder='',who='',stage='',engine='',info='' WHERE n=? AND holder!=''",(n,))
 c.execute("UPDATE parts SET approved=?,stage='' WHERE n=?",(vid,n))
 if ownership.identity(c):branches.reset(c,n)
 log(c,n,'approved','Утверждена версия '+v['label'],vid)
 return export_job(c,n,vid,'release')
def safe_text(q):
 s=str(q or '').strip()
 require(0<len(s)<=6000,'Напишите замечание до 6000 знаков')
 return s
def act(body):
 import references
 n=body.get('n');vid=body.get('version');a=body.get('action')
 if a=='provider':return choose_provider(body)
 require(type(n)==int and type(vid)==int,'Неверный номер фрагмента или версии')
 with tx(True)as c:
  p=get(c,n);v=version(c,n,vid)
  if a=='save':
   nonce=body.get('nonce')
   require(isinstance(nonce,str)and re.fullmatch('[a-zA-Z0-9-]{8,90}',nonce),'Некорректный запрос')
   if one(c,'SELECT id FROM notes WHERE nonce=?',(nonce,)):return {}
   require(not v['local_archive'],'Сначала восстанови архивный монтаж как новую версию.')
   require(not p['approved'],'Для правок верните фрагмент в работу')
   lane=body.get('lane');at=body.get('at');until=body.get('until')
   require(lane in ('film','raw'),'Нет такой дорожки')
   length=v['frames']if lane=='film'else v['raw_frames']
   require(type(at)==int and 0<=at<length,'Нет такого кадра')
   require(until is None or type(until)==int and at<until<=length,'Выберите конец после начала')
   src=source_for(v,lane,at,c)
   note=c.execute('INSERT INTO notes(n,version,lane,at,until,src,text,stamp,nonce) VALUES(?,?,?,?,?,?,?,?,?)',(n,vid,lane,at,until,src,safe_text(body.get('text')),now(),nonce)).lastrowid
   if 'refs' in body:
    refs=references.attach(sys.modules[__name__],c,body['refs'])
    c.execute('UPDATE notes SET refs=?,refs_local=1 WHERE id=?',(refs,note))
   log(c,n,'note','Замечание к '+('монтажу'if lane=='film'else'записи')+' · '+tc(at),vid)
   return {'id':note}
  if a in ('amend','discard'):
   row=one(c,"SELECT * FROM notes WHERE n=? AND id=? AND version=? AND state='draft'",(n,body.get('id'),vid))
   require(row,'Эту правку уже передали в работу')
   if a=='discard':c.execute("UPDATE notes SET state='removed' WHERE id=?",(row['id'],))
   else:
    if 'refs' in body:
     refs=references.attach(sys.modules[__name__],c,body['refs'],json.loads(row['refs']))
     c.execute('UPDATE notes SET refs=?,refs_local=1 WHERE id=?',(refs,row['id']))
    c.execute('UPDATE notes SET text=?,edited=? WHERE id=?',(safe_text(body.get('text')),now(),row['id']))
   log(c,n,'note','Замечание снято'if a=='discard'else'Замечание изменено',vid)
   return {}
  require(vid==p['latest'],'Уже есть новая версия. Откройте её для проверки.')
  if a=='submit':
   require(not p['approved'],'Фрагмент уже утверждён')
   notes=select(c,"SELECT id FROM notes WHERE n=? AND state='draft' AND author IS NULL",(n,))
   require(notes,'Сначала сохраните замечания')
   job=export_job(c,n,vid,'edit',body.get('approve') is True)
   c.execute("UPDATE notes SET state='sent',job=? WHERE n=? AND state='draft' AND author IS NULL",(job,n))
   log(c,n,'sent','В очередь передано замечаний — '+str(len(notes)),vid)
   return {'job':job}
  if a=='approve':return {'job':approve(c,n,vid)}
  if a=='reopen':
   require(p['approved']==vid,'Фрагмент уже открыт для правок')
   require(not one(c,"SELECT id FROM jobs WHERE n=? AND state='running'",(n,)),'Дождитесь окончания публикации')
   c.execute("UPDATE jobs SET state='cancelled' WHERE n=? AND state='queued' AND kind IN ('release','publish')",(n,))
   c.execute("UPDATE jobs SET state='cancelled' WHERE kind='merge' AND state='queued'")
   c.execute("UPDATE parts SET approved=NULL,stage='' WHERE n=?",(n,))
   import ownership
   if ownership.identity(c):branches.reset(c,n)
   log(c,n,'info','Возвращено на доработку. Прежняя версия сохранена.',vid);return {}
  if a=='recheck':
   import recheck
   require(type(body.get('job'))is int,'Выбери сессию для проверки.')
   return recheck.queue(sys.modules[__name__],c,body['job'],p)
  if a=='retryEdit':
   require(not p['approved']and not p['busy'],'Задача уже обрабатывается')
   require(not one(c,"SELECT id FROM jobs WHERE n=? AND state IN ('running','queued')",(n,)),'Задача уже принята')
   last=one(c,"SELECT id FROM jobs WHERE n=? AND version=? AND state='failed' AND kind='edit' ORDER BY id DESC LIMIT 1",(n,vid))
   require(last,'Нет редактирования для повтора')
   require(not one(c,'SELECT 1 FROM revision_jobs WHERE job=?',(last['id'],)),'Повтори действие в истории или библиотеке анимаций.')
   require(not one(c,"SELECT id FROM notes WHERE n=? AND state='draft'",(n,)),'Передайте сохранённые правки')
   return {'job':export_job(c,n,vid)}
  if a=='retry':
   j=one(c,"SELECT * FROM jobs WHERE n=? AND version=? AND state='failed' AND kind IN ('release','publish','merge') ORDER BY id DESC LIMIT 1",(n,vid))
   require(j and p['approved']==vid and not one(c,"SELECT id FROM jobs WHERE n=? AND state IN ('running','queued')",(n,)),'Нет задачи для повтора')
   return {'job':export_job(c,n,vid,j['kind'])}
  if a=='cancel':
   j=one(c,"SELECT * FROM jobs WHERE n=? AND id=? AND state='queued' AND kind IN ('edit','resolve','restore')",(n,body.get('job')))
   require(j,'Сессия уже взяла замечания в работу')
   c.execute("UPDATE notes SET state='draft',job=NULL WHERE job=?",(j['id'],))
   c.execute("UPDATE jobs SET state='cancelled' WHERE id=?",(j['id'],))
   log(c,n,'info','Замечания возвращены в черновики',vid);return {}
  raise Conflict('Неизвестное действие')

def section_names():
 if GENERIC:return {}
 config=ROOT/'edit/episode/order.json'
 sections={}
 if config.is_file():
  for team in load(config).get('teams',[]):
   if len(team.get('speakers',[]))!=2:continue
   name=team.get('label')or' и '.join(team['speakers'])
   sections.update({n:name for n in team.get('blocks',[])})
 return sections
def snapshot():
 import references
 with tx()as c:
  preferred=default_provider(c)
  sessions=select(c,'SELECT n,provider FROM sessions')
  parts=select(c,'SELECT n,title,latest,approved,stage,busy,touched,drive,uploaded,provider,cover FROM parts ORDER BY n')
  versions=select(c,"""SELECT id,n,v,label,first,frames,raw_start,raw_frames,source,summary,stamp,spans,
           local_archive AS archive,submitted_by AS by,(SELECT j.id FROM jobs j JOIN revision_jobs r ON r.job=j.id
           WHERE j.output=versions.id LIMIT 1) AS revisionJob,
           EXISTS(SELECT 1 FROM jobs WHERE output=versions.id AND jobs.n=versions.n
           AND jobs.kind IN ('edit','resolve','restore')) AS localEdit FROM versions ORDER BY n,v DESC""")
  notes=references.unpack(select(c,"SELECT * FROM notes WHERE state!='removed' ORDER BY id DESC"))
  for z in notes:z.pop('refs_local',None)
  events=select(c,'SELECT * FROM events ORDER BY id DESC LIMIT 1500')
  jobs=select(c,"""SELECT j.*,r.kind AS revision FROM jobs j LEFT JOIN revision_jobs r ON r.job=j.id
                  WHERE j.state!='cancelled' ORDER BY j.id DESC LIMIT 500""")
  intro=branches.intro_maps(c) if paired_intro() else {}
  for v in versions:
   v['spans']=intro.get(v['id']) or json.loads(v['spans']or'[]')
   v['slides']=(not GENERIC and v['n']>0 and v['raw_frames']>0 and (MEDIA/f"{v['n']:02}"/f"v{v['v']:03}"/'slide.json').exists())
  for p in parts:
   n=p['n'];p['sessions']=[r['provider']for r in sessions if r['n']==n];p['versions']=[v for v in versions if v['n']==n];p['notes']=[x for x in notes if x['n']==n]
   p['events']=[e for e in events if e['n']==n][:80]
   pj=[j for j in jobs if j['n']==n]
   p['jobs']=[j for j in pj if j['state']in('queued','running')]
   p['error']=pj[0] if pj and pj[0]['state']=='failed'and pj[0]['version']==p['latest']else None
   # Keeping the current video is a valid resolution even when its ID stays the same.
   if p['error'] and p['error']['kind']=='edit' and not p['jobs'] and HAS_PITCH:
    import recheck
    p['error']['recheck']=recheck.available(sys.modules[__name__],c,p['error'],p)
   if p['error'] and p['error']['kind']=='resolve':
    w=branches.pinned(c,p['error']['id'])
    s=branches.stream(c,n)
    if not w or not s or w['root']!=s['root'] or not set(json.loads(w['spec'])['parents'])<=set(json.loads(s['heads'])):
     p['error']=None
   p['drafts']=sum(x['state']=='draft'for x in p['notes'])
   p['sent']=sum(x['state']=='sent'for x in p['notes'])
   if GENERIC and not p['latest']:p['stage']='Подготовка видео'
   p['state']=('working' if p['busy']else 'error' if p['error']else 'approved'if p['approved']else 'working'if any(j['state']=='running'for j in p['jobs']) else 'queued'if p['jobs'] else 'notes'if p['drafts']else 'ready'if p['versions']and p['versions'][0]['v']>0 else 'draft')
  return dict(provider=preferred,parts=parts,order=sequence(),sections=section_names(),generic=GENERIC,project=PROJECT,completed=sum(bool(p['approved'])for p in parts),active=sum(bool(p['busy'])or any(j['state']=='running'for j in p['jobs'])for p in parts),last=events[0]['id']if events else 0)
def part_paths(n,v):
 ver=f'v{v:02}';d=Z/'episodes'/f'{n:02}_{ver}'
 if n==1 and v>=4:ver=f'v{v-1:02}'
 return d,ver
def import_review(n,v,info,approved=False,drive='',prior=False,job=None):
 d,ver=part_paths(n,v)
 f=DESK/'Финалы'/(short(n)+' — final.mp4') if approved else d/'full.mp4'
 pair=None;ch=None
 if not prior:
  if approved:pair=DESK/'Монтаж и RAW'/(short(n)+'.mp4')
  else:
   pair=ROOT/'На согласование'/titles()[n]/f'01 Монтаж и исходник {ver}.mp4'
   if not pair.exists():pair=d/f'01 Монтаж и исходник {ver}.mp4'
  ch=load(d/'chapters.json')[0];require(ch['a']==load(d/'assembly.json')['last'],'Версия не соответствует монтажному листу')
  require(pair.exists(),'Нет файла '+str(pair))
 return register(n,v,ver,f,info,pair,ch,approved,drive,move_latest=not prior,thumb={1:96,2:3091,3:424,4:340,5:190}.get(n,77),job=job)
if __name__=='__main__':
 op=sys.argv[1]
 if op=='init':init()
 elif op=='publish':print(import_review(int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]))
 elif op=='stage':mark(int(sys.argv[2]),sys.argv[3],'--done'not in sys.argv)
 elif op=='queue':
  with tx()as c:print(enc(select(c,"SELECT * FROM notes WHERE state IN ('sent','draft')")))
 elif op=='status':
  for p in snapshot()['parts']: print(p['n'],p['title'],p['state'],p['drafts'],p['sent'],p['stage'])
