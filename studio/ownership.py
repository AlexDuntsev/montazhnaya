"""Local admission, activity, and compatibility with pre-branch review projects."""
import branches
import base64
import hashlib
import json
from pathlib import Path
import re
import threading
import uuid
import batches
import driveio as io
import providers
import references
from reviewdb import Conflict, require, now, enc, load, atomic_json, one, select

UUID=re.compile('[0-9a-f]{32}')
OP=re.compile(r'work-(\d{16})-([a-f0-9]{32})-([a-f0-9]{64})\.json')
OPS=('claim','release','cut','art','progress')


def install(db, cfg):
    if 'device' not in cfg:
        cfg['device']=uuid.uuid4().hex
        cfg.pop('auto',None)
        atomic_json(db.DATA/'collaboration.json',cfg)
    require(UUID.fullmatch(cfg['device']),'Не удалось определить эту монтажную.')
    with db.tx(True) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS seats(n INTEGER PRIMARY KEY, holder TEXT NOT NULL DEFAULT '',
                    who TEXT DEFAULT '', epoch INTEGER NOT NULL DEFAULT 0, pending TEXT DEFAULT '',
                    synced INTEGER DEFAULT 0, stage TEXT DEFAULT '', engine TEXT DEFAULT '', info TEXT DEFAULT '')''')
        c.execute('''CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,kind TEXT,body TEXT,
                    state TEXT DEFAULT 'new', stamp INTEGER, ref TEXT UNIQUE, detail TEXT DEFAULT '')''')
        c.execute('''CREATE TABLE IF NOT EXISTS outcomes(id TEXT PRIMARY KEY,device TEXT,ok INTEGER,detail TEXT,stamp INTEGER)''')
        c.execute('''CREATE TABLE IF NOT EXISTS handovers(vid INTEGER PRIMARY KEY,base INTEGER,plan TEXT)''')
        c.execute("INSERT OR REPLACE INTO preferences(key,value) VALUES('device',?)",(cfg['device'],))
        for n in db.sequence():
            c.execute('INSERT OR IGNORE INTO seats(n) VALUES(?)',(n,))
        # Older builds waited for a publisher reply. Preserve the audit record
        # and all edits, but never block the next explicit local selection.
        c.execute("""UPDATE seats SET pending='',info='' WHERE pending IN
                     (SELECT id FROM requests WHERE kind='claim' AND state IN ('new','sent'))""")
        c.execute("""UPDATE requests SET state='superseded'
                     WHERE kind='claim' AND state IN ('new','sent')""")
        # A local cut receipt identifies the actual editor even after a transfer.
        # Do not infer the sender from the current occupant or the note author.
        c.execute("""UPDATE versions SET submitted_by=(SELECT json_extract(r.body,'$.user')
                     FROM requests r WHERE r.kind='cut' AND r.ref='v-'||versions.id
                     AND json_extract(r.body,'$.version.film.sha')=versions.sha
                     AND json_extract(r.body,'$.base.n')=versions.n)
                     WHERE submitted_by IS NULL AND EXISTS (SELECT 1 FROM requests r
                     WHERE r.kind='cut' AND r.ref='v-'||versions.id)""")

    branches.install(db,cfg)


def identity(c):
    return one(c,"SELECT value FROM preferences WHERE key='device'")


def local(c,n):
    device=identity(c)
    if not device:
        return True
    s=one(c,'SELECT holder,pending FROM seats WHERE n=?',(n,))
    stream=branches.stream(c,n)
    owner=branches.ticket(stream,device['value']) if stream else s and s['holder']==device['value']
    return bool(s and owner and (not s['pending'] or branches.taking(c,s['pending'])))


def guard(c,n):
    require(local(c,n),'Нажмите «Взять в работу» или «Работать вместе».')


def approval(c,n):
    device=identity(c)
    if not device:
        return
    branches.approval(c,n)
    row=one(c,'SELECT holder,pending FROM seats WHERE n=?',(n,))
    require(row and not row['pending'] and row['holder'] in ('',device['value']),
            'Часть у соавтора. Утвердить её можно после передачи.')


def busy(c,n):
    return bool(one(c,"SELECT id FROM jobs WHERE n=? AND state IN ('running','queued')",(n,)))


def task(c,cfg,kind,data,ref=None):
    idx=uuid.uuid4().hex
    t=max(now(),c.execute('SELECT COALESCE(MAX(stamp),0)+1 FROM requests').fetchone()[0])
    payload=dict(project=cfg['id'],device=cfg['device'],user=cfg['name'],id=idx,
                 kind=kind,stamp=t,**data)
    require(len(io.encode(payload))<=io.LIMIT,'Отправьте меньше правок одновременно.')
    c.execute('INSERT INTO requests(id,kind,body,stamp,ref) VALUES(?,?,?,?,?)',(idx,kind,enc(payload),t,ref))
    return idx


def stamp(db,c,n):
    p=db.get(c,n)
    v=db.version(c,n,p['latest'])
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    return dict(n=n,epoch=seat['epoch'],v=v['v'],sha=v['sha'])


def checked(db,c,t,who=None):
    require(type(t) is dict and type(t.get('n')) is int and type(t.get('epoch')) is int,
            'Проверьте выбранные части.')
    n=t['n']
    p=db.get(c,n)
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    require(seat and seat['epoch']==t['epoch'],'Часть уже заняли или передали. Обновите список.')
    if who:
        require(seat['holder']==who or branches.progress_ok(c,n,who,t['epoch']),'Этой частью занимается другая монтажная.')
    require(stamp(db,c,n)==t,'Версия уже обновилась. Проверьте её перед выбором.')
    return p,seat


def transfer(db,c,kind,rows,device,name):
    require(kind in ('claim','release') and type(rows) is list and 0<len(rows)<=500,'Выберите части.')
    taking=kind=='claim'
    for ref in rows:
        p,s=checked(db,c,ref,None if taking else device)
        n=p['n']
        require(not p['busy'] and not busy(c,n),'Дождитесь окончания работ по этой части.')
        if taking:
            require(not p['approved'] and not s['holder'],'Часть уже занята или утверждена.')
        c.execute("""UPDATE seats SET epoch=epoch+1,holder=?,who=?,stage='',engine='',pending='',info='' WHERE n=?""",
                  (device if taking else '',name if taking else '',n))
        db.log(c,n,'info',name+(' берёт часть в работу.' if taking else ' освобождает часть.'),p['latest'])


def change(ctx,body):
    return branches.change(ctx,body)


def read_owners(db,c,doc):
    if not identity(c):
        return
    seats=select(c,'SELECT * FROM seats ORDER BY n')
    for s in seats:
        p=doc['parts'][s['n']]
        p['owner']=dict(device=s['holder'],name=s['who'],epoch=s['epoch'])
        stream=branches.stream(c,s['n'])
        if stream:
            p['stream']=json.loads(stream['seed'])
        if s['holder'] and not local(c,s['n']):
            p['remote']=dict(stage=s['stage'],engine=s['engine'])
    doc['ack']=select(c,'SELECT id,device,ok,detail FROM outcomes ORDER BY stamp DESC LIMIT 3000')


def view(ctx,data):
    db=ctx.db
    cfg=ctx.team.cfg
    with db.tx() as c:
        _view(c,cfg,data,ctx.peer)


def _view(c,cfg,data,peer):
    for s in select(c,'SELECT * FROM seats ORDER BY n'):
        p=data['parts'][s['n']]
        mine=s['holder']==cfg['device']
        p['owner']=dict(name=s['who'],epoch=s['epoch'],mine=mine,held=bool(s['holder']),
                        pending=bool(s['pending']),info=s['info'],
                        waiting=bool(peer and mine and s['synced']<next((v['v'] for v in p['versions'] if v['id']==p['latest']),0)))
        branches.describe_part(c,s['n'],p,cfg['device'])
        if not p['owner']['mine'] and s['holder'] and not p['jobs'] and s['stage'] in ('running','queued'):
            p['jobs']=[dict(id=0,state=s['stage'],kind='edit',provider=s['engine'] or 'local',
                            detail='Задача на Mac соавтора · '+s['who'])]
            p['state']='working' if s['stage']=='running' else 'queued'
    data['active']=sum(p['state']=='working' for p in data['parts'])


def apply_grants(db,c,cfg,doc):
    for p in doc['parts']:
        owner=p.get('owner',{})
        name,device,epoch=owner.get('name',''),owner.get('device',''),owner.get('epoch',0)
        n=p['n']
        require((not device or UUID.fullmatch(device)) and isinstance(name,str) and len(name)<=48 and
                type(epoch) is int and 0<=epoch<10**10,'Проверьте назначение части.')
        old=one(c,'SELECT * FROM seats WHERE n=?',(n,))
        if p.get('stream') or branches.stream(c,n):
            if old['epoch']==epoch and old['holder']==device:
                remote=p.get('remote',{})
                stage=remote.get('stage','')
                engine=remote.get('engine','')
                if stage in ('','running','queued') and engine in ('','local',*providers.NAMES):
                    c.execute('UPDATE seats SET stage=?,engine=? WHERE n=?',(stage,engine,n))
            continue
        require(old['epoch']<=epoch,'Устаревшее назначение части.')
        require(old['epoch']!=epoch or old['holder']==device,'Назначение изменилось без передачи.')
        if old['holder']==cfg['device'] and device!=old['holder']:
            require(old['pending'] and not busy(c,n),'Эта монтажная ещё не передала часть.')
        remote=p.get('remote',{})
        stage=remote.get('stage','')
        engine=remote.get('engine','')
        require(stage in ('','running','queued') and engine in ('','local',*providers.NAMES),'Некорректная сессия.')
        c.execute('UPDATE seats SET holder=?,who=?,epoch=?,synced=?,stage=?,engine=? WHERE n=?',
                  (device,name,epoch,p['version']['v'],stage,engine,n))
    for ack in doc.get('ack',[]):
        if ack.get('device')!=cfg['device']:
            continue
        r=one(c,"SELECT * FROM requests WHERE id=? AND state IN ('new','sent')",(ack['id'],))
        if not r:
            continue
        ok=ack.get('ok')==1
        detail=str(ack.get('detail',''))[:240]
        c.execute('UPDATE requests SET state=?,detail=? WHERE id=?',('ok' if ok else 'refused',detail,r['id']))
        for ref in json.loads(r['body']).get('targets',[]):
            n=ref['n']
            c.execute("UPDATE seats SET pending='',info=? WHERE n=? AND pending=?",
                      ('' if ok else detail,n,r['id']))
            db.log(c,n,'info' if ok else 'error',('Часть закреплена за этим Mac.' if r['kind']=='claim'
                   else 'Часть передана.') if ok else detail,db.get(c,n)['latest'])
        if not ok and r['kind'] not in ('claim','release','progress'):
            msg=json.loads(r['body'])
            for ref in msg.get('targets',[msg.get('base')]):
                if ref:
                    c.execute('UPDATE seats SET info=? WHERE n=?',(detail,ref['n']))


def queue_cut(c,job,vid,base,plan,slides):
    """Persist publication with the new cut. Only structured edit data crosses machines."""
    if not identity(c):
        return
    c.execute('INSERT INTO handovers(vid,base,plan) VALUES(?,?,?)',(vid,base,enc(dict(plan=plan,slides=slides))))


def mirror_releases(sync,doc):
    """Clear a pre-upgrade grant on the old publisher after an explicit release."""
    device=sync.cfg['device']
    targets=[p for p in doc['parts'] if not p.get('stream') and p.get('owner',{}).get('device')==device]
    if not targets:
        return
    with sync.db.tx(True) as c:
        for p in targets:
            n=p['n']
            s=branches.stream(c,n)
            if not s or branches.ticket(s,device):
                continue
            epoch=p['owner']['epoch']
            ref=f'release-{n}-{epoch}'
            if one(c,'SELECT 1 FROM requests WHERE ref=?',(ref,)):
                continue
            if not one(c,"""SELECT 1 FROM journal j,json_each(j.body,'$.targets') t
                        WHERE j.kind='release' AND j.state='seen' AND json_extract(j.body,'$.device')=?
                          AND json_extract(t.value,'$.n')=? AND json_extract(t.value,'$.root')=?""",
                       (device,n,s['root'])):
                continue
            target=dict(n=n,epoch=epoch,v=p['version']['v'],sha=p['version']['film']['sha'])
            task(c,sync.cfg,'release',dict(targets=[target]),ref=ref)


def local_cuts(sync,remote):
    import collaboration as co
    db=sync.db
    doc=load(db.DATA/'peer-state.json')
    mirror_releases(sync,doc)
    with db.tx() as c:
        versions=select(c,"""SELECT h.base,h.vid,h.plan,j.id AS task FROM handovers h
                    JOIN jobs j ON j.output=h.vid AND j.kind='edit' AND j.state='done'
                    WHERE NOT EXISTS (SELECT id FROM requests WHERE ref='v-'||h.vid)
                      AND NOT EXISTS (SELECT 1 FROM nodes WHERE vid=h.vid AND kind IN ('cut','merge'))
                    ORDER BY h.vid""")
    for item in versions:
        with db.tx() as c:
            v=one(c,'SELECT * FROM versions WHERE id=?',(item['vid'],))
            n=v['n']
            basis=db.version(c,n,item['base'])
            s=one(c,'SELECT * FROM seats WHERE n=?',(n,))
            epoch=s['epoch']
            stream=branches.stream(c,n)
            if stream:
                # A peer may join between registration and upload. The
                # 'published' node rebuilt by parallel.start is local history,
                # not proof of delivery. Keep the publisher's original grant,
                # never the replayed roster's newer epoch.
                seed=json.loads(stream['seed'])
                pub=doc['parts'][n]
                grant=pub.get('owner',{})
                if (not seed.get('parallel') or pub.get('stream') or pub.get('accepted')
                        or seed['owner']!=sync.cfg['device'] or grant.get('device')!=seed['owner']
                        or grant.get('epoch')!=seed['epoch'] or pub['version']['v']!=basis['v']
                        or pub['version']['film']['sha']!=basis['sha'] or not one(c,
                        "SELECT 1 FROM nodes WHERE root=? AND vid=? AND kind='published'",
                        (stream['root'],v['id']))):
                    continue
                epoch=seed['epoch']
            elif not local(c,n):
                continue
            ref=dict(n=n,v=basis['v'],sha=basis['sha'],epoch=epoch)
            notes=select(c,"""SELECT x.at,x.until,x.lane,x.text,x.nonce,x.whole,x.author,x.stamp,x.edited,x.refs,v.v,v.sha
                    FROM notes x JOIN versions v ON v.id=x.version WHERE x.job=?""",(item['task'],))
        for row in references.unpack(notes):
            row['author']=row['author'] or sync.cfg['name']
        references.send(db,remote,notes,sync)
        index=doc['order'].index(n)+int(doc['generic'])
        info={key:v[key] for key in ('v','label','first','frames','source','raw_start','raw_frames','stamp','summary')}
        # A profile rename during upload must not change who submitted
        # the cut. For a pre-upgrade local render, record the actual sender.
        info['by']=co.author(v.get('submitted_by') or sync.cfg['name'])
        meta=json.loads(item['plan'])
        info.update(slides=meta['slides'],spans=json.loads(v['spans'] or '[]'))
        for lane in ('film','raw'):
            if lane=='raw' and not v['raw_frames']:
                continue
            desc=co.local_file(db,v,index,v['label'],lane,sync.cache)
            key=desc['name']
            info[lane]=desc
            if sync.sent.get(key)==desc['sha']:
                continue
            if sync.cfg['paused']:
                raise Conflict('Передача остановлена.')
            sync.activity='Передаю '+v['label']+' · '+db.title(n)
            remote.put('Видео/'+key,Path(v['path' if lane=='film' else 'raw']),desc['sha'])
            sync.sent[key]=desc['sha']
            sync.persist()
        with db.tx(True) as c:
            c.execute('UPDATE versions SET submitted_by=COALESCE(submitted_by,?) WHERE id=?',(info['by'],v['id']))
            task(c,dict(sync.cfg,name=info['by']),'cut',
                 dict(base=ref,version=co.verify_media(info),notes=notes,plan=meta['plan']),ref='v-'+str(v['id']))


def queue_art(ctx,c,selected,token):
    encoded=base64.b64encode(batches.cover_path(ctx.db,token).read_bytes()).decode() if token else None
    return task(c,ctx.team.cfg,'art',dict(targets=[stamp(ctx.db,c,n) for n in selected],image=encoded))


def progress(sync):
    # A heartbeat never asks a different Mac to perform work.
    with sync.db.tx(True) as c:
        for s in select(c,"""SELECT * FROM seats WHERE holder=? AND pending=''
                           AND NOT EXISTS (SELECT 1 FROM streams WHERE streams.n=seats.n)""",(sync.cfg['device'],)):
            n=s['n']
            j=one(c,"SELECT state,provider FROM jobs WHERE n=? AND state IN ('running','queued') AND kind='edit' ORDER BY id LIMIT 1",(n,))
            stage,engine=(j['state'],j['provider']) if j else ('','')
            k='progress-'+str(n)
            val=enc([s['epoch'],stage,engine])
            old=one(c,'SELECT value FROM preferences WHERE key=?',(k,))
            if (not old and not stage) or old and old['value']==val:
                continue
            c.execute('INSERT OR REPLACE INTO preferences VALUES(?,?)',(k,val))
            task(c,sync.cfg,'progress',dict(n=n,epoch=s['epoch'],stage=stage,engine=engine))


def send(sync,remote):
    progress(sync)
    local_cuts(sync,remote)
    db=sync.db
    with db.tx() as c:
        rows=select(c,"SELECT * FROM requests WHERE state='new' ORDER BY stamp")
    for r in rows:
        if sync.cfg['paused']:
            return
        msg=json.loads(r['body'])
        name=f"work-{r['stamp']:016}-{r['id']}-{io.digest(io.encode(msg))}.json"
        sync.activity='Передаю изменения'
        remote.write('Сессии/'+name,msg)
        with db.tx(True) as c:
            c.execute("UPDATE requests SET state='sent' WHERE id=? AND state='new'",(r['id'],))


def result(c,msg,ok=True,text=''):
    c.execute('INSERT OR IGNORE INTO outcomes VALUES(?,?,?,?,?)',(msg['id'],msg['device'],int(ok),text[:225],now()))


def checked_suggestions(db,c,n,msg,vid):
    import collaboration as co
    rows=msg['notes']
    require(type(rows) is list and len(rows)<=500,'Не удалось сопоставить замечания.')
    for row in rows:
        v=one(c,'SELECT * FROM versions WHERE n=? AND v=? AND sha=?',(n,row['v'],row['sha']))
        require(v,'Не найдена версия замечания.')
        lane,at,end,text,nonce=co.note_fields(row,v)
        old=one(c,'SELECT * FROM notes WHERE nonce=?',(nonce,))
        if old:
            require(old['version']==v['id'] and old['author'] and old['state'] not in ('sent','done'),
                    'Изменился статус замечания. Передайте свою версию повторно.')
            c.execute("UPDATE notes SET state='done',resolved=? WHERE id=? AND state!='removed'",(vid,old['id']))
        else:
            c.execute("""INSERT INTO notes(n,version,lane,at,until,src,text,stamp,nonce,author,state,resolved,whole)
                   VALUES(?,?,?,?,?,?,?,?,?,?,'done',?,?)""",
                      (n,v['id'],lane,at,end,db.source_for(v,lane,at,c),text,co.valid_int(row.get('stamp',0),10**16),nonce,co.author(row['author']),
                       vid,int(row.get('whole')==1)))
            references.import_fields(c,row,nonce,v['id'])


def record_cut(db,c,msg,vid,base):
    n=msg['base']['n']
    require(one(c,'SELECT latest FROM parts WHERE n=?',(n,))['latest']==base,'Изменилась версия.')
    checked(db,c,msg['base'],msg['device'])
    checked_suggestions(db,c,n,msg,vid)
    c.execute("UPDATE seats SET stage='',engine='' WHERE n=?",(n,))
    c.execute('INSERT INTO handovers VALUES(?,?,?)',(vid,base,enc(dict(plan=msg['plan'],slides=msg['version'].get('slides',False)))))
    result(c,msg)


def import_cut(sync,remote,msg):
    import collaboration as co
    import portable
    db=sync.db
    with db.tx() as c:
        p,s=checked(db,c,msg['base'],msg['device'])
        n=p['n']
        require(not p['approved'] and not busy(c,n) and not p['busy'],'Версия уже принята или обрабатывается.')
        base=db.version(c,n,p['latest'])
    v=co.verify_media(msg['version'])
    require(base['v']<v['v']<=base['v']+100 and v['label']==f"v{v['v']:02}" and v['first']==0 and
            v['source']==base['source'] and v['raw_frames']==base['raw_frames'] and
            (not v['raw_frames'] or v['raw_start']==v['frames']),'Проверьте границы полученного монтажа.')
    require(v['film']['sha']!=base['sha'],'На Диске нет нового монтажа.')
    plan=portable.validate(msg['plan'],base)
    require(sum(s['b']-s['a'] for s in plan['shots'])==v['frames'],'Длительность не совпадает с проектом.')
    require(v['spans']==portable.remap(base,plan),'Карта исходника не соответствует монтажу.')
    msg['plan']=plan
    # Stage in a new directory. Neither file names nor executable code are taken from the sender.
    stage=db.DATA/'receipts'/'incoming'/msg['id']
    stage.mkdir(mode=0o700,parents=True,exist_ok=True)
    pos=db.sequence().index(n)+int(db.GENERIC)
    for lane in ('film','raw'):
        if lane not in v:
            continue
        meta=v[lane]
        filename=co.media_name(db,n,pos,v['label'],lane,meta['sha'])
        require(meta['name']==filename,'Не удалось проверить имя видео.')
        path=stage/(lane+'.mp4')
        sync.activity='Получаю монтаж · '+db.title(n)
        if not path.is_file() or db.sha(path)!=meta['sha']:
            remote.download('Видео/'+filename,path,meta['sha'],meta['size'])
        target=v['frames']+(v['raw_frames'] if lane=='raw' else 0)
        require(db.probe(path)==(target,1920,1080),'Повреждено видео участника. Прежняя версия сохранена.')
        sync.sent[filename]=meta['sha']
    with db.tx() as c:
        checked(db,c,msg['base'],msg['device'])
    ch=dict(a=v['frames'],b=v['frames']+v['raw_frames'],src=v['source'],spans=v['spans'],slides=v.get('slides') is True)
    raw=stage/'raw.mp4' if v['raw_frames'] else None
    vid=db.register(n,v['v'],v['label'],stage/'film.mp4',v['summary'][:800],raw,ch if raw else None,
                    transfer=msg,portable_plan=plan)
    if raw:
        portable.save_desktop(db,n,base,raw,v['label'])
    for k in ('film.mp4','raw.mp4'):
        (stage/k).unlink(missing_ok=True)
    return vid


def inbound(sync,remote,listing):
    import collaboration as co
    db=sync.db
    with db.tx() as c:
        seen={r[0] for r in c.execute('SELECT id FROM outcomes')}
    for name in sorted(listing):
        m=OP.fullmatch(name)
        if not m or m[2] in seen or listing[name]>io.LIMIT:
            continue
        msg=remote.read('Сессии/'+name,m[3])
        if msg.get('project')!=sync.cfg['id'] or msg.get('id')!=m[2] or not UUID.fullmatch(str(msg.get('device',''))):
            sync.issue='Сообщение относится к другому проекту.'
            continue
        kind=msg.get('kind')
        try:
            require(kind in OPS and msg['device']!=sync.cfg['device'],'Неверное назначение части.')
            who=co.author(msg['user'])
            if kind=='cut':
                if branches.legacy_cut(sync,remote,msg):
                    with db.tx(True) as c:
                        result(c,msg)
                else:
                    import_cut(sync,remote,msg)
            else:
                with db.tx(True) as c:
                    if kind in ('claim','release'):
                        require(not any(branches.stream(c,t['n']) for t in msg['targets']),
                                'Обновите Монтажную до 0.1.1. Распределение теперь работает напрямую через Диск.')
                        transfer(db,c,kind,msg['targets'],msg['device'],who)
                    elif kind=='art':
                        token=batches.save_cover(db,msg['image'])
                        require(type(msg['targets']) is list and 0<len(msg['targets'])<=500,'Проверьте выбор.')
                        for ref in msg['targets']:
                            p,s=checked(db,c,ref,msg['device'])
                            c.execute('UPDATE parts SET cover=? WHERE n=?',(token,p['n']))
                            db.log(c,p['n'],'info',who+' обновляет обложку.',p['latest'])
                    elif kind=='progress':
                        s=one(c,'SELECT * FROM seats WHERE n=?',(msg['n'],))
                        if s and s['holder']==msg['device'] and s['epoch']==msg['epoch']:
                            require(msg['stage'] in ('','running','queued') and msg['engine'] in ('','local',*providers.NAMES),
                                    'Некорректное состояние сессии.')
                            c.execute('UPDATE seats SET stage=?,engine=? WHERE n=?',(msg['stage'],msg['engine'],msg['n']))
                    result(c,msg)
        except (KeyError,ValueError,TypeError,IndexError,Conflict,db.Conflict) as exc:
            if isinstance(exc,io.TransferError):
                raise
            with db.tx(True) as c:
                result(c,msg,False,str(exc) if isinstance(exc,(Conflict,db.Conflict)) else 'Не удалось прочитать запрос. Повторите выбор.')
        seen.add(msg['id'])
