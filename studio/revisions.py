"""Reversible local actions. Never submit comments or invoke an editing agent."""
import json
from pathlib import Path
import subprocess
import uuid

import branches
import driveio
import ownership
import parallel
import portable
from reviewdb import enc, one, require, select

MOTION = Path(__file__).parent / 'web' / 'motion'
EFFECTS = {
    'ring':'Обводка', 'arrow':'Стрелка', 'underline':'Подчёркивание', 'target':'Фокус',
    'impact':'Вспышка', 'bolt':'Молния', 'sparkle':'Искры', 'question':'Что?!',
    'plus':'Плюс один', 'confetti':'Конфетти',
}


def animation(spec, length):
    require(type(spec) is dict and set(spec)=={'effect','start','frames','x','y','size'}
            and type(spec['effect']) is str and spec['effect'] in EFFECTS
            and all(type(spec[k]) is int for k in spec if k!='effect'),
            'Выбери анимацию из библиотеки.')
    size=spec['size']
    x,y=spec['x'],spec['y']
    require(0<=spec['start'] and 6<=spec['frames']<=180 and spec['start']+spec['frames']<=length,
            'Выбери отрезок от 6 до 180 кадров в пределах монтажа.')
    require(90<=size<=960 and not (size%2 or x%2 or y%2) and
            0<=x<=1920-size and 0<=y<=1080-size,'Помести анимацию внутри кадра.')
    return spec


def identity(n,v,s):
    """Fence each approval independently, even when the approved footage is identical."""
    seed=json.loads(s['seed']) if s else {}
    if seed.get('closed') and not seed.get('legacyApproval'):
        return s['root']
    stamp=v.get('publisher_stamp')
    return driveio.digest(driveio.encode(['published/1',n,v['sha'],v['stamp'] if stamp is None else stamp]))[:32]


def next_seed(n,v,s):
    previous=identity(n,v,s)
    root=driveio.digest(driveio.encode(['rework/1',n,previous,v['sha']]))[:32]
    seed=json.loads(s['seed']) if s else {}
    return dict(root=root,owner='',name='',epoch=0,sha=v['sha'],closed=False,
                edition=seed['edition'] if seed.get('closed') else v['v'],resumeOf=previous)


def busy(c,n):
    return one(c,"""SELECT 1 FROM jobs WHERE (n=? OR kind='merge') AND
                (state='running' OR (state='queued' AND kind IN ('edit','resolve','restore')))""",(n,))


def open_part(db,c,n,v,seed,who):
    c.execute("UPDATE jobs SET state='cancelled' WHERE state='queued' AND "
              "((n=? AND kind IN ('release','publish')) OR kind='merge')",(n,))
    c.execute("UPDATE parts SET approved=NULL,stage='' WHERE n=?",(n,))
    if seed:
        branches.reset(c,n,seed)
    db.log(c,n,'info',who+' · '+v['label']+' снова в работе. Прежняя версия сохранена.',v['id'])


def receive(db,c):
    """Apply only explicit claims based on the exact closed edition we still have.

    Retry on the next replay when publication was running or the snapshot was late.
    Other journal entries never revoke approval or start a local render.
    """
    for row in select(c,"""SELECT body FROM journal WHERE state='seen' AND kind='claim'
                      AND json_extract(body,'$.targets[0].resumeOf') IS NOT NULL ORDER BY clock,id"""):
        msg=json.loads(row['body'])
        t=msg['targets'][0]
        n=t['n']
        p=db.get(c,n)
        if p['approved']!=p['latest'] or not p['approved'] or p['busy'] or busy(c,n):
            continue
        v=db.version(c,n,p['approved'])
        seed=next_seed(n,v,branches.stream(c,n))
        if (len(msg['targets'])==1 and msg.get('instant') is True and t['ticket'] is None
                and t['root']==t['head']==seed['root'] and t.get('resumeOf')==seed['resumeOf']
                and t['epoch']==0 and t['roster']==branches.same_seats([])):
            open_part(db,c,n,v,seed,msg['user'])


def take(ctx,c,p,v,body):
    """Join independently, never take another editor's seat as a side effect."""
    n=p['n']
    s=branches.stream(c,n)
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    require(seat and not seat['pending'],'Дождись завершения текущей передачи.')
    if p['approved']:
        seed=next_seed(n,v,s)
        open_part(ctx.db,c,n,v,seed,ctx.team.cfg['name'])
        s=branches.stream(c,n)
        seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
        target=dict(n=n,version=v['id'],epoch=seat['epoch'],root=s['root'],head=s['current'])
        branches.change(ctx,dict(mode='claim',targets=[target]),transaction=c)
        return
    if s:
        require(len(json.loads(s['heads']))==1,'Сначала сравни параллельные версии.')
    if not ownership.local(c,n):
        target=body.get('target')
        require(type(target) is dict and target.get('n')==n and target.get('version')==v['id'],
                'Выбери фрагмент для работы.')
        branches.change(ctx,dict(mode='join' if seat['holder'] else 'claim',targets=[target]),transaction=c)
    elif not s:
        # A previous exclusive grant has no journal operation to announce its
        # root. The completed cut carries the verified original base instead.
        require(not one(c,"SELECT 1 FROM requests WHERE kind='cut' AND state IN ('new','sent') "
                          "AND json_extract(body,'$.base.n')=?",(n,)),'Предыдущий монтаж ещё передаётся.')
        parallel.start(ctx.db,c,ctx.team.cfg,n,parallel.origin(c,n))


