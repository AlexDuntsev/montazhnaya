"""Crash-safe acknowledgements for the existing immutable Drive journal.

Only the publisher writes state-*.json. Other devices publish immutable events.
The database stays local. A receipt and its applied edits commit together.
"""
import json
import driveio as io
from reviewdb import Conflict, require, now

def install(sync):
    db, cfg = sync.db, sync.cfg
    with db.tx(True) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS drive_checkpoint(
            project TEXT PRIMARY KEY, changed INTEGER NOT NULL DEFAULT 1,
            confirmed INTEGER NOT NULL DEFAULT 0, cursor INTEGER, digest TEXT, content TEXT,
            body BLOB, checked INTEGER, published INTEGER, issue INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS drive_outbox(
            project TEXT PRIMARY KEY, cursor INTEGER NOT NULL, digest TEXT NOT NULL,
            content TEXT NOT NULL, body BLOB NOT NULL, generation INTEGER NOT NULL)""")
        c.execute("INSERT OR IGNORE INTO drive_checkpoint(project) VALUES(?)",(cfg['id'],))
        if not sync.peer:
            # Mark the exact transaction dirty, including edits made by a worker
            # while a multi-gigabyte file is being uploaded. Typing stays private.
            visible = "({0}.author IS NOT NULL OR {0}.state IN ('sent','done'))"
            def watch(table, kind, condition='1'):
                trigger='drive_dirty_'+table+'_'+kind.split()[0].lower()
                c.execute(f"""CREATE TRIGGER IF NOT EXISTS {trigger} AFTER {kind} ON {table}
                    WHEN {condition} BEGIN
                    UPDATE drive_checkpoint SET changed=changed+1; END""")
            for table,cols in [('parts','latest approved cover provider'),('seats','holder who epoch stage engine'),
                               ('jobs','kind state provider'),('streams','seed')]:
                changed=' OR '.join(f'NEW.{k} IS NOT OLD.{k}' for k in cols.split())
                watch(table,'UPDATE OF '+','.join(cols.split()),changed)
            watch('jobs','INSERT')
            watch('outcomes','INSERT')
            watch('notes','INSERT',visible.format('NEW'))
            watch('notes','UPDATE OF state,author,text,refs,resolved,edited',
                  visible.format('NEW')+' OR '+visible.format('OLD'))
        row=c.execute('SELECT * FROM drive_checkpoint WHERE project=?',(cfg['id'],)).fetchone()
    if row['cursor'] is not None:
        doc=json.loads(row['body'])
        require(io.digest(io.encode(doc))==row['digest'] and doc['id']==cfg['id'],
                'Повреждена контрольная точка Диска. Проект сохранён на Mac.')
        restore(sync,doc,row['cursor'],row['digest'],row['content'])
        if sync.peer:
            db.atomic_json(db.DATA/'peer-state.json',doc)
        sync.state.update(last=row['checked'],published=row['published'])
    sync.verified=False
    sync.audit=True

def generation(c,cfg):
    return c.execute('SELECT changed FROM drive_checkpoint WHERE project=?',(cfg['id'],)).fetchone()[0]

def parts(doc):
    return {str(p['n']):p['version']['v'] for p in doc['parts']}

def restore(sync,doc,cursor,digest,content):
    sync.state.update(ready=True,counter=cursor,head=digest,hash=content,readyParts=parts(doc))
    sync.state['readyHashes']={str(p['n']):p['version']['film']['sha'] for p in doc['parts']}

def receipt(c,cfg,doc,cursor,digest,content,gen=None):
    raw=io.encode(doc)
    require(doc['id']==cfg['id'] and io.digest(raw)==digest,'Снимок не прошёл проверку.')
    c.execute("""UPDATE drive_checkpoint SET cursor=?,digest=?,content=?,body=?,
                 confirmed=COALESCE(?,changed),published=? WHERE project=?""",
              (cursor,digest,content,raw,gen,now(),cfg['id']))

def confirm(sync,gen):
    with sync.db.tx(True) as c:
        c.execute("UPDATE drive_checkpoint SET confirmed=? WHERE project=?",(gen,sync.cfg['id']))

def checked(sync):
    good=not sync.issue and not sync.cfg['paused']
    sync.verified=good
    with sync.db.tx(True) as c:
        if good:
            stamp=now()
            c.execute("UPDATE drive_checkpoint SET checked=?,issue=0 WHERE project=?",
                      (stamp,sync.cfg['id']))
            sync.state.update(last=stamp,ready=True)
        else:
            c.execute("UPDATE drive_checkpoint SET issue=1 WHERE project=?",(sync.cfg['id'],))

def enqueue(sync,doc,content,gen):
    """Retain the exact bytes and name until a read-back matches, even on restart."""
    prior=sync.state.get('counter') or 0
    cursor=max(prior+1,now()) if sync.state.get('ready') else 0
    if cursor:
        doc=dict(doc,checkpoint=dict(schema=1,publisher=sync.cfg['device'],
                                    parent=prior,parentHash=(sync.state.get('head') or sync.state.get('hash')) if prior else ''))
    raw=io.encode(doc)
    require(len(raw)<=io.LIMIT,'Проект слишком большой для одного снимка.')
    with sync.db.tx(True) as c:
        c.execute("INSERT INTO drive_outbox VALUES(?,?,?,?,?,?)",
                  (sync.cfg['id'],cursor,io.digest(raw),content,raw,gen))

def filename(cursor,digest):
    return f'Сессии/state-{cursor:016}-{digest}.json' if cursor else io.ROOT

def deliver(sync,remote):
    with sync.db.tx() as c:
        row=sync.db.one(c,'SELECT * FROM drive_outbox WHERE project=?',(sync.cfg['id'],))
    if not row:
        return False
    doc=json.loads(row['body'])
    digest=row['digest']
    cursor=row['cursor']
    require(io.digest(io.encode(doc))==digest,'Изменилась локальная копия снимка Диска.')
    require(not sync.cfg['paused'],'Передача приостановлена.')
    if cursor:
        # A previous write may have succeeded just before the connection died.
        # Only the previous tip or this exact staged delivery may be present.
        import collaboration
        history=sequence(remote.listing('Сессии'),collaboration.HEAD)
        check=doc['checkpoint']
        actual=history[-1][:2] if history else (0,'')
        require(actual in ((check['parent'],check['parentHash']),(cursor,digest)),
                'На Диске другой снимок проекта. Оставил обе копии для сверки.')
    sync.activity='Передаю состояние проекта'
    remote.write(filename(cursor,digest),doc)
    # Both Drive.put and Mirror.put already verify the bytes at the destination.
    with sync.db.tx(True) as c:
        receipt(c,sync.cfg,doc,cursor,digest,row['content'],row['generation'])
        c.execute('DELETE FROM drive_outbox WHERE project=? AND digest=?',(sync.cfg['id'],digest))
    restore(sync,doc,cursor,digest,row['content'])
    sync.state['published']=now()
    sync.persist()
    return True

def sequence(rows,head):
    history=sorted((int(m[1]),m[2],name) for name in rows if (m:=head.fullmatch(name)))
    seen=set()
    for cursor,digest,name in history:
        require(cursor>0 and cursor not in seen,'На Диске две версии одного снимка. Обе сохранены, проверь основной Mac.')
        require(0<rows[name]<=io.LIMIT,'Снимок проекта ещё не полностью доступен на Диске.')
        seen.add(cursor)
    return history

def verify_link(doc,cursor,digest,previous,prior_hash,device=None):
    link=doc.get('checkpoint')
    if link is None:   # Older releases only have an immutable file name.
        return
    require(type(link) is dict and link.get('schema')==1,
            'Получен снимок нового формата. Обнови приложение.')
    require(type(link.get('parent')) is int and link['parent']==previous and cursor>previous,
            'На Диске пока видна только часть истории. Повторю проверку.')
    if prior_hash and previous:
        require(link.get('parentHash')==prior_hash,
                'История проекта разошлась. Сохранил обе версии, проверь основной Mac.')
    if device:
        require(link.get('publisher')==device,'Проект публикует другой основной Mac. Проверь подключение.')
    require(io.digest(io.encode(doc))==digest,'Снимок проекта не прошёл проверку.')

def pending(sync):
    db,cfg=sync.db,sync.cfg
    with db.tx() as c:
        row=c.execute('SELECT changed,confirmed FROM drive_checkpoint WHERE project=?',(cfg['id'],)).fetchone()
        n=int(not sync.peer and row[0]!=row[1])
        queued=c.execute('SELECT 1 FROM drive_outbox WHERE project=?',(cfg['id'],)).fetchone()
        if queued and not n:n=1
        for query in ("exchange WHERE sent=0","journal WHERE state='out'","requests WHERE state='new'",
                      "guide_changes WHERE remote=''"):
            n+=c.execute('SELECT count(*) FROM '+query).fetchone()[0]
        if sync.peer:
            n+=c.execute("""SELECT count(*) FROM handovers h JOIN jobs j ON j.output=h.vid
              WHERE j.kind='edit' AND j.state='done'
                AND NOT EXISTS (SELECT id FROM requests WHERE ref='v-'||h.vid)
                AND NOT EXISTS (SELECT 1 FROM nodes WHERE vid=h.vid AND kind IN ('cut','merge'))""").fetchone()[0]
    return n

def audit_files(remote,doc,repair=False):
    """Periodic availability audit. Previously verified media remain immutable."""
    names=remote.listing('Видео')
    absent=set()
    for p in doc['parts']:
        for lane in ('film','raw'):
            obj=p['version'].get(lane)
            if not obj:continue
            name=obj['name']
            if name not in names:absent.add(name)
            else:
                require(names[name]==obj['size'],'Размер файла на Диске изменился. Локальная версия сохранена.')
    require(not absent or repair,'На Диске не хватает видео. Жду передачи с основного Mac.')
    return absent


def matches(sync):
    # v02 is a display label. Two parallel cuts can have the same number.
    hashes=sync.state.get('readyHashes',{})
    with sync.db.tx() as c:
        result={str(n):edition for n,edition,digest in c.execute(
            'SELECT p.n,v.v,v.sha FROM parts p JOIN versions v ON v.id=p.latest')
                if digest and hashes.get(str(n))==digest}
        if sync.peer:
            # A verified event is available to other editors even while the
            # main Mac is asleep. Check identity, never just display numbers.
            for n,edition in c.execute("""SELECT p.n,v.v FROM parts p JOIN versions v ON v.id=p.latest
                 JOIN nodes a ON a.vid=v.id JOIN journal j ON j.id=a.id
                 WHERE j.state='seen' AND j.checksum IS NOT NULL AND json_extract(j.body,'$.version.film.sha')=v.sha"""):
                result[str(n)]=edition
        return result
