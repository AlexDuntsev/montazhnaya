"""Atomic selections. Never pick up another author's unfinished feedback as a side effect."""
from pathlib import Path
import base64
import hashlib
import io
import re
import uuid

import av
import branches
import json
import ownership
from reviewdb import Conflict, require, enc, now


def cover_path(db,token):
    require(type(token) is str and re.fullmatch('[a-f0-9]{64}',token),'Неверная обложка.')
    return db.DATA/'covers'/(token+'.jpg')


def save_cover(db,data):
    if data is None:
        return None
    require(type(data) is str and 0<len(data)<=230000,'Выберите один кадр или изображение.')
    try:
        raw = base64.b64decode(data,validate=True)
        require(raw.startswith(b'\xff\xd8') and raw.endswith(b'\xff\xd9'),'Нужен файл JPEG.')
        with av.open(io.BytesIO(raw),format='mjpeg') as source:
            video=source.streams.video[0]
            require((video.width,video.height)==(640,360),'Нужен кадр формата 16 на 9.')
            next(source.decode(video=0))
    except (ValueError, StopIteration, IndexError, av.error.FFmpegError) as error:
        raise Conflict('Не удалось прочитать обложку.') from error
    key=hashlib.sha256(raw).hexdigest()
    dest=cover_path(db,key)
    dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not dest.is_file():
        temp=dest.with_name('.'+uuid.uuid4().hex)
        temp.write_bytes(raw)
        temp.replace(dest)
    return key


def dispatch_received(ctx, body):
    """Only queue individually reviewed incoming notes, preserving unrelated drafts."""
    db = ctx.db
    rows = body.get('selection')
    require(ctx.team and type(rows) is list and 0 < len(rows) <= 500,
            'Выберите правки к своим частям.')
    tasks = {}
    seen = set()
    with db.tx(True) as c:
        for x in rows:
            require(type(x) is dict and type(x.get('id')) is int and x['id'] not in seen,
                    'Обновите список входящих правок.')
            seen.add(x['id'])
            note = db.one(c,"""SELECT x.n,x.version,x.nonce,x.text,x.refs,p.latest,p.approved
                          FROM notes x JOIN parts p ON p.n=x.n
                          WHERE x.id=? AND x.state IN ('draft','received','delivered','sending')
                          AND x.author IS NOT NULL AND x.job IS NULL""",(x['id'],))
            require(note and not note['approved'] and note['latest']==x.get('latest') and
                    note['version']==x.get('version') and note['nonce']==x.get('nonce') and note['text']==x.get('text')
                    and json.loads(note['refs'])==x.get('refs',[]),
                    'Правка или версия изменилась. Откройте входящие заново.')
            n=note['n']
            if n not in tasks:
                tasks[n]=db.export_job(c,n,note['latest'])
                db.log(c,n,'sent','В монтаж переданы выбранные правки команды.',note['latest'])
            c.execute("UPDATE notes SET state='sent',job=? WHERE id=?",(tasks[n],x['id']))
    if ctx.jobs:
        ctx.jobs.kick()
    ctx.team.wake.set()
    return dict(count=len(rows),queued=len(tasks))


def apply(ctx,body):
    db=ctx.db
    targets=body.get('targets')
    kind=body.get('kind')
    require(type(targets) is list and 1<=len(targets)<=500,'Выберите один или несколько фрагментов.')
    require(kind in ('cover','resetCover','instruction','caption'),'Неверный тип правки.')
    batch=body.get('batch')
    require(type(batch) is str and re.fullmatch('[a-zA-Z0-9-]{8,75}',batch),'Обновите окно правок.')
    change_cover=kind in ('cover','resetCover')
    if change_cover:
        require(kind!='cover' or body.get('jpeg'),'Выберите изображение.')
        token=save_cover(db,body['jpeg']) if kind=='cover' else None
    else:
        text=db.safe_text(body.get('text'))
        if kind=='caption':
            where={'top':'сверху','bottom':'снизу','corner':'справа сверху'}.get(body.get('placement'))
            span={'whole':'на протяжении всего фрагмента','first':'на первые 3 секунды',
                  'last':'на последние 3 секунды'}.get(body.get('span'))
            require(where and span and len(text)<=180,'Проверьте подпись, позицию и время.')
            text=f'Добавь подпись «{text}» {where} {span}. Не закрывай лица, слайды и субтитры. Остальное сохрани.'
    send=body.get('send') is True
    entries={'claim':[],'join':[]}
    for t in targets:
        require(type(t) is dict,'Проверьте выбранные части.')
        if 'enter' in t:
            require(ctx.team and not change_cover and t['enter'] in ('claim','join'),
                    'Для общей правки можно взять часть или подключиться вместе.')
            entries[t['enter']].append(t)
    queued=0
    selected=set()
    with db.tx(True) as c:
        if c.execute('SELECT 1 FROM batches WHERE id=?',(batch,)).fetchone():
            return dict(count=len(targets),repeat=True)
        if send:
            for mode,rows in entries.items():
                if rows:
                    branches.change(ctx,dict(mode=mode,targets=rows),transaction=c)
        for t in targets:
            n,vid=t['n'],t['version']
            require(type(n) is int and type(vid) is int and n not in selected,'Проверьте выбор фрагментов.')
            selected.add(n)
            p=db.get(c,n)
            require(p['latest']==vid,'В одном из фрагментов уже новая версия. Обновите список.')
            # Like an individual draft, an unsent batch stays private and
            # doesn't reserve parts or start sessions on other Macs.
            if ctx.team and (send or change_cover or 'enter' not in t) and (ctx.peer or not p['approved'] or not change_cover):
                ownership.guard(c,n)
            if change_cover:
                c.execute('UPDATE parts SET cover=? WHERE n=?',(token,n))
                db.log(c,n,'info','Обложка обновлена.' if token else 'Возвращён кадр из монтажа.',vid)
                continue
            require(not p['approved'],'Одна из частей уже утверждена. Снимите её с выбора.')
            nonce=batch+'-'+str(n)
            note=c.execute("""INSERT INTO notes(n,version,lane,at,text,stamp,nonce,whole)
                              VALUES(?,?,'film',0,?,?,?,1)""",(n,vid,text,now(),nonce)).lastrowid
            if send:
                jid=db.export_job(c,n,vid)
                c.execute("UPDATE notes SET state='sent',job=? WHERE id=?",(jid,note))
                queued+=1
            db.log(c,n,'sent' if send else 'note','Общая правка · '+str(len(targets))+' фрагм.',vid)
        if ctx.peer and change_cover:
            ownership.queue_art(ctx,c,selected,token)
        c.execute('INSERT INTO batches(id) VALUES(?)',(batch,))
    if queued and ctx.jobs:
        ctx.jobs.kick()
    if ctx.team and (queued or change_cover):
        ctx.team.wake.set()
    return dict(count=len(targets),queued=queued)
