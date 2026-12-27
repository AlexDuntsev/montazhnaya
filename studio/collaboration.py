"""Two-Mac review. The host owns the timeline. Collaborators exchange immutable, versioned data."""
from pathlib import Path
import base64
import collections
import json
import logging
import os
import re
import threading
import time
import uuid

import driveio as io
import syncstate
import providers
import batches
import ownership
import branches
import parallel
import references
from reviewdb import Conflict, require, load, atomic_json, now, enc, sha, one

FORMAT = 'montazhnaya/1'
SETTINGS = 'collaboration.json'
HEAD = re.compile(r'state-(\d{16})-([a-f0-9]{64})\.json')
POST = re.compile(r'edit-([a-f0-9]{32})-([a-f0-9]{64})\.json')
HEX = re.compile('[a-f0-9]{64}')
NAME = re.compile(r'[^\x00-\x1f]{1,48}')
LOCK = threading.RLock()
LOG = logging.getLogger('collaboration')


def author(name):
    name = str(name or '').strip()
    require(NAME.fullmatch(name),'Укажите имя до 48 знаков. Оно появится рядом с правками.')
    return name


def short_text(value, size):
    require(type(value) is str and 0<len(value)<=size,'Повреждён текст проекта.')
    return value


def valid_int(value, maximum, minimum=0):
    require(type(value) is int and minimum<=value<=maximum,'Неверный номер кадра или версии.')
    return value


def verify_doc(doc):
    require(doc.get('format')==FORMAT and re.fullmatch('[a-f0-9]{32}',str(doc.get('id'))),
            'Папка не содержит проект этой версии Монтажной.')
    parts = doc['parts']
    require(isinstance(parts,list) and 1<=len(parts)<=500,'Проверьте список фрагментов.')
    require(len(doc['order'])==len(parts) and sorted(doc['order'])==list(range(len(parts))) and
            all(type(n) is int for n in doc['order']),'Проверьте порядок выпуска.')
    require(type(doc.get('generic')) is bool,'Неверный тип проекта.')
    short_text(doc['title'],100)
    for n,p in enumerate(parts):
        require(p['n']==n,'Нарушена нумерация фрагментов.')
        short_text(p['title'],125)
        if p.get('team'):
            short_text(p['team'],100)
    return doc


def verify_media(v):
    if v.get('by') is not None:
        author(v['by'])
    valid_int(v['v'],999999,1)
    short_text(v['label'],45)
    short_text(v['summary'] or ' ',1200)
    valid_int(v['frames'],2592000,1)
    valid_int(v['raw_frames'],2592000)
    for k in ('raw_start','first','source'):
        if v.get(k) is not None:
            valid_int(v[k],25920000)
    require(isinstance(v['spans'],list) and len(v['spans'])<=30000,'Неверная монтажная карта.')
    for left,right,at,tag in v['spans']:
        valid_int(left,25920000)
        valid_int(right,25920000,left+1)
        if at is not None:
            valid_int(at,25920000)
        short_text(tag,60)
    for key in ('film','raw'):
        if key=='raw' and not v['raw_frames']:
            continue
        media = v[key]
        valid_int(media['size'],100*1024**3,1)
        require(HEX.fullmatch(media['sha']) and media['name'].endswith('.mp4'),'Неверный файл проекта.')
        io.check_key('Видео/'+media['name'])
    return v


def local_file(db, version, position, label, lane, cache):
    path = Path(version['path' if lane=='film' else 'raw'])
    require(path.is_file() and not path.is_symlink(),'Не удалось прочитать видео на этом Mac.')
    stat = path.stat()
    key = f'{version["id"]}-{lane}'
    inode = [stat.st_ino,stat.st_size,stat.st_mtime_ns]
    item = cache.get(key,{})
    checksum = item.get('hash') if item.get('inode')==inode else None
    if not checksum:
        checksum = sha(path)
        cache[key] = dict(hash=checksum,inode=inode)
    if lane=='film':
        require(checksum==version['sha'],'Локальная версия изменилась вне приложения. Синхронизация остановлена.')
    name=media_name(db,version['n'],position,label,lane,checksum)
    return dict(name=name,sha=checksum,size=stat.st_size)


def media_name(db,n,position,label,lane,checksum):
    title = re.sub(r'[\x00-\x1f/\\:]+',' ',db.title(n)).strip(' .')[:33]
    title = title.encode()[:95].decode(errors='ignore')
    text = 'Монтаж' if lane=='film' else 'С исходником'
    name = f'{position:02} · {title} · {label} · {text} · {checksum[:16]}.mp4'
    io.check_key('Видео/'+name)
    return name


def project_info(db, config):
    names = db.section_names()
    parts = [dict(n=n,title=db.title(n),team=names.get(n,'')) for n in sorted(db.sequence())]
    return verify_doc(dict(format=FORMAT,id=config['id'],title=db.PROJECT,parts=parts,
                           order=db.sequence(),generic=db.GENERIC))


