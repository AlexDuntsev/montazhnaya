"""Mac only. No account keys are stored here. Range requests enable normal seeking in WebKit."""
from reviewdb import *
import library,batches,plistlib,references,revisions,updateguard
import http.server,urllib.parse,socket,secrets,logging,mimetypes,threading,signal,traceback
WEB=Path(__file__).parent/'web'
PLIST=WEB.parent.parent.parent/'Info.plist' if WEB.parent.parent.name=='Resources' else WEB.parent/'Info.plist'
VERSION=plistlib.loads(PLIST.read_bytes())['CFBundleShortVersionString'] if PLIST.is_file() else '0.1.12'
PORT=int(os.environ.get('PITCH_PORT','48261'))
HOSTS={f'127.0.0.1:{PORT}',f'localhost:{PORT}'}
TOKEN=secrets.token_urlsafe(27)
ACTIONS=True
logger=logging.getLogger('review')
class LocalReview(http.server.ThreadingHTTPServer):
 daemon_threads=True
 request_queue_size=64
 allow_reuse_address=True
 def handle_error(self,request,address):
  if not isinstance(sys.exc_info()[1],(BrokenPipeError,ConnectionResetError,TimeoutError)):super().handle_error(request,address)
class Handler(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 server_version='Montage/1'
 sys_version=''
 def setup(self):
  super().setup();self.connection.settimeout(45)
 def log_message(self,fmt,*args):pass
 def begin(self,status,mime,size,extra=()):
  self.send_response(status)
  self.send_header('Content-Type',mime)
  self.send_header('Content-Length',str(size))
  self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('Referrer-Policy','same-origin')
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Cross-Origin-Resource-Policy','same-origin')
  self.send_header('Content-Security-Policy',"default-src 'self'; connect-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
  if not any(k=='Cache-Control' for k,v in extra):self.send_header('Cache-Control','no-store')
  for k,v in extra:self.send_header(k,v)
  self.end_headers()
 def send_data(self,b,mime='application/json; charset=utf-8',status=200,extra=()):
  if not isinstance(b,bytes):b=enc(b).encode()
  self.begin(status,mime,len(b),extra)
  if self.command!='HEAD':self.wfile.write(b)
 def err(self,code,why):
  self.close_connection=True;self.send_data({'error':why},status=code)
 def local(self):
  return self.headers.get('Host','').lower()in HOSTS and (self.headers.get('Sec-Fetch-Site')not in ('cross-site','same-site') or self.path.startswith('/#') or self.path=='/')
 def context(self):
  qs=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
  return library.get(qs.get('project',[''])[0])
 def do_POST(self):
  if not self.local() or not secrets.compare_digest(self.headers.get('X-Pitch-Request',''),TOKEN) or self.headers.get('Origin') not in ('http://'+self.headers.get('Host',''),None):return self.err(403,'Обновите страницу приложения.')
  path=urllib.parse.urlsplit(self.path).path
  if not ACTIONS:return self.err(403,'Включён режим просмотра')
  try:
   if path=='/api/reference' and self.headers.get_content_type()=='application/octet-stream':
    name=urllib.parse.unquote(self.headers.get('X-Reference-Name',''))
    length=int(self.headers.get('Content-Length','0'))
    with updateguard.mutation():return self.send_data(references.upload(self.context().db,name,self.rfile,length))
   if path not in ('/api/action','/api/library') or self.headers.get_content_type()!='application/json':return self.err(404,'Адрес не найден')
   length=int(self.headers.get('Content-Length','0'));require(0<length<524288,'Неверный размер сообщения')
   body=json.loads(self.rfile.read(length));require(isinstance(body,dict),'Неверный запрос')
   lifecycle={'updateStatus':updateguard.status,'updatePrepare':updateguard.prepare,
              'updateCancel':updateguard.release,'flushOnQuit':updateguard.flush}
   if path=='/api/library' and body.get('action') in lifecycle:
    result=lifecycle[body['action']]() or {}
   else:
    with updateguard.mutation():
     result=library.action(body) if path=='/api/library' else self.context().act(body)
   self.send_data(result)
  except Conflict as e:self.err(409,str(e))
  except sqlite3.OperationalError:self.err(503,'Сохранить не удалось. Проверь подключение диска с проектом и повтори отправку.')
  except (TypeError,ValueError,KeyError,OverflowError,sqlite3.IntegrityError):self.err(400,'Не удалось распознать комментарий')
  except Exception:traceback.print_exc();self.err(500,'Ошибка сохранения. Повторите ещё раз.')
 def do_HEAD(self):return self.do_GET()
 def do_GET(self):
  path=urllib.parse.urlsplit(self.path).path
  if not self.local():return self.err(403,'Этот адрес доступен только на этом Mac.')
  if path=='/health':return self.send_data({'app':'pitch-review','revision':3,'version':VERSION})
  if path=='/animations.html':
   return self.send_data((WEB/'animations.html').read_text().replace('__TOKEN__',TOKEN).encode(),'text/html; charset=utf-8')
  effect=re.fullmatch(r'/motion/([a-z]+)(-thumb)?\.png',path)
  if effect and effect[1] in revisions.EFFECTS:
   file=WEB/path[1:]
   if file.is_file():return self.send_data(file.read_bytes(),'image/png')
  if path in ('/','/index.html'):
   return self.send_data((WEB/'index.html').read_text().replace('__TOKEN__',TOKEN).replace('__APP_VERSION__',VERSION).encode(),'text/html; charset=utf-8')
  if path=='/api/library':
   if self.headers.get('X-Pitch-Request')!=TOKEN:return self.err(403,'Обновите страницу приложения')
   try:return self.send_data(library.catalog())
   except (sqlite3.OperationalError,OSError):return self.err(503,'Проверь подключение диска с проектом.')
  if path.startswith('/api/')or path.startswith('/media/'):
   try:ctx=self.context()
   except Conflict as e:return self.err(404,str(e))
  if path=='/api/state':
   if self.headers.get('X-Pitch-Request')!=TOKEN:return self.err(403,'Обновите страницу')
   try:snap=ctx.snapshot()
   except (sqlite3.OperationalError,OSError):
    if not ctx.db.DB.is_file():return self.err(503,'Диск с проектом недоступен. Подключи его, чтобы продолжить.')
    return self.err(503,'Проект временно недоступен. Повторяю подключение.')
   if ACTIONS and ctx.jobs and any(p['jobs']and not p['busy']for p in snap['parts']):ctx.jobs.kick()
   raw=enc(snap).encode();tag='"'+hashlib.sha256(raw).hexdigest()[:20]+'"'
   if self.headers.get('If-None-Match')==tag:return self.send_data(b'',status=304,extra=[('ETag',tag)])
   return self.send_data(raw,extra=[('ETag',tag)])
  if path in ('/app.js','/projects.js','/team.js','/team.css','/references.js','/references.css','/revisions.js','/animations.js','/animations.css','/app.css','/icon.svg','/icons.svg','/font.ttf'):
   f=(WEB/'font.ttf' if (WEB/'font.ttf').exists()else ROOT/'graphics/episode/fonts/Title.ttf') if path=='/font.ttf'else WEB/path[1:]
   if f.is_file():return self.send_data(f.read_bytes(),mimetypes.guess_type(str(f))[0]or'application/octet-stream')
  guide=re.fullmatch(r'/media/guide/([0-9a-f]{64})',path)
  if guide:
   import styleguide
   image=styleguide.image(ctx.db,guide[1])
   if not image:return self.err(404,'Образец не найден.')
   return self.send_data(image,'image/jpeg')
  if path=='/media/final':
   receipt=ctx.db.DATA/'assembled.json'
   if not ctx.snapshot().get('final'):return self.err(404,'Выпуск не собран')
   item=load(receipt);f=Path(item['path'])
   if not f.is_file()or not f.resolve().is_relative_to((ctx.db.DESK/'Выпуск').resolve()):return self.err(404,'Видео не найдено')
   return self.stream(f,'film',f.name)
  ref=re.fullmatch(r'/media/reference/([0-9a-f]{64})\.([a-z0-9]{2,5})',path)
  if ref:
   item=references.lookup(ctx.db,*ref.groups())
   if not item:return self.err(404,'Референс не найден.')
   try:f=references.materialize(ctx,item,verify=False)
   except (Conflict,ctx.db.Conflict,OSError):return self.err(503,'Референс пока недоступен. Проверьте Диск.')
   download=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('download')==['1']
   return self.stream(f,'download' if download else 'reference',item['name'],references.MIMES[ref[2]])
  match=re.fullmatch(r'/media/([0-9]{1,9})/(film|raw|poster|download)',path)
  if match:
   vid,key=match.groups()
   with ctx.db.tx()as c:
    v=ctx.db.one(c,'SELECT * FROM versions WHERE id=?',(int(vid),))
    if v:
     if key=='poster':
      p=ctx.db.get(c,v['n'])
      if p['cover'] and p['latest']==v['id']:v['poster']=str(batches.cover_path(ctx.db,p['cover']))
     field={'film':'path','download':'path'}.get(key,key)
     if not v[field] or key=='download'and not v['v']:v=None
   if v:
    f=Path(v[field])
    if ctx.peer and ctx.team:
     try:ctx.team.media(v,key)
     except (Conflict,ctx.db.Conflict,OSError,ValueError) as err:
      ctx.team.failed(err)
      return self.err(503,ctx.team.issue)
    if not f.is_file():return self.err(404,'Ролик перемещён')
    return self.stream(f,key,ctx.db.short(v['n'])+' — '+v['label']+'.mp4')
  return self.err(404,'Адрес не найден')
 def stream(self,f,key,name,mime=None):
  length=f.stat().st_size;start=0;stop=length-1;code=200
  headers=[('Accept-Ranges','bytes'),('Cache-Control','private, max-age=3600')]
  rg=self.headers.get('Range','')
  if rg:
   m=re.fullmatch(r'bytes=(\d{0,16})-(\d{0,16})',rg.strip())
   if not m or not any(m.groups()):start=length
   else:
    a,b=m.groups()
    if not a:start=max(0,length-int(b))
    else:start=int(a);stop=min(length-1,int(b))if b else length-1
   if start>=length or stop<start:return self.send_data(b'',status=416,extra=[('Content-Range',f'bytes */{length}')])
   headers.append(('Content-Range',f'bytes {start}-{stop}/{length}'));code=206
  if key=='download':headers.append(('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(name)))
  count=stop-start+1
  self.begin(code,mime or ('image/jpeg'if key=='poster'else'video/mp4'),count,headers)
  if self.command=='HEAD':return
  with f.open('rb') as r:
   r.seek(start)
   while count:
    chunk=r.read(min(262144,count))
    if not chunk:break
    self.wfile.write(chunk);count-=len(chunk)
def run():
 global ACTIONS
 init()
 ACTIONS='--preview'not in sys.argv
 server=LocalReview(('127.0.0.1',PORT),Handler)
 library.init(ACTIONS)
 print(f'Montage http://127.0.0.1:{PORT} PID={os.getpid()}',flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
if __name__=='__main__':run()