def action(ctx,body):
    db=ctx.db
    kind=body['action']
    n=body.get('n')
    require(type(n) is int and type(body.get('version')) is int,'Открой фрагмент заново.')
    require(not ctx.peer or ctx.team,'Нет подключения к общему проекту.')
    result={}
    with db.tx(True) as c:
        p=db.get(c,n)
        require(p['latest']==body['version'] and not p['busy'] and not busy(c,n),
                'Версия обновилась или в работе. Открой её заново.')
        v=db.version(c,n,p['latest'])
        require(v['v']>0 and v['sha'],'Сначала подготовь первую версию.')
        if kind=='returnToWork':
            require(p['approved']==v['id'],'Часть уже в работе.')
        elif kind in ('restoreVersion','accentPass'):
            src=body.get('source')
            require(type(src) is int and (kind=='accentPass' or src!=v['id']),'Выбери предыдущую версию.')
            old=db.version(c,n,src)
            require(old['v']>0 and old['sha'] and old['first']==0,'Выбери готовую версию.')
            require(body.get('approved')==p['approved'],'Статус изменился. Проверь утверждение.')
            spec=dict(source=src)
            title='Восстанавливаю '+old['label']+' в новой версии'
            if kind=='accentPass':
                import accent
                require(src==v['id'],'Получен более свежий монтаж. Обнови разметку по последней версии.')
                require(not ctx.peer and not db.GENERIC,'Только на основном T9.')
                spec['digest']=accent.read(db,n,old)[0]
                title='Zoom, подсказки и выборочные акценты · '+old['label']
        else:
            require(kind=='animate' and not p['approved'],'Сначала верни часть в работу.')
            spec=animation(body.get('animation'),v['frames'])
            title='Добавляю анимацию «'+EFFECTS[spec['effect']]+'»'
        defer=kind in ('restoreVersion','accentPass') and bool(p['approved'])
        if defer:
            # Approval stays in place until the new film and both chapters
            # have passed verification. No grant or commit is sent on failure.
            spec['approval']=identity(n,v,branches.stream(c,n)) if ctx.team else 'local'
        elif ctx.team:
            take(ctx,c,p,v,body)
        elif p['approved']:
            open_part(db,c,n,v,None,'Вы')
        if kind!='returnToWork':
            job=db.export_job(c,n,v['id'],'restore' if defer else 'edit')
            c.execute("UPDATE jobs SET provider='local',detail=? WHERE id=?",(title,job))
            c.execute("INSERT INTO revision_jobs(job,kind,spec) VALUES(?,?,?)",(job,kind,enc(spec)))
            db.log(c,n,'work',title,v['id'])
            result['job']=job
    if ctx.team:
        ctx.team.wake.set()
    if result and ctx.jobs:
        ctx.jobs.kick()
    return result


def operation(c,j):
    return one(c,'SELECT kind,spec FROM revision_jobs WHERE job=?',(j['id'],))


def commit_restore(db,c,j,p):
    """Claim the reopened edition inside the final registration transaction."""
    import library
    n=j['n']
    op=operation(c,j)
    require(op and op['kind'] in ('restoreVersion','accentPass') and p['latest']==p['approved']==j['version']
            and not one(c,"SELECT 1 FROM jobs WHERE state='running' AND kind='merge'"),
            'Утверждение изменилось. Проверь актуальную версию.')
    v=db.version(c,n,j['version'])
    shared=bool(ownership.identity(c))
    approval=identity(n,v,branches.stream(c,n)) if shared else 'local'
    require(json.loads(op['spec']).get('approval')==approval,
            'Согласование изменилось. Открой актуальную версию.')
    if shared:
        ctx=library.get((db.BOARD or {}).get('id',''))
        require(ctx.team and ctx.db.DATA==db.DATA,'Проверь подключение к проекту.')
        take(ctx,c,p,v,{})
        branches.bind(c,j['id'],n)
    else:
        open_part(db,c,n,v,None,'Вы')