def packet(db, config, cache, covers=False, captured=None):
    """No sqlite files, absolute paths, account data, provider IDs, CLI text or drafts."""
    public = project_info(db,config)
    order = public['order']
    active = {}
    files = []
    public['covers']={}
    with db.tx() as c:
        if captured is not None:
            captured.append(syncstate.generation(c,config))
        for index,n in enumerate(order):
            p = db.get(c,n)
            require(p['latest'],'Сначала дождитесь подготовки всех частей.')
            if p.get('cover'):
                token=p['cover']
                public['parts'][n]['cover']=token
                if token not in public['covers']:
                    public['covers'][token]=base64.b64encode(batches.cover_path(db,token).read_bytes()).decode('ascii')
            v = db.version(c,n,p['latest'])
            require(v['v']>0 and v['sha'],'Сначала закончите предварительный монтаж.')
            job = db.one(c,"SELECT state,kind,provider FROM jobs WHERE n=? AND state IN ('running','queued') ORDER BY state DESC,id LIMIT 1",(n,))
            active[n] = (v, p['approved']==p['latest'],job,p['provider'] or db.default_provider(c))
        ownership.read_owners(db,c,public)
        rows = db.select(c,"""SELECT x.n,x.lane,x.at,x.until,x.text,x.nonce,x.state,x.author,x.stamp,x.edited,x.refs,x.whole,v.v,v.sha,f.v AS done,f.sha AS done_sha
              FROM notes x JOIN versions v ON v.id=x.version LEFT JOIN versions f ON f.id=x.resolved
              WHERE x.nonce IS NOT NULL AND (x.author IS NOT NULL OR (x.id>? AND x.state IN ('sent','done')))
              ORDER BY x.id DESC LIMIT 3000""",(config['since'],))
    for index,n in enumerate(order):
        v,accepted,job,provider = active[n]
        pub = public['parts'][n]
        info = {k:v[k] for k in ('v','label','first','frames','raw_start','raw_frames','source','stamp')}
        if v.get('submitted_by'):
            info['by']=v['submitted_by']
        info.update(spans=json.loads(v['spans']or'[]'),summary=(v['summary']or'')[:1000])
        info['slides']=(db.MEDIA/f"{n:02}"/f"v{v['v']:03}"/'slide.json').is_file()
        if covers and v['poster']:
            pic=Path(v['poster'])
            if pic.is_file() and pic.stat().st_size<=100000:
                info['cover'] = base64.b64encode(pic.read_bytes()).decode('ascii')
        for lane in ('film','raw'):
            if lane=='raw' and not v['raw_frames']:
                continue
            descriptor = local_file(db,v,index+int(db.GENERIC),v['label'],lane,cache)
            files.append((descriptor,Path(v['path' if lane=='film' else 'raw'])))
            info[lane] = descriptor
        pub.update(version=verify_media(info),accepted=accepted,job=job,provider=provider)
    for r in references.unpack(rows):
        r['author'] = r['author'] or config['name']
        if r['state']=='removed':
            r['text']='Замечание снято'
            r.pop('refs',None)
    public['notes'] = rows
    return public,files


def configure(db, connection, name):
    with db.tx() as c:
        require(not db.one(c,"SELECT id FROM jobs WHERE state IN ('queued','running')"),
                'Завершите текущие задачи перед подключением проекта.')
        since = c.execute('SELECT COALESCE(MAX(id),0) FROM notes').fetchone()[0]
    return dict(connection,role='host',id=uuid.uuid4().hex,name=author(name),since=since,
                device=uuid.uuid4().hex,paused=False)


def init_tables(db):
    with db.tx(True) as c:
        c.execute('CREATE TABLE IF NOT EXISTS exchange(name TEXT PRIMARY KEY,content TEXT,sent INTEGER DEFAULT 0)')
        c.execute('CREATE TABLE IF NOT EXISTS objects(vid INTEGER PRIMARY KEY,metadata TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS received(name TEXT PRIMARY KEY)')


def note_fields(row,v):
    lane = row['lane']
    require(lane in ('film','raw'),'Неверная дорожка.')
    limit = v['frames'] if lane=='film' else v['raw_frames']
    at = valid_int(row['at'],limit-1)
    end = row.get('until')
    if end is not None:
        valid_int(end,limit,at+1)
    text = short_text(row['text'],6000).strip()
    require(text,'Замечание пустое.')
    nonce = row['nonce']
    require(isinstance(nonce,str) and re.fullmatch('[a-zA-Z0-9-]{8,90}',nonce),'Некорректный ключ правки.')
    return lane,at,end,text,nonce


