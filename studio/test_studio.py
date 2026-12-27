"""Run with the editing venv or embedded Python. All work happens in a disposable library."""
from pathlib import Path
import tempfile,sys,os,time,subprocess,uuid,json,traceback,hashlib
import xml.etree.ElementTree as ET
TEMP=tempfile.TemporaryDirectory(prefix='studio_check_')
CASE=Path(TEMP.name).resolve()
os.environ.update(PITCH_SUPPORT=str(CASE/'lib'),PITCH_REVIEW_DATA=str(CASE/'pitchreview'),PITCH_DESKTOP=str(CASE/'pitchdesk'),PITCH_PROJECTS_DIR=str(CASE/'studios'),PITCH_HOME=str(CASE/'отдельное приложение' if '--blank' in sys.argv else Path.cwd()))
import reviewdb as db
import library, av
assert db.DATA==CASE/'pitchreview'and library.HOME.is_relative_to(CASE)
db.init()
library.init(True)
def media():
 d=CASE/'Видео 001';d.mkdir()
 for i,(name,col) in enumerate([('Дубль 10','blue'),('Дубль 2','red')]):
  ops=['-f','lavfi','-i','color='+col+(':s=240x320:r=25:d=1.2'if i==0 else':s=320x180:r=30:d=2')]
  if i:ops+=['-f','lavfi','-i','sine=frequency=600:sample_rate=44100:duration=2']
  subprocess.run([db.BIN/'ffmpeg','-hide_banner','-v','error','-y',*ops,'-c:v','libx264','-preset','ultrafast','-threads','2','-pix_fmt','yuv420p','-c:a','aac',d/(name+'.mp4')],check=True)
 (d/'Сломан.mp4').write_bytes(b'broken')
 return d
def await_jobs(c,expected_failure=None):
 limit=time.time()+180
 while time.time()<limit:
  with c.db.tx()as conn:
   if not c.db.one(conn,"SELECT * FROM jobs WHERE state IN ('queued','running')"):
    bad=c.db.select(conn,"SELECT * FROM jobs WHERE state='failed' AND id IS NOT ?",(expected_failure,));assert not bad,bad
    return
  time.sleep(.075)
 raise RuntimeError('timeout')
