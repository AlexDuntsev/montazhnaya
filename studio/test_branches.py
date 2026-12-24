"""Offline publisher, independent editors, late results and real local render tests."""
import json
from pathlib import Path
from unittest.mock import patch
import threading
import time

import library
import collaboration as team
import branches
import reconcile
from test_team import guest, blocked, addr, note, tag


def part(ctx,n):
    return ctx.snapshot()['parts'][n]


def tip(ctx,n):
    p=part(ctx,n)
    return next(v for v in p['versions'] if v['id']==p['latest'])


def grab(ctx,mode,*numbers):
    items=[]
    for n in numbers:
        o=part(ctx,n)['owner']
        items.append(dict(**addr(ctx,n),**{k:o[k] for k in ('epoch','roster','root','head')}))
    return ctx.act(dict(action='assignment',mode=mode,targets=items))


def resolve(ctx,n,mode='merge',instruction=''):
    p=part(ctx,n)
    ids=[v['id'] for v in p['fork']['heads']]
    return dict(action='resolve',mode=mode,instruction=instruction,root=p['owner']['root'],
                heads=ids,parents=ids[:2],chosen=ids[1],**addr(ctx,n))


def sync(*clients):
    for ctx in clients:
        ctx.team.sync()
        assert not ctx.team.issue,ctx.team.issue


def peers(host,conn):
    a=guest(host,conn)
    library.CASES.pop(a.key)
    try:
        b=guest(host,conn)
    finally:
        library.CASES[a.key]=a
    for ctx,name in ((a,'Первый'),(b,'Второй')):
        ctx.team.adjust({'name':name})
        ctx.jobs=ctx.worker.Dispatcher()
    return a,b


def cut(ctx,n,l,r,await_jobs=None):
    note(ctx,n,'вырежи',l,r)
    ctx.act(dict(action='submit',**addr(ctx,n)))
    if await_jobs:
        await_jobs(ctx)


def algorithms():
    def plan(*shots,caps=None):
        return dict(shots=[dict(a=a,b=b,**(fx[0] if fx else {})) for a,b,*fx in shots],captions=caps or [])
    base={'frames':80,'raw_frames':80}
    cap=dict(a=50,b=60,text='Пояснение',placement='top')
    a=plan((0,5),(10,80))
    b=plan((0,80),caps=[cap])
    out=reconcile.combine(base,a,b)
    assert out['captions']==[dict(cap,a=45,b=55)]
    loud=plan((0,80,dict(db=-5)))
    zoom=plan((0,80,dict(zoom=1.2)))
    assert reconcile.combine(base,loud,zoom)==plan((0,80,dict(db=-5,zoom=1.2)))
    blocked(lambda:reconcile.combine(base,a,loud))
    blocked(lambda:reconcile.combine(base,a,plan((0,80),caps=[dict(cap,a=4,b=12)])))
    blocked(lambda:reconcile.combine(base,loud,plan((0,80,dict(db=1)))))
    blocked(lambda:reconcile.combine(base,plan((0,80),caps=[dict(cap,text='Другая')]),b))
    blocked(lambda:reconcile.combine(base,a,plan((0,3,dict(lane='raw')))))
    blocked(lambda:reconcile.normalize(plan((0,4,dict(lane='other'))),dict(film=base)))
    blocked(lambda:reconcile.normalize(plan((0,81,dict(lane='right'))),dict(film=base,right=base)))
    print('OK — three-way alignment, caption retiming, crop/audio combination, incompatible changes and bounds',flush=True)

    # Existing intro pairs had no timeline. The two cuts remove 2 and 3
    # frames. A merge using both rendered sides must preserve the gaps.
    import sqlite3,contextlib
    with contextlib.closing(sqlite3.connect(':memory:')) as c:
        c.row_factory=sqlite3.Row
        c.execute('CREATE TABLE versions(id,n,source,frames,raw_frames,spans)')
        c.execute('CREATE TABLE nodes(id,n,vid,parents,kind,plan)')
        for k,size in enumerate((20,18,17,15,12),1):
            c.execute('INSERT INTO versions VALUES(?,0,NULL,?,20,?)',(k,size,'[]' if k==1 else '[[0,20,null,"out"]]'))
        def node(key,kind,parents,shots):
            c.execute('INSERT INTO nodes VALUES(?,0,?,?,?,?)',
                      (key,key,json.dumps(parents),kind,json.dumps(shots) if shots else None))
        node(1,'base',[],None)
        node(5,'cut',[4],plan((3,15)))  # arrived before the earlier decisions
        node(3,'cut',[1],plan((0,10),(13,20)))
        node(2,'cut',[1],plan((0,4),(6,20)))
        node(4,'merge',[2,3],plan((0,8,dict(lane='left')),(10,17,dict(lane='right'))))
        maps=branches.intro_maps(c)
        assert maps[4]==[[0,4,0,'cut'],[4,6,None,'out'],[6,10,4,'cut'],[10,13,None,'out'],[13,20,8,'cut']]
        assert maps[5][-1]==[13,20,5,'cut']
        assert c.execute('SELECT spans FROM versions WHERE id=1').fetchone()[0]=='[]'
    print('OK — paired intro positions after out-of-order imports, both agent lanes and a further edit',flush=True)