def receive(db,config,doc,filename):
    """Import one submitted batch in a single transaction. Never accept jobs, approval or paths."""
    require(doc['id']==config['id'] and doc['format']==FORMAT and doc['batch']==POST.fullmatch(filename)[1],
            'Замечания относятся к другому проекту.')
    n=valid_int(doc['n'],499)
    who=author(doc['author'])
    require(type(doc['notes']) is list and 1<=len(doc['notes'])<=500,'Проверьте число замечаний.')
    with db.tx(True) as c:
        if c.execute('SELECT 1 FROM received WHERE name=?',(filename,)).fetchone():
            return False
        p=db.get(c,n)
        new=[]
        state='received' if config['role']=='peer' else 'draft'
        for row in doc['notes']:
            v=db.one(c,'SELECT * FROM versions WHERE n=? AND sha=? ORDER BY v=? DESC LIMIT 1',
                     (n,row['sha'],valid_int(row['v'],999999,1)))
            require(v,'Сначала синхронизируйте версию замечания.')
            lane,at,end,text,nonce=note_fields(row,v)
            src=db.source_for(v,lane,at,c)
            ins=c.execute("""INSERT OR IGNORE INTO notes(n,version,lane,at,until,src,text,stamp,nonce,author,whole,state)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (n,v['id'],lane,at,end,src,text,valid_int(row.get('stamp',0),10**16),nonce,who,int(row.get('whole')==1),state))
            if ins.rowcount:
                references.import_fields(c,row,nonce,v['id'])
                new.append(ins.lastrowid)
        c.execute('INSERT INTO received(name) VALUES(?)',(filename,))
        if not new:
            return False
        db.log(c,n,'note',f'{who} · правок {len(new)}. Можно выбрать в «Правках».',p['latest'])
        return False


def enqueue(db, config, c, n, ids):
    placeholders=','.join('?'*len(ids))
    notes=db.select(c,"""SELECT x.at,x.until,x.lane,x.text,x.nonce,x.whole,x.stamp,x.edited,x.refs,v.v,v.sha
               FROM notes x JOIN versions v ON v.id=x.version
               WHERE x.n=? AND x.state='draft' AND x.id IN ("""+placeholders+") ORDER BY x.id",[n,*ids])
    require(notes,'Сначала сохраните замечания.')
    batch=uuid.uuid4().hex
    doc=dict(format=FORMAT,id=config['id'],author=config['name'],n=n,batch=batch,notes=references.unpack(notes))
    data=io.encode(doc)
    require(len(data)<=io.LIMIT,'Отправьте меньше правок за один раз.')
    name=f'edit-{batch}-{io.digest(data)}.json'
    c.execute('INSERT INTO exchange(name,content) VALUES(?,?)',(name,data.decode()))
    c.executemany("UPDATE notes SET state='sending',author=? WHERE nonce=?",
                  [(config['name'],row['nonce']) for row in notes])
    db.log(c,n,'sent','Ждут синхронизации · '+str(len(notes)),db.get(c,n)['latest'])


def queue_batch(db, config, body):
    """Durably queue comments on the peer, including when its Mac is offline."""
    n=valid_int(body['n'],499)
    with db.tx(True) as c:
        p=db.get(c,n)
        require(p['latest']==body['version'],'Откройте свежую версию. Исходные таймкоды сохранятся.')
        ids=[r[0] for r in c.execute("SELECT id FROM notes WHERE n=? AND state='draft' AND author IS NULL ORDER BY id LIMIT 500",(n,))]
        enqueue(db,config,c,n,ids)
    return {}


def send_pending(db, remote, sync=None):
    with db.tx() as c:
        rows=db.select(c,'SELECT * FROM exchange WHERE sent=0 ORDER BY rowid')
    for row in rows:
        doc=json.loads(row['content'])
        references.send(db,remote,doc['notes'],sync)
        remote.write('Сессии/'+row['name'],doc)
        with db.tx(True) as c:
            c.execute('UPDATE exchange SET sent=1 WHERE name=?',(row['name'],))
            c.executemany("UPDATE notes SET state='delivered' WHERE nonce=? AND state='sending'",
                          [(r['nonce'],) for r in doc['notes']])
            c.execute('INSERT OR IGNORE INTO received(name) VALUES(?)',(row['name'],))
            db.log(c,doc['n'],'sent','Замечания на Диске. Монтаж можно начать в «Правках».')


def mirror_version(db,c,pub):
    """Only materialize metadata here. MP4 bytes arrive lazily when the viewer asks."""
    v=verify_media(pub['version'])
    n=pub['n']
    row=db.one(c,'SELECT * FROM versions WHERE n=? AND v=?',(n,v['v']))
    if row:
        require(row['sha']==v['film']['sha'],'Версии с одним номером отличаются. Текущая копия сохранена.')
        if v.get('by'):
            c.execute('UPDATE versions SET submitted_by=COALESCE(submitted_by,?) WHERE id=?',(author(v['by']),row['id']))
        return row['id']
    base=db.MEDIA/f'{n:03}'/f"v{v['v']:03}"
    base.mkdir(parents=True,exist_ok=True)
    file=base/'film.mp4'
    raw=base/'review.mp4' if v['raw_frames'] else None
    cover=base/'poster.jpg'
    if v.get('cover'):
        jpeg=base64.b64decode(v['cover'],validate=True)
        require(len(jpeg)<=100000 and jpeg.startswith(b'\xff\xd8'),'Неверная обложка.')
        cover.write_bytes(jpeg)
    else:
        prev=db.one(c,'SELECT poster FROM versions WHERE n=? ORDER BY v DESC LIMIT 1',(n,))
        if prev and Path(prev['poster']).is_file():
            cover.write_bytes(Path(prev['poster']).read_bytes())
    vid=c.execute("""INSERT INTO versions(n,v,label,path,first,frames,raw,raw_start,raw_frames,source,
                      spans,summary,sha,poster,stamp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (n,v['v'],v['label'],str(file),v['first'],v['frames'],str(raw) if raw else None,
                   v['raw_start'],v['raw_frames'],v['source'],enc(v['spans']),v['summary'],v['film']['sha'],
                   str(cover),valid_int(v['stamp'],10**16))).lastrowid
    meta={k:v.get(k) for k in ('film','raw','slides')}
    if v.get('by'):
        c.execute('UPDATE versions SET submitted_by=? WHERE id=?',(author(v['by']),vid))
    c.execute('INSERT INTO objects(vid,metadata) VALUES(?,?)',(vid,enc(meta)))
    db.log(c,n,'version','Получена версия '+v['label'],vid)
    return vid


def receive_stream(db,c,config,pub):
    """The host can change the approval boundary, never replace local work by number."""
    n=pub['n']
    seed=pub.get('stream')
    old=branches.stream(c,n)
    if not seed:
        if parallel.active(old):
            parallel.snapshot(db,c,pub,old)
        return bool(old)
    if old and json.loads(old['seed']).get('resumeOf') and seed.get('closed'):
        import revisions
        # A delayed approval snapshot must not undo the local explicit return.
        if json.loads(old['seed'])['resumeOf']==revisions.identity(n,dict(
                sha=seed['sha'],stamp=pub['version']['stamp']),dict(root=seed['root'],seed=enc(seed))):
            return True
    if old and old['root']==seed['root']:
        require(json.loads(old['seed'])==seed,'Изменилось начало ветки.')
        return True
    v=verify_media(pub['version'])
    if not old and seed.get('parallel') and db.get(c,n)['latest'] and not db.get(c,n)['approved']:
        # Linear cuts predate the journal. Rebuild them from verified versions
        # before replay, or a late guest would lose the publisher's side.
        parallel.start(db,c,config,n,seed,published_seed=seed)
        return True
    base=db.one(c,'SELECT * FROM versions WHERE n=? AND sha=?',(n,seed['sha']))
    if not base:
        require(v['film']['sha']==seed['sha'],'Не хватает исходной версии ветки.')
        number=max(v['v'],1+c.execute('SELECT COALESCE(MAX(v),0) FROM versions WHERE n=?',(n,)).fetchone()[0])
        vid=mirror_version(db,c,dict(n=n,version=dict(v,v=number)))
    else:
        vid=base['id']
    approved=vid if pub['accepted'] is True else None
    c.execute("UPDATE parts SET latest=?,approved=?,stage='',touched=? WHERE n=?",(vid,approved,now(),n))
    branches.reset(c,n,seed)
    return True


class ActiveBranches(Conflict):
    """Wait for a compatible publisher snapshot while retaining active work."""


def restore_exclusive(c,doc,has_operations):
    """An older publisher may resume after a one-off stream snapshot.

    Retire only unused, initial stream pointers. Keep editions, nodes, local
    notes and all versions. Never discard concurrent work or its ownership.
    """
    if any(p.get('stream') for p in doc['parts']) or not one(c,
            "SELECT 1 FROM streams WHERE json_extract(seed,'$.parallel') IS NULL AND json_extract(seed,'$.resumeOf') IS NULL"):
        return
    require(all('owner' in p for p in doc['parts']),'В проекте отсутствуют данные об участниках.')
    if (has_operations or one(c,'SELECT 1 FROM journal') or
            one(c,"SELECT 1 FROM nodes WHERE kind!='base'") or
            one(c,"SELECT 1 FROM jobs WHERE state IN ('queued','running')") or
            one(c,"SELECT 1 FROM seats WHERE pending!=''") or
            one(c,"SELECT 1 FROM requests WHERE state IN ('new','sent')")):
        raise ActiveBranches('Ветки сохранены. Для обмена синхронизируйте обновлённое приложение на основном Mac.')
    c.execute("DELETE FROM streams WHERE json_extract(seed,'$.parallel') IS NULL AND json_extract(seed,'$.resumeOf') IS NULL")


def remember_approvals(c,doc):
    """Old publishers registered a second completion date after downloading.

    All Macs must derive a reopen from that same receipt. Keep the editor's
    own creation time unchanged for display in history.
    """
    for pub in doc['parts']:
        if pub.get('accepted') is not True:
            continue
        v=pub['version']
        c.execute('''UPDATE versions SET publisher_stamp=? WHERE n=? AND sha=? AND local_archive=0
                     AND id=(SELECT approved FROM parts WHERE n=?)''',
                  (valid_int(v['stamp'],10**16),pub['n'],v['film']['sha'],pub['n']))


def apply_state(db,config,doc,has_operations=False,checkpoint=None):
    verify_doc(doc)
    require(doc['id']==config['id'] and len(doc['parts'])==len(db.sequence()),
            'Подключена другая папка. Проект сохранён.')
    with db.tx(True) as c:
        restore_exclusive(c,doc,has_operations)
        ownership.apply_grants(db,c,config,doc)
        icons=doc.get('covers',{})
        for key,image in icons.items():
            require(key==batches.save_cover(db,image),'Неверная обложка в проекте.')
        for pub in doc['parts']:
            n=pub['n']
            cover=pub.get('cover')
            require(cover is None or cover in icons,'Пропущена обложка.')
            local_owner=ownership.local(c,n)
            awaiting=local_owner and db.one(c,"SELECT id FROM requests WHERE kind='art' AND state IN ('new','sent')")
            if not awaiting:
                c.execute('UPDATE parts SET cover=? WHERE n=?',(cover,n))
            if receive_stream(db,c,config,pub):
                continue
            p=db.get(c,n)
            vid=mirror_version(db,c,pub)
            if p['latest']:
                if db.version(c,n,p['latest'])['v']>pub['version']['v']:
                    require(local_owner,'На Диске более старая версия.')
                    continue
            approved=vid if pub['accepted'] is True else None
            if (vid,approved)!=(p['latest'],p['approved']):
                c.execute("UPDATE parts SET latest=?,approved=?,stage='',touched=? WHERE n=?",
                          (vid,approved,now(),n))
        remember_approvals(c,doc)
        for r in doc['notes']:
            n=valid_int(r['n'],499)
            v=db.one(c,'SELECT * FROM versions WHERE n=? AND sha=? ORDER BY v=? DESC LIMIT 1',(n,r['sha'],r['v']))
            if not v:
                continue
            lane,at,end,text,nonce=note_fields(r,v)
            state={'removed':'removed','draft':'received','done':'done','sent':'sent'}.get(r['state'])
            require(state,'Неверный статус правки.')
            done=(db.one(c,'SELECT id FROM versions WHERE n=? AND sha=?',(n,r['done_sha'])) if r.get('done_sha') else
                  db.one(c,'SELECT id FROM versions WHERE n=? AND v=?',(n,r.get('done'))))
            src=db.source_for(v,lane,at,c)
            saved=c.execute("""INSERT INTO notes(n,version,lane,at,until,src,text,stamp,nonce,author,state,resolved,whole)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(nonce) DO UPDATE SET
                         state=excluded.state,resolved=excluded.resolved,text=excluded.text
                         WHERE notes.state NOT IN ('draft','done') AND (notes.state!='sent' OR notes.job IS NULL OR excluded.state='done')
                         AND notes.version=excluded.version""",
                      (n,v['id'],lane,at,end,src,text,valid_int(r['stamp'],10**16),nonce,author(r['author']),
                       state,done['id'] if done else None,int(r.get('whole')==1)))
            if saved.rowcount:
                references.import_fields(c,r,nonce,v['id'])
        if checkpoint is not None:
            cursor,digest=checkpoint
            syncstate.receipt(c,config,doc,cursor,digest,digest)
    atomic_json(db.DATA/'peer-state.json',doc)


def peer_status(db,data):
    path=db.DATA/'peer-state.json'
    if not path.is_file():
        return
    try:
        doc=verify_doc(load(path))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,Conflict):
        return  # Sync.pull recovers the cache from Drive.
    data['generic']=doc['generic'] is True
    data['sections']={p['n']:p['team'] for p in doc['parts'] if p.get('team')}
    data['order']=doc['order']
    with db.tx() as c:
        own={p['n'] for p in doc['parts'] if ownership.local(c,p['n'])}
        slides={r[0] for r in c.execute('SELECT vid,metadata FROM objects') if json.loads(r[1]).get('slides')}
        # A display name is not an identity. Offer one-click resubmission only
        # for unchanged notes in our own local outbox, including echoed notes.
        local_notes={r[0] for r in c.execute("""SELECT x.id FROM exchange e,json_each(e.content,'$.notes') r
            JOIN notes x ON x.nonce=json_extract(r.value,'$.nonce') AND x.n=json_extract(e.content,'$.n')
            JOIN versions v ON v.id=x.version AND v.sha=json_extract(r.value,'$.sha')
            WHERE x.job IS NULL AND x.state IN ('sending','delivered','received')
              AND x.author=json_extract(e.content,'$.author') AND x.text=json_extract(r.value,'$.text')
              AND x.lane=json_extract(r.value,'$.lane') AND x.at=json_extract(r.value,'$.at')
              AND x.until IS json_extract(r.value,'$.until') AND x.whole=json_extract(r.value,'$.whole')
              AND json(x.refs)=COALESCE(json_extract(r.value,'$.refs'),'[]')""")}
    for part in data['parts']:
        for z in part['notes']:
            if z['id'] in local_notes:
                z['ownDelivery']=True
        for v in part['versions']:
            v['slides']=v['id'] in slides or (db.MEDIA/f"{part['n']:02}"/f"v{v['v']:03}"/'slide.json').is_file()
        packet=doc['parts'][part['n']]
        if part['n'] not in own and packet.get('provider') in providers.NAMES:
            part['provider']=packet['provider']
        job=packet.get('job') or {}
        if part['n'] not in own and job.get('state') in ('running','queued') and job.get('kind') in ('edit','release','merge','publish'):
            status=job['state']
            provider=job.get('provider')
            part['jobs']=[dict(id=0,state=status,kind=job['kind'],provider=provider if provider in providers.NAMES else 'local',
                               detail='Монтаж на основном Mac' if status=='running' else 'В очереди на основном Mac')]
            part['state']='working' if status=='running' else 'queued'
        part['sent']=sum(x['state'] in ('sent','received','sending','delivered') for x in part['notes'])
        if part['sent'] and part['state']=='ready':
            part['state']='notes'
    data['active']=sum(p['state']=='working' for p in data['parts'])


def runner(ctx):
    return getattr(ctx, 'team', None)


class Sync:
    def __init__(self,ctx,cfg):
        self.ctx=ctx
        self.db=db=ctx.db
        self.cfg=cfg
        self.peer=cfg['role']=='peer'
        init_tables(db)
        ownership.install(db,cfg)
        if self.peer:
            try:
                cached=verify_doc(load(db.DATA/'peer-state.json'))
                if cached['id']==cfg['id']:
                    with db.tx(True) as c:
                        remember_approvals(c,cached)
            except (OSError,ValueError,TypeError,KeyError,AttributeError,Conflict):
                pass  # The first verified snapshot will supply missing receipts.
        self.wake=threading.Event()
        self.cycle=threading.Lock()
        self.path=db.DATA/'sync-state.json'
        try:
            self.state=load(self.path) if self.path.is_file() else {}
            if not isinstance(self.state,dict):self.state={}
        except (ValueError,OSError):
            self.state={}  # Checkpoints in SQLite survive a lost file cache.
        if self.state.get('project',cfg['id'])!=cfg['id']:
            self.state={}
        self.state['project']=cfg['id']
        self.cache=self.state.setdefault('cache',{})
        self.sent=self.state.setdefault('files',{})
        self.activity=''
        self.issue=''
        self.remote=io.Drive(cfg['folder']) if cfg.get('folder') else None
        self.media_locks=collections.defaultdict(threading.Lock)
        self.status_lock=threading.RLock()
        self.transfer=None
        self.last_audit=0
        self.stopping=False
        self.updating=False
        self.last_cycle=0
        syncstate.install(self)
        ctx.team=self

    def start(self):
        if self.ctx.start:
            t=threading.Thread(target=self.loop,daemon=True,name='sync-'+self.cfg['id'][:8])
            t.start()

    def loop(self):
        failures=0
        while self.ctx.team is self and not self.stopping:
            self.wake.clear()
            if not self.cfg['paused']:
                try:
                    self.sync()
                except Exception:
                    pass  # sync() recorded a failed attempt and retained all queued data.
            failures=min(failures+1,5) if self.issue else 0
            self.wake.wait((8,16,32,65,120)[failures-1] if failures else 20)

    def failed(self,exc):
        self.verified=False
        self.activity=''
        self.issue=(str(exc) if isinstance(exc,(Conflict,self.db.Conflict))
                    else 'Не удалось прочитать данные проекта. Копии на Mac сохранены.')
        if not isinstance(exc,(Conflict,self.db.Conflict)):
            LOG.warning('Cloud operation failed (%s)',type(exc).__name__)

    def status(self):
        auth=bool(self.cfg.get('mirror') or io.login_status()['authorized'])
        queued=syncstate.pending(self)
        fresh=bool(self.last_cycle and time.monotonic()-self.last_cycle<90)
        return dict(role=self.cfg['role'],name=self.cfg['name'],paused=self.cfg['paused'],
                    queued=queued,verified=bool(fresh and auth and self.verified and not queued and
                        not self.issue and not self.cfg['paused'] and not self.activity),
                    matched=syncstate.matches(self),transfer=self.transfer,fresh=fresh,
                    target='drive' if self.cfg.get('folder') else 'folder',
                    head=(self.state.get('head') or self.state.get('hash') or '')[:12],
                    published=self.state.get('published'),cursor=self.state.get('counter',0),
                    link=io.url_for(self.cfg),ready=bool(self.state.get('ready')),
                    last=self.state.get('last'),pending=self.activity,error=self.issue,
                    authorized=auth,
                    readyParts=self.state.get('readyParts',{}))

    def persist(self):
        atomic_json(self.path,self.state)

    def sync(self):
        if not self.cycle.acquire(blocking=False):
            return
        try:
            self.issue=''
            if self.cfg['paused'] or self.stopping or self.updating:
                self.verified=False
                return
            self.transfer=None
            self.activity='Проверяю обновления'
            self.check_media=self.audit or time.monotonic()-self.last_audit>=300
            self.audit=False
            remote=self.remote or io.storage(self.cfg)
            if self.peer:
                self.pull(remote)
            else:
                self.share(remote)
            syncstate.checked(self)
            if self.verified:
                self.last_cycle=time.monotonic()
                if self.check_media:self.last_audit=self.last_cycle
            elif self.check_media:
                self.audit=True
            self.persist()
        except Exception as exc:
            self.failed(exc)
            self.audit=True
            raise
        finally:
            self.activity=''
            if not self.issue:self.transfer=None
            self.cycle.release()

    def upload_video(self,remote,n,v,lane,meta,path):
        key='Видео/'+meta['name']
        index=1 if lane=='film' else 2
        total=2 if v['raw_frames'] else 1
        detail=dict(n=n,v=v['v'],lane=lane,index=index,total=total,size=meta['size'])
        label='монтаж' if lane=='film' else 'исходник'
        title=self.db.title(n)
        self.transfer=dict(detail,step='upload')
        self.activity=f'Загружаю {label} · {title} · {index}/{total}'
        def verifying(name):
            if name==key:
                self.transfer=dict(detail,step='verify')
                self.activity=f'Сверяю {label} · {title} · {index}/{total}'
        if isinstance(remote,io.Drive):remote.on_verify=verifying
        try:
            remote.put(key,path,meta['sha'])
        finally:
            if isinstance(remote,io.Drive):remote.on_verify=None
        self.sent[meta['name']]=meta['sha']
        self.persist()
        self.transfer=dict(detail,step='publish')
        self.activity='Публикую версию · '+title

    def suggestions(self,remote,rows):
        """Receive submitted notes on every Mac, independently of the publisher."""
        db=self.db
        with db.tx() as c:
            known={r[0] for r in c.execute('SELECT name FROM received')}
        for name in sorted(set(rows)-known):
            match=POST.fullmatch(name)
            if match is None or rows[name]>io.LIMIT:
                continue
            try:
                receive(db,self.cfg,remote.read('Сессии/'+name,match[2]),name)
            except io.TransferError:
                raise
            except (KeyError,ValueError,TypeError,Conflict,db.Conflict):
                self.issue='Есть замечание без подходящей версии. Остальные части продолжают синхронизацию.'

    def share(self,remote):
        import styleguide
        db=self.db
        first=not self.state.get('ready')
        if first:
            remote.prepare()
        if syncstate.deliver(self,remote):
            first=False
        if not first:
            rows=remote.listing('Сессии')
            history=syncstate.sequence(rows,HEAD)
            cursor=self.state.get('counter') or 0
            tip=self.state.get('head') or self.state.get('hash')
            if cursor:
                require(history and history[-1][:2]==(cursor,tip),
                        'История на Диске не совпала с основной. Сохранил локальные изменения, повторю проверку.')
            else:
                require(not history,'На Диске уже есть более новый снимок. Проверь основной Mac.')
            if self.check_media:
                if cursor:
                    latest=remote.read(syncstate.filename(cursor,tip),tip)
                else:
                    latest=remote.read(io.ROOT,self.state.get('head') or '')
                require(verify_doc(latest)['id']==self.cfg['id'],'Общая папка относится к другому проекту.')
                if self.persisted_cursor() is None:
                    # Import a confirmed legacy cursor only after checking Drive.
                    digest=io.digest(io.encode(latest))
                    with db.tx(True) as c:
                        syncstate.receipt(c,self.cfg,latest,cursor,digest,self.state.get('hash') or digest,0)
                    syncstate.restore(self,latest,cursor,digest,self.state.get('hash') or digest)
            styleguide.exchange(self,remote,rows)
            rows=branches.exchange(self,remote,rows) or rows
            ownership.inbound(self,remote,rows)
            self.suggestions(remote,rows)
        if not first and not self.issue:
            branches.close_requested(self)
        captured=[]
        doc,files=packet(db,self.cfg,self.cache,covers=first,captured=captured)
        if self.check_media and not first:
            for name in syncstate.audit_files(remote,doc,repair=True):
                self.sent.pop(name,None)
        references.send(db,remote,doc['notes'],self)
        mapping={entry['name']:(p['n'],p['version'],lane) for p in doc['parts']
                 for lane in ('film','raw') if (entry:=p['version'].get(lane))}
        for meta,path in files:
            if self.cfg['paused']:
                raise Conflict('Передача приостановлена.')
            if self.sent.get(meta['name'])==meta['sha']:
                continue
            self.upload_video(remote,*mapping[meta['name']],meta,path)
        # Posters in the bootstrap file are not part of the incremental state.
        normalized=json.loads(io.encode(doc)) if first else doc
        if first:
            for p in normalized['parts']:
                p['version'].pop('cover',None)
        checksum=io.digest(io.encode(normalized))
        if first or self.state.get('hash')!=checksum:
            syncstate.enqueue(self,doc,checksum,captured[0])
            syncstate.deliver(self,remote)
        else:
            syncstate.confirm(self,captured[0])
        if first:
            styleguide.exchange(self,remote,{})
        with db.tx() as c:
            if syncstate.generation(c,self.cfg)!=captured[0]:
                self.wake.set()

    def persisted_cursor(self):
        with self.db.tx() as c:
            return c.execute('SELECT cursor FROM drive_checkpoint WHERE project=?',(self.cfg['id'],)).fetchone()[0]

    def previous_states(self,remote,history,last):
        """Recover interrupted imports and the skipped tail on 0.1.2 peers."""
        path=self.db.DATA/'peer-state.json'
        try:
            saved=verify_doc(load(path))
            require(saved['id']==self.cfg['id'],'Локальная копия другого проекта.')
            if last:
                require(any(t==last and d==io.digest(io.encode(saved)) for t,d,_ in history),
                        'Обновляю копию снимка на этом Mac.')
        except (OSError,ValueError,TypeError,KeyError,AttributeError,Conflict):
            saved=None
        if not last:
            if not saved:
                yield 0,remote.read(io.ROOT)
            return
        with self.db.tx() as c:
            branched=bool(one(c,"SELECT 1 FROM streams WHERE json_extract(seed,'$.parallel') IS NULL AND json_extract(seed,'$.resumeOf') IS NULL"))
        if saved and self.persisted_cursor()==last and (not branched or any(p.get('stream') for p in saved['parts'])):
            return

        # Older clients saved the cursor and document but ignored media and
        # owners after a publisher returned to exclusive editing. Restore every
        # intermediate version so that time-coded notes keep their anchors.
        tail=[]
        for stamp,digest,name in reversed(history):
            if stamp>last:
                continue
            require(tail or stamp==last,'Жду доступ к истории проекта на Диске.')
            msg=remote.read('Сессии/'+name,digest)
            if not branched or any(p.get('stream') for p in msg['parts']):
                if not tail:
                    tail.append((stamp,msg))
                break
            tail.append((stamp,msg))
        require(tail,'Не удалось получить историю с Диска. Повторите синхронизацию.')
        yield from reversed(tail)

    def pull(self,remote):
        import styleguide
        db=self.db
        rows=remote.listing('Сессии')
        last=self.state.get('counter',0)
        history=syncstate.sequence(rows,HEAD)
        indexed={stamp:digest for stamp,digest,_ in history}
        tip=self.state.get('head')
        if last:
            require(last in indexed and (not tip or indexed[last]==tip or
                    self.state.get('counter')!=self.persisted_cursor()),
                    'Последний снимок ещё не виден на Диске. Сохранена локальная версия.')
        if self.check_media and not any(stamp>last for stamp in indexed):
            cache=remote.read(syncstate.filename(last,indexed.get(last,'')),indexed.get(last) or tip or '')
            require(verify_doc(cache)['id']==self.cfg['id'],'Общая папка относится к другому проекту.')
            syncstate.audit_files(remote,cache)
            if self.persisted_cursor() is None:
                # The old peer-state.json is only a cache. Re-read the tip
                # before attaching the new transaction receipt to legacy data.
                digest=io.digest(io.encode(cache))
                if (self.db.DATA/'peer-state.json').exists() and load(self.db.DATA/'peer-state.json')==cache:
                    with db.tx(True) as c:
                        syncstate.receipt(c,self.cfg,cache,last,digest,digest)
                    syncstate.restore(self,cache,last,digest,digest)
        has_operations=any(name.startswith('branch-') and branches.ENTRY.fullmatch(name) for name in rows)
        def snapshots():
            yield from self.previous_states(remote,history,last)
            for stamp,digest,name in history:
                if stamp>last:
                    yield stamp,remote.read('Сессии/'+name,digest)

        blocked=None
        previous=last
        prior_hash=indexed.get(last) or tip
        for stamp,msg in snapshots():
            digest=indexed.get(stamp) or io.digest(io.encode(msg))
            if stamp>last:
                syncstate.verify_link(msg,stamp,digest,previous,prior_hash)
                previous,prior_hash=stamp,digest
            if history and stamp==history[-1][0]:
                syncstate.audit_files(remote,msg)
            try:
                apply_state(db,self.cfg,msg,has_operations,checkpoint=(stamp,digest))
            except ActiveBranches as error:
                # A later publisher upgrade may already be in this listing.
                # Do not advance past an incompatible tip or send a stale edit.
                blocked=error
                continue
            blocked=None
            syncstate.restore(self,msg,stamp,digest,digest)
            self.state['published']=now()
            self.persist()
        if blocked:
            raise blocked

        styleguide.exchange(self,remote,rows)
        rows=branches.exchange(self,remote,rows) or rows
        self.suggestions(remote,rows)
        ownership.send(self,remote)
        send_pending(db,remote,self)

    def media(self,version,lane):
        if not self.peer or lane=='poster':
            return
        key='raw' if lane=='raw' else 'film'
        path=Path(version['raw' if key=='raw' else 'path'])
        with self.media_locks[(version['id'],key)]:
            if path.exists():
                return
            require(not version.get('local_archive'),'Подключи диск с локальным архивом версий.')
            require(not self.cfg['paused'],'Копии на Mac пока нет. Включите синхронизацию.')
            db=self.db
            with db.tx() as c:
                item=db.one(c,'SELECT metadata FROM objects WHERE vid=?',(version['id'],))
            meta=json.loads(item['metadata'])[key]
            (self.remote or io.storage(self.cfg)).download('Видео/'+meta['name'],path,meta['sha'],meta['size'])
            try:
                want=version['raw_frames']+version['raw_start'] if key=='raw' else version['frames']+version['first']
                require(db.probe(path)[0]>=want,'Неполная версия видео на Диске.')
            except Exception:
                path.unlink(missing_ok=True)
                raise Conflict('Не удалось проверить полученный клип.')
            if key=='film' and not Path(version['poster']).is_file():
                db.poster(path,min(version['frames']-1,36),Path(version['poster']))

    def adjust(self,body):
        if 'name' in body:
            self.cfg['name']=author(body['name'])
            with self.db.tx(True) as c:
                c.execute("INSERT OR REPLACE INTO preferences VALUES('actor',?)",(self.cfg['name'],))
        if 'pause' in body:
            self.cfg['paused']=body['pause'] is True
        self.audit=True
        self.verified=False
        atomic_json(self.db.DATA/SETTINGS,self.cfg)
        self.wake.set()
        return self.status()


def restore(ctx):
    cfg=ctx.db.DATA/SETTINGS
    if cfg.is_file():
        s=Sync(ctx,load(cfg))
        s.start()


def join(library,connection,name):
    doc=verify_doc(io.storage(connection).read(io.ROOT))
    with library.LOCK:
        for ctx in library.CASES.values():
            if runner(ctx) and ctx.team.cfg['id']==doc['id']:
                return {'id':ctx.key,'existing':True}
        # Only data comes from the remote. All identifiers, storage locations and roles are local.
        key=uuid.uuid4().hex
        root=library.HOME/key
        root.mkdir(mode=0o700)
        desk=Path(os.environ.get('PITCH_PROJECTS_DIR',Path.home()/'Desktop/Монтажная'))/(
            (library.safe(doc['title'],48) or 'Проект')+' · '+key[:6])
        desk.mkdir(mode=0o700,parents=True)
        parts=[dict(title=p['title']) for p in doc['parts']]
        cfg=dict(id=key,title=doc['title'],root=str(root),desk=str(desk),brief='',created=now(),
                 parts=parts,editFirst=False,assets=[],peer=True,teamOrder=doc['order'],teamGeneric=doc['generic'])
        atomic_json(root/'project.json',cfg)
        atomic_json(root/'import.json',dict(state='ready',done=len(parts),total=len(parts)))
        try:
            ctx=library.Context(key,library.STARTED)
            peer=dict(connection,id=doc['id'],name=author(name),role='peer',device=uuid.uuid4().hex,paused=False)
            sync=Sync(ctx,peer)
            digest=io.digest(io.encode(doc))
            apply_state(ctx.db,peer,doc,checkpoint=(0,digest))
            atomic_json(ctx.db.DATA/SETTINGS,peer)
            syncstate.restore(sync,doc,0,digest,digest)
            sync.persist()
        except BaseException:
            (root/'project.json').rename(root/'incomplete.json')
            raise
        library.CASES[key]=ctx
        sync.start()
    return {'id':key}


def target(body):
    if body.get('mirror'):
        path=Path(body['mirror'])
        require(path.is_absolute() and path.is_dir() and not path.is_symlink(),'Выберите папку в Finder.')
        return {'mirror':str(path.resolve())}
    return {'folder':io.folder_id(body.get('url'))}


def action(library,body):
    a=body['action']
    if a=='cloudStatus':
        return io.login_status(refresh=body.get('refresh') is True)
    if a=='cloudChallenge':
        return io.take_challenge()
    if a=='cloudLogin':
        return io.login()
    if a=='cloudJoin':
        try:
            return join(library,target(body),body.get('name'))
        except (ValueError,IndexError,KeyError,TypeError):
            raise Conflict('В этой папке нет читаемого проекта. Выберите папку с файлом Монтажная.json.')
    ctx=library.get(body.get('key'))
    if a=='cloudHost':
        connection=target(body)
        with LOCK:
            require(not runner(ctx) and not (ctx.db.BOARD or {}).get('peer'),'Папка уже подключена.')
            require(ctx.status()['state']=='ready','Сначала дождитесь подготовки видео.')
            store=io.storage(connection)
            require(store.empty(),'Выберите пустую папку для этого проекта. Для существующего проекта нажмите «Подключиться».')
            cfg=configure(ctx.db,connection,body.get('name'))
            atomic_json(ctx.db.DATA/SETTINGS,cfg)
            sync=Sync(ctx,cfg)
            sync.start()
            return sync.status()
    require(runner(ctx),'Папка ещё не подключена.')
    if a=='cloudSync':
        return ctx.team.adjust(body)
    raise Conflict('Неверное действие с облачным проектом.')