def http_check(ctx,other):
 import server,threading,http.client
 with server.LocalReview(('127.0.0.1',0),server.Handler)as demo:
  host,port=demo.server_address
  server.HOSTS={f'{host}:{port}'}
  thread=threading.Thread(target=demo.serve_forever,args=(.01,),daemon=True)
  thread.start()
  def get(path,body=None,**extra):
   client=http.client.HTTPConnection(host,port,timeout=10)
   headers={'X-Pitch-Request':server.TOKEN,**extra}
   if body is not None:headers['Content-Type']='application/octet-stream' if isinstance(body,bytes) else 'application/json'
   client.request('GET'if body is None else'POST',path,body if body is None or isinstance(body,bytes) else json.dumps(body),headers)
   res=client.getresponse();data=res.read();client.close()
   return res,data
  try:
   page=get('/')[1];assert b'/projects.js'in page and b'__TOKEN__' not in page and server.VERSION.encode() in page and b'__APP_VERSION__' not in page
   for path in ('/projects.js','/app.js','/team.js','/team.css','/font.ttf','/icon.svg','/app.css','/references.js','/references.css',
                '/revisions.js','/animations.js','/animations.css'):assert get(path)[0].status==200
   import revisions
   assert server.TOKEN.encode() in get('/animations.html')[1]
   for effect in revisions.EFFECTS:
    for suffix in ('.png','-thumb.png'):
     im,png=get('/motion/'+effect+suffix)
     assert im.status==200 and im.getheader('Content-Type')=='image/png' and png.startswith(b'\x89PNG')
   assert get('/motion/no-such-effect.png')[0].status==404
   q='?project='+ctx.key
   # Exercise normal HTTP polling and return of the original project.
   saved=ctx.db.DATA.with_name('offline-probe')
   ctx.db.DATA.rename(saved)
   try:
    lost,payload=get('/api/state'+q)
    assert lost.status==503 and 'Диск' in json.loads(payload)['error']
    assert get('/api/library')[0].status==503
    assert not ctx.db.DATA.exists()
   finally:saved.rename(ctx.db.DATA)
   res,body=get('/api/state'+q);state=json.loads(body)
   assert res.status==200 and state['key']==ctx.key and state['final']['frames']==72
   assert get('/api/state'+q,**{'If-None-Match':res.headers['ETag']})[0].status==304
   assert get('/api/state'+q,**{'X-Pitch-Request':''})[0].status==403
   sample_rule=dict(action='guide',text='Две камеры',n=0,version=state['parts'][0]['latest'],frame=3)
   assert get('/api/action'+q,sample_rule)[0].status==200
   key=ctx.snapshot()['guide']['rules'][0]['rev']
   assert get('/media/guide/'+key+q)[1].startswith(b'\xff\xd8')
   assert get('/media/guide/'+key+'?project='+other.key)[0].status==404
   assert get('/api/action'+q,dict(sample_rule,frame=999999))[0].status==409
   assert not other.snapshot()['guide']['rules']
   assert get('/media/final?project='+other.key)[0].status==404
   assert get('/media/final'+q,Range='bytes=12-17')[0].status==206
   vid=state['parts'][0]['latest'];c=ctx.db
   with c.tx()as conn:record=c.version(conn,0,vid)
   for field,key in (('path','film'),('path','download'),('raw','raw'),('poster','poster')):
    path='/media/'+str(vid)+'/'+key+q
    sample=Path(record[field]).read_bytes()
    for rg,expected in [('bytes=0-127',sample[:128]),('bytes=13-19',sample[13:20]),('bytes=-20',sample[-20:])]:
     r,b=get(path,Range=rg);assert r.status==206 and b==expected
    assert get(path,Range=f'bytes={len(sample)}-')[0].status==416
   q2='?project='+other.key
   p=other.snapshot()['parts'][0]
   pic=Path(record['poster']).read_bytes()
   def upload(name,data=pic):
    return get('/api/reference'+q2,data,**{'X-Reference-Name':name})
   response,body=upload('example.jpg')
   assert response.status==200,body
   sample=json.loads(body)
   assert sample==dict(name='example.jpg',size=len(pic),sha=hashlib.sha256(pic).hexdigest())
   assert upload('wrong.png')[0].status==409
   assert upload('..%2Fslide.jpg')[0].status==409
   assert upload('abc.sh')[0].status==409
   ref='/media/reference/'+sample['sha']+'.jpg'
   assert get(ref+q2,Range='bytes=8-20')[1]==pic[8:21] and get(ref+q)[0].status==404
   note=dict(action='save',n=0,version=p['latest'],lane='film',at=2,text='Тест',nonce=uuid.uuid4().hex,refs=[sample])
   assert get('/api/action'+q,dict(note,version=vid))[0].status==409
   assert get('/api/action'+q2,dict(note,refs=[dict(sample,sha='a'*64)]))[0].status==409
   assert get('/api/action'+q2,note)[0].status==200
   z=other.snapshot()['parts'][0]['notes'][0]
   assert z['refs']==[sample] and z['stamp']>0
   assert get('/api/action'+q2,dict(note,action='amend',id=z['id'],text='Другая подпись'))[0].status==200
   amended=other.snapshot()['parts'][0]['notes'][0]
   assert amended['edited']>=z['stamp'] and amended['stamp']==z['stamp'] and amended['refs']==[sample]
   assert other.snapshot()['parts'][0]['drafts']==1 and not ctx.snapshot()['parts'][0]['drafts']
   assert get('/api/action'+q2,dict(action='approve',n=0,version=p['latest']))[0].status==409
   print('OK — desktop HTTP, media seeking, separate projects and comments',flush=True)
  finally:demo.shutdown();thread.join(2)