def test_branches(host,folder,await_jobs):
    algorithms()
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    # No publisher call is permitted until after all of the edits and the merge.
    grab(a,'claim',0,1,2)
    sync(a,b)
    assert part(a,0)['owner']['mine'] and not part(host,0)['owner']['held']
    grab(b,'join',0,1)
    sync(b,a)
    assert part(a,0)['owner']['people']==['Первый','Второй']
    assert part(b,0)['owner']['mine'] and part(a,0)['owner']['mine']
    assert not part(b,2)['owner']['mine']
    cut(a,0,2,5)
    cut(b,0,12,16)
    await_jobs(a)
    await_jobs(b)
    assert tip(a,0)['frames']==27 and tip(b,0)['frames']==26
    sync(a,b,a)
    for ctx in (a,b):
        p=part(ctx,0)
        assert sorted(x['frames'] for x in p['fork']['heads'])==[26,27]
        assert len(p['versions'])==3 and p['fork']['base']['frames']==30
        assert {k['by'] for k in p['fork']['heads']}=={'Первый','Второй'}
        blocked(lambda:ctx.act(dict(action='approve',**addr(ctx,0))))
    stale=resolve(b,0,mode='pick')
    with patch.object(a.worker,'execute',side_effect=AssertionError('unexpected provider use')):
        a.act(resolve(a,0))
        await_jobs(a)
    assert tip(a,0)['frames']==23 and 'fork' not in part(a,0)
    sync(a,b)
    blocked(lambda:b.act(stale))
    assert tip(b,0)['frames']==23
    sync(host,a,b)
    assert len({tip(ctx,0)['label'] for ctx in (a,b,host)})==1
    for ctx in (a,b,host):
        assert len(part(ctx,0)['versions'])==4 and not part(ctx,0).get('fork')
        assert tip(ctx,0)['frames']==23 and tip(ctx,0)['raw_frames']==30
        assert tip(ctx,0)['label']=='v03'
    assert not any(p['jobs'] for p in host.snapshot()['parts'])
    blocked(lambda:host.act(dict(action='approve',**addr(host,0))))
    print('OK — publisher offline, two claims, two v02 cuts, direct peer delivery and actual merged v03 with intact raw',flush=True)

    # Simulate both editors adding incompatible captions over the same seconds.
    for ctx,title in ((a,'Заголовок А'),(b,'Заголовок Б')):
        ctx.act(dict(action='batch',kind='caption',text=title,placement='top',span='first',
                 targets=[addr(ctx,1)],batch=tag(),send=True))
    await_jobs(a)
    await_jobs(b)
    sync(b,a,b,host)
    assert len(part(host,1)['fork']['heads'])==2
    blocked(lambda:host.act(resolve(host,1)))
    cmd=resolve(b,1)
    b.act(dict(action='provider',provider='claude',n=1))
    seen=[]
    def assistant(job,prompt,cwd,resume):
        assert job['provider']=='claude' and not resume
        assert all((cwd/f).is_file() for f in ('left.mp4','right.mp4','film.mp4','review.mp4','compare.json'))
        assert 'left.mp4 (версия А' in prompt and 'right.mp4 (версия Б' in prompt
        details=json.loads((cwd/'compare.json').read_text())['sources']
        assert details['left']['author']=='Второй' and details['right']['author']=='Первый'
        seen.append(True)
        plan=dict(shots=[dict(a=0,b=10,lane='left'),dict(a=10,b=30,lane='right')],captions=[])
        (cwd/'plan.json').write_text(json.dumps(plan))
        return 'Оставлены обе реакции.'
    with patch.object(b.worker,'execute',assistant):
        b.act(cmd)
        await_jobs(b)
    assert seen==[True]
    sync(b,a,host)
    assert all(tip(ctx,1)['frames']==30 and not part(ctx,1).get('fork') for ctx in (host,a,b))
    assert not part(host,1)['approved']
    print('OK — overlapping effects, isolated mocked provider request, real two-source render, source map and local review',flush=True)

    # A running task finishes after the other Mac takes over. Its cut must be a sibling.
    running=threading.Event()
    release=threading.Event()
    original=a.project.makevideo
    def delayed(*args,**kwargs):
        running.set()
        assert release.wait(25)
        return original(*args,**kwargs)
    with patch.object(a.project,'makevideo',delayed):
        try:
            cut(a,2,2,9)
            assert running.wait(8)
            grab(b,'takeover',2)
            sync(b,a)
            assert part(b,2)['owner']['mine'] and not part(a,2)['owner']['mine']
            assert tip(b,2)['frames']==36
            cut(b,2,13,16,await_jobs)
            sync(b)
        finally:
            release.set()
    await_jobs(a)
    sync(a,b,host)
    for ctx in (a,b,host):
        assert sorted(x['frames'] for x in part(ctx,2)['fork']['heads'])==[29,33]
    assert tip(b,2)['frames']==33
    assert not part(a,2)['owner']['mine']
    blocked(lambda:a.act(resolve(a,2)))
    other=resolve(b,2,'pick')
    b.act(other)
    sync(b,host,a)
    for ctx in (host,a,b):
        assert tip(ctx,2)['frames']==29 and not part(ctx,2).get('fork')
        assert sorted(v['frames'] for v in part(ctx,2)['versions'])==[29,33,36]
    print('OK — takeover mid-render, fenced late result, explicit choice and preserved history on all three Macs',flush=True)

    # Approval is still reserved to the publisher, and expires old memberships.
    grab(host,'takeover',0,1,2)
    sync(host,a,b)
    for n in range(3):
        assert part(host,n)['owner']['mine'] and not part(a,n)['owner']['mine']
        host.act(dict(action='approve',**addr(host,n)))
        await_jobs(host)
    sync(host,a,b)
    assert host.snapshot()['final']['frames']==82
    assert all(x.snapshot()['completed']==3 for x in (host,a,b))
    blocked(lambda:grab(b,'takeover',0))
    # A new installation after approval still needs the two alternative cuts.
    for ctx in (a,b):
        library.CASES.pop(ctx.key)
    try:
        late=guest(host,conn)
        sync(late)
        assert late.snapshot()['completed']==3
        assert tip(late,0)['frames']==23 and not part(late,0).get('fork')
        assert sorted(v['frames'] for v in part(late,0)['versions'])==[23,26,27,30]
        assert {v['by'] for v in part(late,0)['versions'] if v['label']=='v02'}=={'Первый','Второй'}
        assert tip(late,0)['merged'] and tip(late,1)['merged']
        assert sorted(v['frames'] for v in part(late,2)['versions'])==[29,33,36]
        assert tip(late,2)['frames']==29
        with late.db.tx() as c:
            item=next(v for v in part(late,0)['versions'] if v['frames']==26)
            media=late.db.version(c,0,item['id'])
        late.team.media(media,'film')
        assert late.db.probe(media['path'])[0]==26
    finally:
        for ctx in (a,b):
            library.CASES[ctx.key]=ctx
    print('OK — new editor joining after approval sees archived siblings, playable media and original credits',flush=True)
    host.act(dict(action='reopen',**addr(host,0)))
    sync(host,a,b)
    grab(a,'claim',0)
    sync(a,b)
    assert part(a,0)['owner']['mine'] and tip(a,0)['frames']==23
    for ctx in (a,b,host):
        versions=part(ctx,0)['versions']
        assert {v['by'] for v in versions if v['label']=='v02'}=={'Первый','Второй'}
        assert tip(ctx,0)['merged'] and tip(ctx,0)['by']=='Первый'
    cut(a,0,1,3,await_jobs)
    sync(a,b,host)
    for ctx in (a,b,host):
        assert tip(ctx,0)['label']=='v04' and tip(ctx,0)['frames']==21
        assert len(part(ctx,0)['versions'])==5
    print('OK — release after explicit resolutions, approval boundary, reopen and new independent claim',flush=True)


