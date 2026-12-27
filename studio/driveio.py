"""Small, append-only project store on Google Drive, or in a mirrored Finder folder."""
import hashlib
import functools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import uuid

import providers
from reviewdb import SUPPORT, Conflict, require, sha

VERSION = '1015343799'
CHECKSUM = 'fffe3289f874e88b1883810afa9e2a7eb84a788f6a06ced605326311055fd443'
CONFIG_LOCK = threading.RLock()
LOGIN = {'busy':False, 'error':''}
ROOT = 'Монтажная.json'
FOLDERS = ('Видео', 'Сессии')
LIMIT = 16 * 1024 * 1024
ID = re.compile('[a-zA-Z0-9_-]{12,128}')
FOLDER = 'application/vnd.google-apps.folder'


def folder_id(url):
    require(isinstance(url,str) and len(url)<1024, 'Нужна ссылка на папку проекта.')
    u = urllib.parse.urlsplit(url.strip())
    require(u.scheme=='https' and u.netloc=='drive.google.com', 'Вставьте ссылку на папку Google Диска.')
    m = re.fullmatch(r'/drive/(?:u/\d+/)?folders/([a-zA-Z0-9_-]{12,128})/?', u.path)
    require(m, 'Это не папка. Скопируйте ссылку на папку совместного монтажа, где лежит Монтажная.json.')
    return m[1]


def url_for(config):
    if config.get('folder'):
        return 'https://drive.google.com/drive/folders/' + config['folder']
    return ''


def tool():
    for candidate in (Path.home()/'.gemini/antigravity/plugin_data/gdrive/bin'/('gdrive-'+VERSION),
                      SUPPORT/'CLI/bin'/('gdrive-'+VERSION)):
        if candidate.is_file() and os.access(candidate,os.X_OK):
            s=candidate.stat()
            if verified(str(candidate),s.st_size,s.st_mtime_ns):
                return candidate
    return None