def legacy_intro_test(ctx):
 from unittest.mock import patch
 import workers
 dbx=ctx.db
 with dbx.tx()as c:
  p=dbx.get(c,0)
  film=dbx.version(c,0,p['latest'])
  original=dbx.one(c,'SELECT * FROM versions WHERE n=0 AND v=1')
 with tempfile.TemporaryDirectory(dir=CASE)as tmp:
  folder=Path(tmp)
  joined=folder/'intro-v02/joined.mp4'
  dbx.clone(film['raw'],joined)
  with av.open(joined) as review:
   chapters=review.chapters()
   assert [ch['metadata']['title'] for ch in chapters]==['Монтаж','Исходник']
   assert [round(ch['start']*float(ch['time_base'])*30) for ch in chapters]==[0,film['frames']]
  raw=folder/'Монтаж и RAW/00 Интро.mp4'
  current=folder/'Текущий тест/00 Интро.mp4'
  dbx.clone(original['raw'],raw)
  dbx.clone(joined,current)
  old={**film,'raw':original['raw'],'raw_start':0}
  with patch.multiple(workers,GENERIC=False,DATA=folder,DESK=folder,short=lambda n:'00 Интро'):
   workers.archive_review(0,old,[original])
   assert dbx.sha(raw)==dbx.sha(joined)and not current.exists()
   assert dbx.probe(raw)[0]==film['frames']+film['raw_frames']
   workers.archive_review(0,old,[original])
   raw.write_bytes(b'local edits')
   current.write_bytes(b'new author version')
   workers.archive_review(0,old,[original])
   assert raw.read_bytes()==b'local edits'and current.read_bytes()==b'new author version'
   assert dbx.sha(raw.with_name('00 Интро — v02.mp4'))==dbx.sha(joined)
 print('OK — two chapters archived, external changes preserved',flush=True)
def reconnect_test(ctx):
 """Simulate a disappearing media folder without touching a mounted drive."""
 from unittest.mock import patch
 from types import SimpleNamespace
 import slots,threading,sqlite3
 x,d=ctx.db,ctx.jobs
 with x.tx() as c:base=x.get(c,0)['latest']
 x.act(dict(n=0,version=base,action='save',nonce=uuid.uuid4().hex,lane='film',at=5,text='Сохранить ответ'))
 job=x.act(dict(n=0,version=base,action='submit'))['job']
 x.act(dict(n=0,version=base,action='save',nonce=uuid.uuid4().hex,lane='film',at=4,text='Другой черновик'))
 parked=x.DATA.with_name('offline')
 wake=threading.Event()
 started=threading.Event()
 stopped=threading.Event()
 original=slots.finished
 def done(obj):
  original(obj)
  if obj is d:stopped.set()
 def unplug(j):
  assert j['id']==job and started.wait(10)
  x.DATA.rename(parked)
  raise OSError('test disconnect')
 try:
  with patch.object(ctx,'team',SimpleNamespace(wake=wake)),patch.object(ctx.worker,'run_edit',unplug),patch.object(slots,'finished',done):
   d.kick()
   started.set()
   assert stopped.wait(10)
   assert wake.is_set() and not d.running and d.detached and not slots._busy
   assert not x.DATA.exists()
   x.DATA.mkdir()
   try:
    with x.tx():raise AssertionError('Created a new database')
   except sqlite3.OperationalError:pass
   assert not x.DB.exists()
   x.DATA.rmdir()
 finally:
  if parked.exists():parked.rename(x.DATA)
 d.kick()
 assert not d.detached and not d.running
 with x.tx(True) as c:
  assert x.get(c,0)['latest']==base and not x.get(c,0)['approved']
  row=x.one(c,'SELECT * FROM jobs WHERE id=?',(job,))
  assert row['state']=='failed' and row['attempt']==1
  assert [tuple(a)for a in c.execute('SELECT state,job FROM notes ORDER BY id')]==[('draft',None),('draft',None)]
  # A previous attempt cannot cancel a subsequent worker, and a committed
  # result must not turn back into an unsent change on restart.
  d.detached.add(ctx.worker.job_key(row))
  c.execute("UPDATE jobs SET state='running',attempt=attempt+1,output=? WHERE id=?",(base,job))
 d.kick()
 with x.tx() as c:assert c.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()[0]=='running'
 d.recover()
 with x.tx() as c:
  assert c.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()[0]=='done'
  assert not x.get(c,0)['approved']
 print('OK — reconnect releases the slot, preserves drafts and committed results, and ignores stale attempts',flush=True)