def test_races(host,folder,await_jobs):
    """Both installations have already checked the very same free roster."""
    from concurrent.futures import ThreadPoolExecutor
    import driveio
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    before=threading.Barrier(2)
    after=threading.Barrier(2)
    class Race(driveio.Mirror):
        def write(self,name,msg):
            if msg.get('kind')=='claim':
                before.wait(timeout=10)
            super().write(name,msg)
            if msg.get('kind')=='claim':
                after.wait(timeout=10)
    for ctx in (a,b):
        ctx.team.remote=Race(folder)
        grab(ctx,'claim',0)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(sync,[a,b]))
    a.team.remote=b.team.remote=None
    for ctx in (a,b):
        assert part(ctx,0)['owner']['mine']
        assert len(part(ctx,0)['owner']['people'])==2
    # The publisher has not polled yet. No stale approval may go through.
    blocked(lambda:host.act(dict(action='approve',**addr(host,0))))
    sync(host)
    assert all(part(x,0)['owner']['roster']==part(host,0)['owner']['roster'] for x in (a,b))
    grab(host,'takeover',0)
    grab(a,'release',0)
    sync(a,host)
    assert not part(host,0)['owner']['mine'] and part(host,0)['owner']['info']
    sync(b,a)
    assert part(b,0)['owner']['mine'] and not part(a,0)['owner']['mine']
    print('OK — simultaneous writes, no missing collaborator, stale takeover rejected, no stale approval',flush=True)

    # A queued edit is released back to drafts after a takeover. A message
    # from a different Mac must never launch a provider here.
    with patch.object(b,'jobs',None):
        note(b,0,'Оставь реакцию')
        b.act(dict(action='submit',**addr(b,0)))
        sync(b,a)
        assert part(a,0)['owner']['activity'][0]['stage']=='queued'
        grab(a,'takeover',0)
        sync(a,b)
        assert part(b,0)['drafts']==1 and not part(b,0)['jobs']
        blocked(lambda:b.act(dict(action='submit',**addr(b,0))))
    assert not any('Оставь реакцию' in f.read_text() for f in (folder/'Сессии').glob('*.json'))
    sync(host)
    grab(host,'claim',1)
    sync(host)
    note(host,1,'вырежи',11,13)
    host.act(dict(action='submit',approve=True,**addr(host,1)))
    await_jobs(host)
    assert not part(host,1)['approved']
    sync(host)
    await_jobs(host)
    sync(host,a)
    assert part(host,1)['approved'] and part(a,1)['approved']
    assert tip(a,1)['frames']==28
    print('OK — queued work returns to private drafts, remote progress and explicit delayed approval after transfer',flush=True)

    # A submitted edit and an edit-and-approve job diverge while the author is offline.
    grab(host,'claim',2)
    sync(host,b)
    grab(b,'join',2)
    sync(b)
    note(host,2,'вырежи',2,5)
    host.act(dict(action='submit',approve=True,**addr(host,2)))
    await_jobs(host)
    cut(b,2,12,16,await_jobs)
    sync(b,host,b)
    assert not part(host,2)['approved'] and len(part(host,2)['fork']['heads'])==2
    assert not part(host,2)['jobs']
    before={r['id'] for r in part(host,2)['fork']['heads']}
    def broken(job,prompt,cwd,resume):
        (cwd/'plan.json').write_text('{"shots":[{"lane":"right","a":0,"b":100000}]}')
        return 'Ошибка плана'
    with patch.object(host.worker,'execute',broken):
        host.act(resolve(host,2,instruction='Проверь стык'))
        limit=time.monotonic()+15
        while part(host,2)['jobs'] and time.monotonic()<limit:
            time.sleep(.05)
    assert part(host,2)['error'] and part(host,2)['error']['kind']=='resolve'
    bad_job=part(host,2)['error']['id']
    assert before=={r['id'] for r in part(host,2)['fork']['heads']}
    assert not part(host,2)['approved']
    keep=resolve(host,2,'pick')
    host.act(dict(keep,chosen=keep['parents'][0]))
    assert not part(host,2)['error'] and not part(host,2).get('fork')
    sync(host,b)
    assert not part(b,2).get('fork') and not part(b,2)['approved']
    print('OK — conflicts prevent auto-approval, bad agent plan keeps both cuts, manual fallback succeeds',flush=True)

    # A conflict can itself be resolved concurrently. Both decisions must survive.
    sync(a)
    grab(a,'join',2)
    sync(a,host,b)
    for ctx,x,y in ((a,0,2),(b,6,9),(host,17,21)):
        cut(ctx,2,x,y)
        await_jobs(ctx,bad_job if ctx is host else None)
    sync(a,b,host,a,b)
    for ctx in (a,b,host):
        assert len(part(ctx,2)['fork']['heads'])==3
    editors={v['by']:v['id'] for v in part(host,2)['fork']['heads']}
    pair=[editors['Первый'],editors['Второй']]
    for ctx,choice in ((a,pair[0]),(b,pair[1])):
        ctx.act(dict(resolve(ctx,2,'pick'),parents=pair,chosen=choice))
    sync(a,b,host,a)
    forks=[{x['id'] for x in part(ctx,2)['fork']['heads']} for ctx in (host,a,b)]
    assert len(forks[0])==3 and forks[0]==forks[1]==forks[2]
    host.act(resolve(host,2,'pick'))
    sync(host,a,b)
    assert len(part(host,2)['fork']['heads'])==2

    # Exercise the actual CLI adapter and parser via a standalone fake executable.
    # No account, external model, or API credits are involved in this test.
    import providers
    fake=folder.parent/'Codex fixture'
    fake.write_text("""#!/bin/sh
set -eu
[ "$1" = exec ]
[ -s left.mp4 ] && [ -s right.mp4 ] && [ -s film.mp4 ] || exit 5
grep -q 'left.mp4'
grep -q 'test-choice' compare.json
printf '%s\\n' '{"shots":[{"lane":"left","a":0,"b":12},{"lane":"right","a":10,"b":19}]}' >plan.json
printf '%s\\n' '{"type":"item.completed","item":{"type":"agent_message","text":"Combined two edits"}}' '{"type":"turn.completed"}'
""")
    fake.chmod(0o700)
    host.act(dict(action='provider',provider='codex',n=2))
    with patch.object(providers,'executable',return_value=str(fake)):
        host.act(resolve(host,2,instruction='test-choice'))
        await_jobs(host,bad_job)
    sync(host,a,b)
    for ctx in (host,a,b):
        assert 'Combined two edits' in tip(ctx,2)['summary']
        assert tip(ctx,2)['merged'] and tip(ctx,2)['frames']==21
        assert not part(ctx,2).get('fork') and not part(ctx,2)['approved']
    print('OK — three concurrent cuts, opposing resolutions and a second merge through the CLI test executable',flush=True)