@functools.lru_cache(maxsize=6)
def verified(path, size, stamp):
    if sha(path)!=CHECKSUM:
        return False
    requirement='anchor apple generic and identifier "gdrive" and certificate leaf[subject.OU] = EQHXZ8M8AV'
    return not subprocess.run(['/usr/bin/codesign','--verify','--strict','-R='+requirement,path],
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode


def install_client():
    """Fetch only on explicit request. Authenticate the exact upstream file before running."""
    target=SUPPORT/'CLI/bin'/('gdrive-'+VERSION)
    target.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    url='https://storage.googleapis.com/antigravity-public/plugin/cli/'+VERSION+'/darwin_arm64/gdrive'
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        path=Path(temp)/target.name
        subprocess.run(['/usr/bin/curl','-q','-fsSL','--proto','=https','--proto-redir','=https',
                        '--max-time','180','--retry','2','--output',path,url],check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=providers.environment())
        path.chmod(0o700)
        st=path.stat()
        require(verified(str(path),st.st_size,st.st_mtime_ns),'Не удалось проверить подпись Google.')
        path.replace(target)
    return target


def signed_in():
    binary=tool()
    if not binary:
        return False
    try:
        # Keep the CLI's credentials in its own, native store. Only read the boolean.
        command=[binary,'auth','status','--json']
        res=subprocess.run(command,env=providers.environment(),stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=8)
        return json.loads(res.stdout).get('authenticated') is True
    except (OSError,ValueError,AttributeError,subprocess.TimeoutExpired):
        return False


def login_status(refresh=False):
    with CONFIG_LOCK:
        if not LOGIN['busy'] and (refresh or 'authorized' not in LOGIN):
            LOGIN['authorized']=signed_in()
        return {**{k:v for k,v in LOGIN.items() if k!='challenge'},'installed':bool(tool())}


def take_challenge():
    with CONFIG_LOCK:
        return {'challenge':LOGIN.pop('challenge','')}


def login():
    """Only the signed Google helper handles sign-in. No password, code or tokens traverse review HTTP."""
    def authorize():
        try:
            binary=tool() or install_client()
            with subprocess.Popen([binary,'auth','login','--timeout','10m'],env=providers.environment(),
                                  stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  text=True,start_new_session=True) as process:
                for line in process.stdout:
                    m=re.search(r'https://accounts\.google\.com/\S+',line)
                    if m:
                        link=m[0]
                        u=urllib.parse.urlsplit(link)
                        if u.netloc=='accounts.google.com' and u.path.startswith('/o/oauth2/'):
                            with CONFIG_LOCK:
                                LOGIN['challenge']=link
                        continue
                require(not process.wait() and signed_in(),'Вход не завершён.')
            with CONFIG_LOCK:
                LOGIN['authorized']=True
        except (OSError, Conflict, subprocess.SubprocessError):
            with CONFIG_LOCK:
                LOGIN['error']='Google не подтвердил вход. Повторите вход или выберите папку в Finder.'
        finally:
            with CONFIG_LOCK:
                LOGIN.pop('challenge',None)
                LOGIN['busy']=False
    with CONFIG_LOCK:
        if not LOGIN['busy']:
            LOGIN.update(busy=True,error='',authorized=False)
            threading.Thread(target=authorize,daemon=True,name='google-login').start()
    return login_status()


def check_key(name):
    fields = name.split('/')
    if re.fullmatch(r'Видео/ref-[a-f0-9]{64}\.bin',name):
        return fields
    require((name==ROOT or (len(fields)==2 and fields[0] in FOLDERS)) and
            re.fullmatch(r'[^/\\:\x00-\x1f]{1,190}\.(?:json|mp4)',fields[-1]) and
            not fields[-1].startswith('.') and len(fields[-1].encode())<250, 'Некорректное имя файла проекта.')
    return fields


def digest(b):
    return hashlib.sha256(b).hexdigest()


def encode(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()


class TransferError(Conflict):
    """Retryable transport or availability issue. Does not deny an assignment."""


class Store:
    def prepare(self):
        pass

    def read(self, name, expected=''):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'data.json'
            self.download(name,path,expected)
            require(path.stat().st_size<=LIMIT,'Слишком большой файл синхронизации.')
            obj = json.loads(path.read_bytes())
            require(type(obj) is dict, 'Повреждён документ проекта.')
            return obj

    def write(self, name, obj):
        data = encode(obj)
        require(len(data)<=LIMIT, 'Слишком большой файл синхронизации.')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'data.json'
            path.write_bytes(data)
            self.put(name,path,digest(data))

    def download(self, name, path, expected, size=None):
        path = Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            partial = Path(temp)/path.name
            try:
                self.fetch(name,partial,size or LIMIT)
            except Conflict as exc:
                raise TransferError(str(exc)) from exc
            require(size is None or partial.stat().st_size==size,'Загрузка неполная. Повторите синхронизацию.')
            require(not expected or sha(partial)==expected,'Копия на Диске не совпала с оригиналом.')
            partial.replace(path)


class Mirror(Store):
    """Also used by the two-device tests. Never accepts a filename as an absolute path."""
    def __init__(self, path):
        self.base = Path(path)
        require(self.base.is_absolute() and self.base.is_dir() and not self.base.is_symlink(),
                'Нет доступа к папке. Проверьте подключение Диска в Finder.')

    def empty(self):
        return not any(p.name!='.DS_Store' for p in self.base.iterdir())

    def path(self, name):
        p = self.base
        for part in check_key(name):
            p = p / part
            require(not p.is_symlink(),'Ярлыки и ссылки для синхронизации не поддерживаются.')
        return p

    def listing(self, folder):
        require(folder in FOLDERS, 'Нет такой папки проекта.')
        base = self.base/folder
        require(not base.is_symlink(), 'Нужна обычная папка.')
        if not base.exists():
            return {}
        return {p.name:p.stat().st_size for p in base.iterdir()
                if not p.is_symlink() and p.is_file() and not p.name.startswith('.')}

    def fetch(self, name, path, limit):
        src = self.path(name)
        require(src.is_file() and src.stat().st_size<=limit,'Файл проекта ещё не синхронизирован.')
        shutil.copyfile(src,path)

    def put(self, name, path, expected):
        dest = self.path(name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():
            require(dest.is_file() and sha(dest)==expected,'Файл уже есть и отличается. Обе копии сохранены.')
            return
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            temp = Path(temp)/'part'
            shutil.copyfile(path,temp)
            require(sha(temp)==expected,'Файл изменился при копировании.')
            # O_EXCL semantics for simultaneous writers, including two hosts attempting setup.
            try:
                os.link(temp,dest)
            except FileExistsError:
                require(sha(dest)==expected, 'Папку уже занял другой проект.')
            except OSError:
                # macOS File Provider volumes may not support hard links.
                import ctypes
                if os.uname().sysname!='Darwin':
                    raise
                rc=ctypes.CDLL(None,use_errno=True).renamex_np(os.fsencode(temp),os.fsencode(dest),4)
                require(not rc or dest.is_file() and sha(dest)==expected,'Не удалось записать файл в папку.')


class Drive(Store):
    """Drive helper is never given a query or a path supplied by a remote editor."""
    def __init__(self, folder):
        require(type(folder) is str and ID.fullmatch(folder),'Проверьте ссылку на папку Google Диска.')
        self.folder=folder
        self.dirs={}
        self.index={}
        self.io_lock=threading.RLock()
        self.dir_expiry=0
        self.on_verify=None

    def run(self, *args, timeout=90):
        binary=tool()
        require(binary,'Подключите Google Диск на этом Mac.')
        # Only retry a mutation if the service explicitly rejected it before execution.
        # Ambiguous write failures are reconciled by name and digest on the next sync.
        read=args[0]=='readonly'
        delays=(0,2,7,17,36)
        for k,delay in enumerate(delays):
            if delay:
                time.sleep(delay)
            if args[:2]==('readonly','download') and k:
                # The destination is exclusively our new file in a temporary directory.
                Path(args[args.index('--out')+1]).unlink(missing_ok=True)
            try:
                r=subprocess.run([binary,*args,'--json'],env=providers.environment(),stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
            except (OSError,subprocess.TimeoutExpired):
                if read and k<1:
                    continue
                raise Conflict('Диск не ответил. Продолжу при восстановлении связи.')
            if not r.returncode:
                return r.stdout
            # The usage footer contains "--quota_project_id" even for errors unrelated to quota.
            err=r.stderr.lower().split(b'usage:',1)[0]
            if any(s in err for s in (b'invalid_grant',b'error 401',b'no credentials',b'auth login',b'autherror')):
                with CONFIG_LOCK:
                    LOGIN['authorized']=False
                raise Conflict('Войдите в Google для синхронизации.')
            if any(s in err for s in (b'storagequotaexceeded',b'storage quota',b'not enough storage')):
                raise Conflict('На Google Диске не хватает свободного места для новой версии.')
            if any(s in err for s in (b'error 429',b'ratelimit',b'rate limit',b'queries per',b'quota exceeded',b'per minute')):
                if k+1<len(delays):
                    continue
                raise Conflict('Диск временно ограничил число запросов. Повторю автоматически.')
            if b'error 403' in err or b'forbidden' in err or b'permission' in err:
                raise Conflict('Нет доступа. Проверьте аккаунт и право редактора на папку проекта.')
            if b'not found' in err or b'error 404' in err:
                self.dirs.clear()
                self.index.clear()
                raise Conflict('Папка или файл не найдены. Проверьте ссылку и доступ Google.')
            if read and k<2:
                continue
            raise Conflict('Сбой соединения с Диском. Данные сохранены на Mac.')

    def items(self, folder):
        require(isinstance(folder,str) and ID.fullmatch(folder),'Проверьте адрес общей папки.')
        items=json.loads(self.run('readonly','ls',folder,'--max','0')) or []
        require(isinstance(items,list),'Не удалось прочитать список Google Диска.')
        return [r for r in items if r.get('mimeType')!='application/vnd.google-apps.shortcut'
                and ID.fullmatch(r.get('id','')) and isinstance(r.get('name'),str)]

    def empty(self):
        info=json.loads(self.run('readonly','info',self.folder))
        require(info.get('mimeType')==FOLDER,'Выберите папку, а не файл.')
        return not self.items(self.folder)

    def prepare(self):
        names={r['name'] for r in self.items(self.folder)}
        for folder in FOLDERS:
            if folder not in names:
                self.run('mutate','mkdir',folder,'--parent',self.folder)
        self.directory(FOLDERS[0])

    def directory(self, name):
        require(name in FOLDERS,'Нет такой папки проекта.')
        with self.io_lock:
            if name not in self.dirs or self.dir_expiry<time.monotonic():
                root=self.items(self.folder)
                self.dirs.clear()
                for sub in FOLDERS:
                    folders=[r for r in root if r['name']==sub and r['mimeType']==FOLDER]
                    require(len(folders)==1,'В проекте должна быть одна папка «'+sub+'».')
                    self.dirs[sub]=folders[0]['id']
                self.dir_expiry=time.monotonic()+240
            return self.dirs[name]

    def refresh(self,parent):
        items=self.items(parent)
        self.index[parent]=(time.monotonic(),items)
        return items

    def listing(self, folder):
        items=self.refresh(self.directory(folder))
        files={}
        for item in items:
            if item.get('mimeType')==FOLDER:continue
            key=item['name']
            require(key not in files,'На Диске есть файлы с одинаковым именем. Сохранил обе копии.')
            files[key]=int(item.get('size',0))
        return files

    def locate(self, name, writing=False):
        fields=check_key(name)
        parent=self.folder if len(fields)==1 else self.directory(fields[0])
        stamp,items=self.index.get(parent,(0,[]))
        matches=[r for r in items if r['name']==fields[-1]]
        # A fresh listing already supplies the exact ids for all incoming messages.
        # Always check for a conflicting name immediately before uploading.
        if writing or not matches or time.monotonic()-stamp>60:
            matches=[r for r in self.refresh(parent) if r['name']==fields[-1]]
        require(len(matches)<=1,'На Диске несколько копий файла с одинаковым именем. Проверьте папку.')
        return parent,matches[0] if matches else None

    def fetch(self, name, path, limit):
        _,item=self.locate(name)
        require(item and item.get('size') and 0<int(item['size'])<=limit,
                'Не найден файл проекта. Проверьте папку и синхронизацию.')
        self.run('readonly','download',item['id'],'--out',str(path),timeout=1800)
        require(path.is_file() and path.stat().st_size==int(item['size']),'Неполная загрузка с Диска.')

    def put(self, name, path, expected):
        path=Path(path)
        parent,current=self.locate(name,writing=True)
        with tempfile.TemporaryDirectory() as temp:
            if not current:
                staged=Path(temp)/name.split('/')[-1]
                if subprocess.run(['/bin/cp','-c',path,staged],stderr=subprocess.DEVNULL).returncode:
                    shutil.copyfile(path,staged)
                require(sha(staged)==expected,'Локальная версия изменилась во время синхронизации.')
                self.run('mutate','upload',str(staged),'--parent',parent,timeout=3600)
            # info does not return a digest on all Google clients. Verify the received bytes.
            if self.on_verify:self.on_verify(name)
            duplicate=Path(temp)/'check'
            self.fetch(name,duplicate,path.stat().st_size)
            require(sha(duplicate)==expected,'На Диске другая версия. Обе копии сохранены.')


def storage(config):
    return Drive(config['folder']) if config.get('folder') else Mirror(config['mirror'])