def run():
 d=media()
 entries=library.inspect([str(d)])
 assert entries['rejected']==['Сломан.mp4'],entries
 a,b=entries['items']
 assert a['frames']==60 and b['frames']==36 and a['audio']and not b['audio']
 def create():
  req=dict(title='Тест ➜ Один/два',brief='Тестовый проект',items=[dict(token=a['token'],cuts=[30]),dict(token=b['token'])])
  key=library.create(req)['id']
  ctx=library.get(key)
  ctx.importing.result(180)
  assert ctx.status()['state']=='ready',ctx.status()
  return ctx
 ctx=create();s=ctx.snapshot();print('Ready',s['completed'],s['order'],flush=True)
 x=ctx.db
 assert x.GENERIC and x.DESK.is_relative_to(CASE) and [p['versions'][0]['frames']for p in s['parts']]==[30,30,36]
 assert not list((x.DESK/'Выпуск').glob('*.mp4')) and s['active']==0
 test=CASE/'extra';test.mkdir()
 plan=ctx.project.check_plan({'shots':[{'a':0,'b':15,'zoom':1.32,'cx':0.1,'cy':0.9,'db':-6},{'a':20,'b':30}],'captions':[{'a':3,'b':18,'text':'Проверка 100%: «кадр»'}]},30)
 ctx.project.makevideo(plan,x.ROOT/'Видео'/'000.mp4',test,test/'demo.mp4')
 assert x.probe(test/'demo.mp4')==(25,1920,1080)
 for invalid in [dict(shots=[dict(a=0,b=31)]),dict(shots=[dict(a=-1,b=7)]),dict(shots=[dict(a=0,b=4,zoom=4)])]:
  try:ctx.project.check_plan(invalid,30)
  except x.Conflict:pass
  else:raise AssertionError(invalid)
 print('OK — captions, crop, sound and invalid edits',flush=True)
 ctx.worker.execute=lambda *a,**kw:(_ for _ in ()).throw(AssertionError('unexpected agent call'))
 def act(n,action,**kw):
  state=ctx.snapshot();p=state['parts'][n]
  return ctx.act(dict(action=action,n=n,version=p['latest'],**kw))
 def note(n,l,r):
  key=uuid.uuid4().hex;kw=dict(nonce=key,lane='film',at=l,until=r,text='вырежи')
  act(n,'save',**kw);act(n,'save',**kw)
  assert ctx.snapshot()['parts'][n]['drafts']==1
 def blocked(n):
  try:act(n,'approve')
  except db.Conflict:return
  raise AssertionError('open notes approved')
 for n in (0,1):
  note(n,8,18);blocked(n);act(n,'submit');ctx.jobs.kick()
 await_jobs(ctx)
 s=ctx.snapshot()
 for i in [0,1]:
  p=s['parts'][i]
  assert not p['drafts']and p['notes'][0]['resolved']==p['latest']
  u=p['versions'][0];assert u['v']==2 and u['frames']==20 and u['raw_frames']==30
  assert len(u['spans'])==3,u
  act(i,'approve');ctx.jobs.kick()
 await_jobs(ctx)
 assert 'final' not in ctx.snapshot()
 legacy_intro_test(ctx)
 act(2,'approve');ctx.jobs.kick()
 await_jobs(ctx)
 meta=x.load(x.DATA/'assembled.json');print('Joined',meta['frames'],flush=True)
 assert ctx.snapshot()['final']['frames']==76
 assert meta['sequence']==[0,1,2]and x.sha(meta['path'])==meta['sha256']
 fc=ET.parse(meta['project'])
 assert [e.attrib['offset']for e in fc.findall('.//asset-clip')]==['0s','20/30s','40/30s']
 assert fc.find('.//sequence').attrib['duration']=='76/30s'
 assert all(r.attrib['src'].startswith('file:')and 'raw.mp4'not in r.attrib['src']for r in fc.findall('.//media-rep'))
 with av.open(meta['path'])as c:
  chapters=c.chapters()
  assert [ch['metadata']['title'] for ch in chapters]==[x.title(n) for n in meta['sequence']]
  assert [round(ch['start']*float(ch['time_base'])*30) for ch in chapters]==[0,20,40]
  seq=list(c.decode(video=0));assert len(seq)==76
  assert all(round(t.time*30)==i for i,t in enumerate(seq))
  for i in [0,19,20,39,40,47,75]:
   pic=seq[i].to_rgb();plane=pic.planes[0];offset=540*plane.line_size+960*3;rgb=bytes(plane)[offset:offset+3]
   assert rgb[0 if i<40 else 2]>220,(i,rgb)
 assert not any((x.DESK/'Текущий тест').glob('*.mp4'))
 assert len(list((x.DESK/'Финалы').glob('*.mp4')))==3
 act(0,'reopen')
 assert 'final' not in ctx.snapshot()
 note(0,0,4);act(0,'submit',approve=True);ctx.jobs.kick()
 await_jobs(ctx)
 assert ctx.snapshot()['final']['frames']==72
 assert len(list((x.DESK/'Архив сборок').glob('*/*.mp4')))==1
 assert all(j['kind']!='publish'for p in ctx.snapshot()['parts']for j in p['jobs'])
 other=create();assert other.db.DB!=x.DB and other.snapshot()['completed']==0
 assert not other.snapshot()['parts'][0]['notes'] and not other.snapshot().get('final')
 assert len(library.catalog()['projects'])==2+int(db.HAS_PITCH)
 if '--blank'in sys.argv:assert not db.HAS_PITCH and ''not in library.CASES and not db.ROOT.exists()
 http_check(ctx,other)
 from test_branches import test_direct,test_publisher_changes,test_guide,test_batch_entry,test_references,test_revisions,test_legacy_rework
 from test_branches import test_join_during_render
 test_join_during_render(create(),CASE/'Подключение во время монтажа',await_jobs)
 test_legacy_rework(create(),CASE/'Старое утверждение',await_jobs)
 test_revisions(create(),CASE/'История',await_jobs)
 test_references(create(),CASE/'Референсы',await_jobs)
 test_batch_entry(create(),CASE/'Общие правки')
 test_guide(create(),CASE/'Общее оформление')
 test_publisher_changes(create(),CASE/"Старая публикация",await_jobs)
 test_direct(create(),CASE/"Сразу",await_jobs,False)
 test_direct(create(),CASE/"Старый проект",await_jobs,True)
 reconnect_test(create())
 from test_intent import test_intent
 test_intent(create(),CASE/"Разбор комментариев")
 from test_continuity import test_continuity
 test_continuity(create(),CASE/"Проверка логики")
 from test_syncstate import test_receipts
 test_receipts(create(),CASE/"Сверка с Диском")
 from test_team import test_team,test_mixed_history
 test_mixed_history(create(),CASE/'Смена формата')
 test_team(create(),CASE/'Диск',await_jobs)
 from test_branches import test_branches,test_races
 test_branches(create(),CASE/'Общие ветки',await_jobs)
 test_races(create(),CASE/'Параллельные запросы',await_jobs)
 print('OK — parallel edits, approval, final, reopen and isolated projects',flush=True)
if __name__=='__main__':
 try:run()
 except BaseException:
  for p in list(CASE.rglob('*.log')):
   print(str(p.relative_to(CASE)),p.read_text(errors='replace')[-850:])
  raise
 finally:library.IMPORTS.shutdown()