def filter_graph(spec):
    """Frame k uses cell floor(k*48/duration), identical to the preview."""
    start=spec['start']
    count=spec['frames']
    size=spec['size']
    return (f"[1:v]format=rgba,untile=8x6,settb=expr=1/1440,setpts=N*{count},"
            f"fps=30:round=up,tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={count},"
            f"scale={size}:{size}:flags=lanczos,format=yuva420p,setpts=PTS-STARTPTS+{start}[fg];"
            f"[0:v][fg]overlay=x={spec['x']}:y={spec['y']}:eof_action=repeat:"
            f"enable='between(n,{start},{start+count-1})'[out]")


def render(db,worker,j,v,work,op):
    n=j['n']
    if op['kind']=='accentPass':
        import accent
        return accent.render(db,worker,j,v,work,op)
    restore=op['kind']=='restoreVersion'
    spec=json.loads(op['spec'])
    with db.tx() as c:
        source=db.version(c,n,spec['source']) if restore else v
        meta=one(c,'SELECT metadata FROM objects WHERE vid=?',(v['id'],)) if (db.BOARD or {}).get('peer') else None
    if (db.BOARD or {}).get('peer'):
        import library
        ctx=library.get(db.BOARD['id'])
        ctx.team.media(source,'film')
        if v['raw_frames']:
            ctx.team.media(v,'raw')
    film=Path(source['path'])
    require(film.is_file() and db.sha(film)==source['sha'],'Не удалось сверить файл версии. Проверь носитель.')
    frames=source['frames']
    out=work/'film.mp4'
    args=[db.BIN/'ffmpeg','-nostdin','-v','error','-n','-threads','3','-protocol_whitelist','file','-i',film]
    if restore:
        summary='Восстановлен монтаж '+source['label']+'. Версия '+v['label']+' осталась в истории.'
        # Each revision gets its own container identity. Preserve every compressed
        # video/audio packet and the historical file itself.
        args+=['-map','0:v:0','-map','0:a:0','-c','copy','-map_metadata','-1','-metadata',
               'comment=Restored '+source['label']+' / '+uuid.uuid4().hex]
    else:
        animation(spec,frames)
        sprite=MOTION/(spec['effect']+'.png')
        summary=('Добавлена анимация «'+EFFECTS[spec['effect']]+'» · '+db.tc(spec['start'])+' – '+
                 db.tc(spec['start']+spec['frames']-1)+'.')
        args+=['-framerate','30/'+str(spec['frames']),'-i',sprite,'-filter_complex_threads','2',
               '-filter_complex',filter_graph(spec),'-map','[out]','-map','0:a:0',
               '-c:a','copy','-c:v','libx264','-preset','veryfast','-crf','16','-threads','4',
               '-g','60','-pix_fmt','yuv420p','-map_metadata','-1']
    worker.notice(j,'Восстанавливаю монтаж без перекодирования.' if restore else 'Вставляю анимацию в копию монтажа.')
    with (work/'render.log').open('wb') as log:
        proc=subprocess.run([*args,'-movflags','+faststart',out],stdout=log,stderr=subprocess.STDOUT)
    require(proc.returncode==0 and db.probe(out)==(frames,1920,1080),
            'Не удалось подготовить версию. Предыдущий монтаж сохранён.')
    pair=chapter=None
    if v['raw_frames']:
        worker.notice(j,'Собираю монтаж и полную запись для проверки.')
        pair=work/'joined.mp4'
        worker.combine_review(out,Path(v['raw']),pair,work,frames,v['raw_frames'],v['raw_start'] or 0)
        aligned=(source['source'],source['raw_frames'])==(v['source'],v['raw_frames'])
        spans=json.loads(source['spans'] or '[]') if aligned else []
        slides=(json.loads(meta['metadata']).get('slides') is True if meta else
                (Path(v['path']).parent/'slide.json').is_file())
        chapter=dict(a=frames,b=frames+v['raw_frames'],src=v['source'],spans=spans,slides=slides)
    with db.tx() as c:
        number=c.execute('SELECT MAX(v)+1 FROM versions WHERE n=?',(n,)).fetchone()[0]
    while worker.version_path(n,number,'film.mp4').parent.exists():
        number+=1
    # A direct render has no reproducible cuts against the current parent.
    # Record the operation locally, never invent a source timeline for it.
    plan=dict(shots=[dict(a=0,b=frames)],captions=[])
    db.atomic_json(work/'revision.json',dict(action=op['kind'],settings=spec,source=source['sha']))
    vid=db.register(n,number,f'v{number:02}',out,summary,pair,chapter,job=j['id'],portable_plan=plan,direct=True)
    with db.tx() as c:
        current=db.get(c,n)['latest']==vid
        label=db.version(c,n,vid)['label']
    if current and pair:
        portable.save_desktop(db,n,v,pair,label)
    return vid
