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
        if job['kind']=='check':
            check=json.loads((cwd/'check.json').read_text())
            assert check['regions'] and (cwd/'001-before.mp4').is_file() and (cwd/'001-after.mp4').is_file()
            report=dict(id=check['id'],regions=[dict(id=r['id'],frame=r['start'],verdict='ok',before='one shot',
                        after='second shot',reason='Two connected shots.') for r in check['regions']])
            (cwd/'report.json').write_text(json.dumps(report))
            return 'Check done'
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
    with b.db.tx() as c:
        local=b.db.version(c,2,b.db.get(c,2)['latest'])
    for lane in ('film','raw'):
        b.team.media(local,lane)
    running=threading.Event()
    release=threading.Event()
    original=a.project.makevideo
    def delayed(*args,**kwargs):
        running.set()
        assert release.wait(60)
        return original(*args,**kwargs)
    with patch.object(a.project,'makevideo',delayed):
        try:
            cut(a,2,2,9)
            assert running.wait(8)
            b.team.adjust({'pause':True})
            assert not grab(b,'takeover',2)['pending']
            assert part(b,2)['owner']['mine'] and not part(b,2)['owner']['pending']
            assert part(b,2)['owner']['taking']
            blocked(lambda:grab(b,'takeover',2))
            cut(b,2,13,16,await_jobs)
            assert tip(b,2)['frames']==33
            b.team.adjust({'pause':False})
            sync(b,a)
            assert part(b,2)['owner']['mine'] and not part(a,2)['owner']['mine']
            assert not part(b,2)['owner']['taking']
            assert tip(b,2)['frames']==33 and not part(b,2).get('fork')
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
    # The immediate membership survives a stale transfer. It cannot remove a
    # collaborator whose changes were not visible at the time of selection.
    assert part(host,0)['owner']['mine'] and part(host,0)['owner']['info']
    assert set(part(host,0)['owner']['people'])=={'Автор','Второй'}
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
if [ -s check.json ]; then
 cat >/dev/null
 id=$(/usr/bin/plutil -extract id raw -o - check.json)
 printf '{"id":"%s","regions":[{"id":1,"frame":0,"verdict":"ok","before":"first shot","after":"second shot","reason":"Two shots in order"}]}' "$id" >report.json
 printf '%s\\n' '{"type":"item.completed","item":{"type":"agent_message","text":"Check completed"}}' '{"type":"turn.completed"}'
 exit 0
fi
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


def test_direct(host,folder,await_jobs,legacy):
    """Two Macs start work before either editor or publisher can reply."""
    import driveio
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    remote=driveio.Mirror(folder)
    first=remote.read(driveio.ROOT)
    if legacy:
        for p in first['parts']:
            p.pop('stream')
        (folder/driveio.ROOT).write_bytes(driveio.encode(first))
    a,b=peers(host,conn)
    sync(a,b)
    # Sending comments is separate from running an editor. The presenter
    # stays offline from before submission until after the merge.
    note(a,1,'Вернуть вопрос',at=5)
    a.act(dict(action='suggest',**addr(a,1)))
    sync(a,b,b)
    assert len(part(b,1)['notes'])==1 and part(b,1)['notes'][0]['state']=='received'
    assert part(a,1)['notes'][0]['ownDelivery'] and not part(b,1)['notes'][0].get('ownDelivery')
    assert not part(b,1)['jobs'] and not part(a,1)['jobs']
    a.act(dict(action='assignment',mode='claim',targets=[dict(epoch=0,**addr(a,1))]))
    z=part(a,1)['notes'][0]
    selection=[dict(id=z['id'],text=z['text'],nonce=z['nonce'],version=z['version'],latest=part(a,1)['latest'])]
    with patch.object(a,'jobs',None):
        assert a.act(dict(action='dispatch',selection=selection))['queued']==1
        blocked(lambda:a.act(dict(action='dispatch',selection=selection)))
        a.act(dict(action='cancel',job=part(a,1)['jobs'][0]['id'],**addr(a,1)))
    initial=set((folder/'Сессии').glob('*.json'))
    for editor in (a,b):
        with editor.db.tx() as c:
            v=editor.db.version(c,0,editor.db.get(c,0)['latest'])
        for lane in ('film','raw'):
            editor.team.media(v,lane)
        editor.team.adjust({'pause':True})
    for editor,at in ((a,2),(b,14)):
        before=part(editor,0)
        ref=dict(**addr(editor,0),epoch=before['owner']['epoch'])
        reply=editor.act(dict(action='assignment',mode='claim',targets=[ref]))
        assert not reply['pending'] and part(editor,0)['owner']['mine']
        blocked(lambda:editor.act(dict(action='assignment',mode='claim',targets=[ref])))
        cut(editor,0,at,at+3,await_jobs)
        assert tip(editor,0)['frames']==27 and part(editor,0)['owner']['waiting']
    assert set((folder/'Сессии').glob('*.json'))==initial
    for editor in (a,b):
        editor.team.adjust({'pause':False})
    # Deliberately serialize publication after both worked independently.
    sync(a,b,a,b)
    for editor in (a,b):
        owner=part(editor,0)['owner']
        assert owner['mine'] and set(owner['people'])=={'Первый','Второй'},owner
        fork=part(editor,0)['fork']
        assert len(fork['heads'])==2 and fork['base']['frames']==30
        assert not owner['waiting'] and not owner['pending']
    assert not list((folder/'Сессии').glob('work-*.json'))
    a.act(resolve(a,0))
    await_jobs(a)
    sync(a,b)
    for editor in (a,b):
        assert tip(editor,0)['frames']==24 and not part(editor,0).get('fork')
    if legacy:
        # A newly joined editor sees the same merge even with an older publisher.
        for ctx in (a,b):
            library.CASES.pop(ctx.key)
        try:
            late=guest(host,conn)
            sync(late)
            assert tip(late,0)['frames']==24 and len(part(late,0)['versions'])==4
        finally:
            library.CASES.update({a.key:a,b.key:b})
    # Upgrading the publisher imports every edit made before the upgrade.
    sync(host,a,b)
    assert tip(host,0)['frames']==24 and len(part(host,0)['versions'])==4
    assert all(tip(editor,0)['frames']==24 for editor in (a,b))
    print('OK — immediate offline edits, serialized reconnect, two preserved cuts and merge', 'legacy' if legacy else 'current',flush=True)


def test_join_during_render(host,folder,await_jobs):
    """A second peer joins while an older exclusive edit is completing."""
    import driveio
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    remote=driveio.Mirror(folder)
    doc=remote.read(driveio.ROOT)
    for p in doc['parts']:
        p.pop('stream')
    (folder/driveio.ROOT).write_bytes(driveio.encode(doc))
    a,b=peers(host,conn)
    grant=dict(device=a.team.cfg['device'],epoch=3,name='Первый')
    doc['parts'][0]['owner']=grant
    def publish(i):
        digest=driveio.digest(driveio.encode(doc))
        remote.write(f'Сессии/state-{i:016}-{digest}.json',doc)
    publish(1)
    sync(a,b)
    with patch.object(a,'jobs',None):
        cut(a,0,4,8)
    assert part(a,0)['jobs'][0]['state']=='queued'
    b.act(dict(action='assignment',mode='join',targets=[dict(epoch=3,**addr(b,0))]))
    cut(b,0,12,18,await_jobs)
    sync(b,a)
    assert part(b,0)['owner']['mine']
    a.jobs.kick()
    await_jobs(a)
    assert tip(a,0)['frames']==26
    a.team.adjust({'name':'Новое имя'})
    sync(a,a)
    assert set(part(a,0)['owner']['people'])=={'Первый','Второй'}
    sent=[remote.read('Сессии/'+f.name) for f in (folder/'Сессии').glob('work-*.json')]
    cuts=[x for x in sent if x['kind']=='cut']
    assert len(cuts)==1 and cuts[0]['base']['epoch']==3,[(x['kind'],x.get('base')) for x in sent]
    assert part(a,0)['owner']['waiting']
    msg=cuts[0]
    assert msg['user']==msg['version']['by']=='Первый'
    doc['parts'][0]['version']=msg['version']
    doc['ack']=[dict(id=msg['id'],device=msg['device'],ok=1)]
    publish(2)
    sync(a,b)
    roots=[]
    for peer in (a,b):
        fork=part(peer,0)['fork']
        assert fork['base']['frames']==30
        assert {head['frames']:head['by'] for head in fork['heads']}=={26:'Первый',24:'Второй'}
        roots.append({head['id'] for head in fork['heads']})
        assert len(part(peer,0)['versions'])==3
        assert not part(peer,0)['owner']['waiting']
    assert roots[0]==roots[1]
    print('OK — join during a legacy render preserves both v02 cuts, credits and original grant',flush=True)


def test_legacy_rework(host,folder,await_jobs):
    """Match the pre-stream publisher even if two peers reopen it offline."""
    import driveio
    # Prepare a normal existing v02 before enabling sharing. Only this
    # approved version will reach the older guest through the root document.
    with host.db.tx() as c:
        original=host.db.version(c,0,host.db.get(c,0)['latest'])
    cut(host,0,4,8,await_jobs)
    host.act(dict(action='approve',**addr(host,0)))
    await_jobs(host)
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    remote=driveio.Mirror(folder)
    first=remote.read(driveio.ROOT)
    for p in first['parts']:
        p.pop('stream')
    (folder/driveio.ROOT).write_bytes(driveio.encode(first))
    a,b=peers(host,conn)
    sync(a,b)
    # A recovered archive film can have no review track. The shared
    # recording and its exact bounds must survive restoration.
    old=a.db.register(0,1,'v01',original['path'],'Архив',move_latest=False)
    with a.db.tx(True) as c:
        c.execute('UPDATE versions SET local_archive=1 WHERE id=?',(old,))
        # A legacy editor created the same film before the publisher
        # registered its copy. Local completion dates are not a shared ID.
        c.execute('UPDATE versions SET stamp=stamp-55000 WHERE n=0 AND v=2')
    assert tip(a,0)['label']=='v02' and part(a,0)['approved']
    a.act(dict(action='restoreVersion',source=old,approved=addr(a,0)['version'],**addr(a,0)))
    b.act(dict(action='returnToWork',**addr(b,0)))
    await_jobs(a)
    sync(a,b,a,b)
    assert next(v for v in part(a,0)['versions'] if v['id']==old)['archive']
    assert not tip(a,0)['archive']
    blocked(lambda:a.act(dict(action='save',nonce=tag(),n=0,version=old,lane='film',at=0,text='Архив')))
    assert list((folder/'Сессии').glob('rework-*.json'))
    assert not list((folder/'Сессии').glob('work-*.json'))
    for editor in (a,b):
        team.apply_state(editor.db,editor.team.cfg,first)
        p=part(editor,0)
        assert not p['approved'] and set(p['owner']['people'])=={'Первый','Второй'}
        v=tip(editor,0)
        assert v['label']=='v03' and v['frames']==30 and v['raw_frames']==original['raw_frames']
        assert not v['spans'] and len(p['versions'])==(3 if editor is a else 2)
    for editor in (a,b):
        library.CASES.pop(editor.key)
    try:
        late=guest(host,conn)
        sync(late)
        assert tip(late,0)['label']=='v03' and not part(late,0)['approved']
    finally:
        library.CASES.update({a.key:a,b.key:b})
    sync(host,a,b)
    assert all(tip(editor,0)['label']=='v03' and not part(editor,0)['approved'] for editor in (host,a,b))
    assert not any(part(ctx,0)['jobs'] for ctx in (host,a,b))
    # A missing archive or failed output never revokes the existing approval.
    with host.db.tx() as c:
        saved=host.db.version(c,2,host.db.get(c,2)['latest'])
    grab(host,'claim',2)
    cut(host,2,5,11,await_jobs)
    sync(host,a)
    host.act(dict(action='approve',**addr(host,2)))
    await_jobs(host)
    sync(host,a)
    approved=part(a,2)['approved']
    previous=next(x for x in part(a,2)['versions'] if x['v']==saved['v'])
    with patch.object(a.worker,'combine_review',side_effect=OSError('full volume')):
        r=a.act(dict(action='restoreVersion',source=previous['id'],approved=approved,**addr(a,2)))
        await_jobs(a,r['job'])
    sync(a,host)
    assert part(a,2)['approved']==approved and part(host,2)['approved']
    print('OK — restored legacy approval from a local film without raw, two editors and a late join',flush=True)


def check_motion_frames(db):
    """Run the actual FFmpeg timing filter on a sheet with numbered cells."""
    import subprocess
    import revisions
    sheet=bytes([x//8+8*(y//8) for y in range(48) for x in range(64)])
    for count in (6,7,11,31,48,73,180):
        graph=revisions.filter_graph(dict(start=3,frames=count,x=2,y=2,size=122))
        timing=graph.split('untile=')[1].split('scale')[0]
        args=[db.BIN/'ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','gray',
              '-s','64x48','-framerate',f'30/{count}','-i','pipe:0','-vf',
              'untile='+timing+'crop=1:1:0:0','-f','rawvideo','-pix_fmt','gray','-']
        got=subprocess.run(args,input=sheet,capture_output=True,check=True).stdout
        assert got==bytes(48*i//count for i in range(count))


def test_revisions(host,folder,await_jobs):
    """A co-editor restores a previously accepted film. Its payload is byte identical."""
    import av
    import driveio
    check_motion_frames(host.db)
    def packets(v,stream):
        with av.open(v['path']) as f:
            return [bytes(pkt) for pkt in f.demux(f.streams[stream]) if pkt.size]
    def movie(ctx,i):
        with ctx.db.tx() as c:
            return ctx.db.version(c,0,i)
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    sync(a,b)
    original=movie(a,part(a,0)['latest'])
    a.team.media(original,'film')
    grab(host,'claim',0)
    cut(host,0,9,13,await_jobs)
    sync(host,a,b)
    for n in (0,1):
        host.act(dict(action='approve',**addr(host,n)))
        await_jobs(host)
    sync(host,a,b)
    rev=addr(a,0)
    latest=movie(a,rev['version'])
    assert latest['frames']==26 and part(a,0)['approved']==latest['id']
    blocked(lambda:a.act(dict(action='restoreVersion',source=original['id'],**rev)))
    blocked(lambda:a.act(dict(action='restoreVersion',source=addr(a,1)['version'],approved=rev['version'],**rev)))
    assert part(a,0)['approved'] and not part(a,0)['owner']['mine']
    with patch.object(a,'jobs',None):
        a.act(dict(action='restoreVersion',source=original['id'],approved=rev['version'],**rev))
        assert part(a,0)['approved']==rev['version'] and not part(a,0)['owner']['mine']
    a.jobs.kick()
    await_jobs(a)
    assert not part(a,0)['approved'] and part(a,0)['owner']['mine']
    restored=movie(a,addr(a,0)['version'])
    assert restored['frames']==30 and restored['label']=='v03' and restored['sha']!=original['sha']
    for stream in (0,1):
        assert packets(original,stream)==packets(restored,stream)
    assert a.db.sha(original['path'])==original['sha']
    blocked(lambda:a.act(dict(action='returnToWork',**rev)))
    sync(a,b,host,a,b)
    with host.db.tx() as c:
        assert host.db.version(c,0,host.db.get(c,0)['latest'])['submitted_by']=='Первый'
    for ctx in (host,a,b):
        assert not part(ctx,0)['approved'] and tip(ctx,0)['label']=='v03' and tip(ctx,0)['frames']==30
        assert tip(ctx,0)['by']=='Первый' and not part(ctx,0).get('fork')
        assert part(ctx,1)['approved']
    # Unapprove on a peer and reapprove exactly the same bytes. An old action
    # must not silently reopen that version a second time on another Mac.
    a.act(dict(action='returnToWork',**addr(a,1)))
    sync(a,b,host,a,b)
    assert all(not part(ctx,1)['approved'] for ctx in (a,b,host))
    assert not part(a,1)['jobs']
    grab(a,'release',1)
    sync(a,host)
    host.act(dict(action='approve',**addr(host,1)))
    await_jobs(host)
    sync(host,b,a,host,b)
    assert all(part(ctx,1)['approved'] for ctx in (a,b,host))
    # These are deterministic renders, not agent work. Drafts are not consumed.
    note(a,0,'Личное замечание')
    old=tip(a,0)
    spec=dict(effect='ring',start=4,frames=18,x=720,y=300,size=480)
    for bad in [dict(effect='../wrong'),dict(x=-1),dict(start=28),dict(frames=0),dict(size=91)]:
        blocked(lambda:a.act(dict(action='animate',animation={**spec,**bad},**addr(a,0))))
    a.act(dict(action='animate',animation=spec,**addr(a,0)))
    await_jobs(a)
    result=movie(a,addr(a,0)['version'])
    assert result['frames']==old['frames'] and packets(result,1)==packets(restored,1)
    with av.open(result['path']) as c:
        levels=[]
        for frame in c.decode(video=0):
            plane=frame.planes[0]
            levels.append(max(bytes(plane)[300*plane.line_size:780*plane.line_size]))
    assert len(levels)==30 and levels[12]>180 and max(levels[:4]+levels[22:])<130,levels
    assert part(a,0)['drafts']==1 and not part(a,0)['sent']
    sync(a,b,host,a,b)
    assert tip(host,0)['label']=='v04' and not any(z['text']=='Личное замечание' for z in part(b,0)['notes'])
    print('OK — co-editor reopens and restores exactly, stale approval is fenced, local animation and private draft',flush=True)


def test_references(host,folder,await_jobs):
    """Local only until explicitly sent. A different Mac can preview and use the exact attachment."""
    import references,io
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    sync(a,b)
    with host.db.tx() as c:
        jpeg=Path(host.db.version(c,0,host.db.get(c,0)['latest'])['poster']).read_bytes()
    ref=references.upload(a.db,'Пример.jpg',io.BytesIO(jpeg),len(jpeg))
    a.act(dict(action='save',text='Только эту плашку',refs=[ref],at=9,lane='film',nonce=tag(),**addr(a,0)))
    made=part(a,0)['notes'][0]['stamp']
    sync(a,b,host)
    assert not list((folder/'Видео').glob('ref-*')) and not part(b,0)['notes']
    a.act(dict(action='suggest',**addr(a,0)))
    sync(a,b,host,b)
    assert len(list((folder/'Видео').glob('ref-*')))==1
    for editor in (b,host):
        z=part(editor,0)['notes'][0]
        assert z['stamp']==made and z['refs']==[ref] and z['author']=='Первый'
        assert references.materialize(editor,ref).read_bytes()==jpeg
    grab(b,'claim',0)
    z=part(b,0)['notes'][0]
    with patch.object(b,'jobs',None):
        selection=[dict(id=z['id'],text=z['text'],nonce=z['nonce'],version=z['version'],
                        latest=part(b,0)['latest'],refs=z['refs'])]
        blocked(lambda:b.act(dict(action='dispatch',selection=[dict(selection[0],refs=[])])))
        b.act(dict(action='dispatch',selection=selection))
        task=part(b,0)['jobs'][0]['id']
        work=b.db.DATA/'jobs'/str(task)/'Правка'
        work.mkdir(parents=True)
        prompt=references.prepare(b.db,dict(id=task,n=0,kind='edit'),work)
        packet=json.loads((work/'references.json').read_text())
        assert 'references.json' in prompt and len(packet)==1 and packet[0]['note']==z['id']
        assert (work/packet[0]['file']).read_bytes()==jpeg and str(a.db.DATA) not in str(packet)
        b.act(dict(action='cancel',job=task,**addr(b,0)))
    # Author of review is the editor who sent that version, not a commenter or current owner.
    grab(a,'claim',1)
    cut(a,1,2,6,await_jobs)
    sync(a,b,host)
    for editor in (a,b,host):
        assert tip(editor,1)['by']=='Первый',tip(editor,1)
    grab(b,'takeover',1)
    sync(b,a,host,b)
    assert tip(b,1)['by']=='Первый'
    print('OK — private references, team delivery, preserved timestamps and actual review author',flush=True)


def test_batch_entry(host,folder):
    """The same explicit batch can include personal, free and co-edited parts."""
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    sync(a,b)
    grab(b,'claim',1)
    grab(a,'claim',2)
    sync(b,a,b)
    note(a,0,'Мой личный черновик')
    a.team.adjust({'pause':True})
    def target(n,mode=None):
        row=addr(a,n)
        if mode:
            owner=part(a,n)['owner']
            row.update(enter=mode,**{k:owner[k] for k in ('epoch','root','head','roster')})
        return row
    targets=[target(0,'claim'),target(1,'join'),target(2)]
    body=dict(action='batch',kind='instruction',text='Сверь стиль',targets=targets,batch=tag(),send=True)
    with patch.object(a,'jobs',None):
        # A stale roster, unexpected transfer, or changed final target rolls back the entire batch.
        for bad in (dict(targets[1],epoch=99),dict(targets[1],enter='takeover'),target(1)):
            blocked(lambda:a.act(dict(body,targets=[targets[0],bad])))
        blocked(lambda:a.act(dict(body,targets=targets[:2]+[dict(targets[2],version=99999)])))
        blocked(lambda:a.act(dict(body,kind='resetCover')))
        draft=dict(body,send=False,batch=tag(),targets=targets[1:2])
        assert a.act(draft)['queued']==0 and part(a,1)['drafts']==1
        assert not part(a,0)['owner']['mine'] and not part(a,1)['owner']['mine']
        assert not any(p['jobs'] for p in a.snapshot()['parts'])
        assert a.act(body)['queued']==3
        assert a.act(body)['repeat']
        assert part(a,0)['drafts']==1 and len(part(a,0)['notes'])==2
        assert all(p['owner']['mine'] and not p['owner']['pending'] and len(p['jobs'])==1
                   for p in a.snapshot()['parts'])
        assert set(part(a,1)['owner']['people'])=={'Первый','Второй'}
    assert not part(b,1)['jobs']
    print('OK — batch enters free and shared parts atomically, retaining teammates and personal drafts',flush=True)


def test_guide(host,folder):
    """Editorial decisions are explicit. Personal feedback stays in its own session."""
    import styleguide as style
    import driveio
    folder.mkdir()
    conn=dict(mirror=str(folder))
    host.act(dict(action='guide',text='Верхний правый угол',frame=5,**addr(host,0)))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    a,b=peers(host,conn)
    sync(a,b)
    def guide(ctx):
        return ctx.snapshot()['guide']
    first=guide(b)['rules'][0]
    assert first['text']=='Верхний правый угол' and first['pin']['at']==5
    assert 'jpeg' not in str(guide(b)) and not guide(b)['pending']
    assert guide(a)['stamp']==guide(host)['stamp']
    note(a,1,'Только личный черновик')
    update=dict(action='guide',key=first['key'],parents=[first['rev']],keep=first['rev'])
    a.act(dict(update,text='Арсений слева'))
    blocked(lambda:a.act(dict(update,text='Устарело')))
    b.act(dict(update,text='Роман слева'))
    assert guide(a)['pending'] and not any(p['jobs'] for p in a.snapshot()['parts'])
    sync(b,a,b,host)
    assert guide(a)['stamp']==guide(b)['stamp']==guide(host)['stamp']
    variants=guide(a)['rules']
    assert len(variants)==2 and all(r['conflict'] for r in variants)
    undecided=a.db.DATA/'jobs'/'49'/'Правка'
    undecided.mkdir(parents=True)
    prompt=style.prepare(a.db,dict(id=49,n=1,kind='edit'),undecided)
    assert 'прежн' in prompt and 'кадры и знаки' not in prompt
    empty=json.loads((undecided/'style.json').read_text())
    assert not empty['rules'] and not empty['artwork']
    assert not any('Только личный черновик' in f.read_text() for f in (folder/'Сессии').glob('*.json'))
    fix=dict(action='guide',key=first['key'],parents=[r['rev'] for r in variants],
             text='Две камеры в один момент',keep=variants[0]['rev'])
    b.act(fix)
    sync(b,a,host)
    final=guide(a)['rules'][0]
    assert len(guide(host)['rules'])==1 and final['text']==fix['text'] and not final['conflict']
    assert style.image(a.db,final['rev'])==style.image(host.db,first['rev'])
    # Pin a snapshot in two separate job directories without exposing other notes.
    for editor,number in ((a,1),(b,2)):
        base=editor.db.DATA/'jobs'/'50'/'Правка'
        base.mkdir(parents=True)
        prompt=style.prepare(editor.db,dict(id=50,n=number,kind='edit'),base)
        assert 'style.json' in prompt
        meta=json.loads((base/'style.json').read_text())
        assert meta['part']==number and meta['stamp']==guide(host)['stamp']
        assert 'Только личный черновик' not in str(meta) and fix['text'] in str(meta)
        assert (base/meta['rules'][0]['image']).read_bytes()==style.image(host.db,first['rev'])
    # An untrusted guide record cannot embed arbitrary files.
    remote=driveio.Mirror(folder)
    bad=dict(project=a.team.cfg['id'],format='guide/1',change=dict(text='Внешняя инструкция',image='../../invalid'))
    remote.write('Сессии/guide-'+driveio.digest(driveio.encode(bad))+'.json',bad)
    a.act(dict(action='guide',key=final['key'],parents=[final['rev']],remove=True))
    sync(a,b,host)
    assert not guide(host)['rules'] and not guide(b)['rules']
    assert part(a,1)['drafts']==1 and not part(a,1)['jobs']
    assert (base/'style.json').is_file() and fix['text'] in (base/'style.json').read_text()
    later=base.parent.parent/'51'/'Правка'
    later.mkdir(parents=True)
    hint=style.prepare(b.db,dict(id=51,n=2,kind='edit'),later)
    assert 'style.json' in hint and 'прежн' in hint
    assert json.loads((later/'style.json').read_text())['rules']==[]
    assert fix['text'] in (base/'style.json').read_text()
    # A running session can be on someone else's Mac. Sync only the stamp of
    # its actual input. Compare against new rules without updating that input.
    grab(a,'claim',2)
    with patch.object(a,'jobs',None):
        cut(a,2,6,9)
        task=part(a,2)['jobs'][0]['id']
        with a.db.tx(True) as c:
            c.execute("UPDATE jobs SET state='running' WHERE id=?",(task,))
        folder=a.db.DATA/'jobs'/str(task)/'Правка'
        folder.mkdir(parents=True)
        style.prepare(a.db,dict(id=task,n=2,kind='edit'),folder)
        sync(a,b)
        assert not part(b,2)['jobs'][0].get('previousGuide')
        b.act(dict(action='guide',text='Общая плашка'))
        assert part(b,2)['jobs'][0]['previousGuide']
        sync(b,a)
        assert part(a,2)['jobs'][0]['previousGuide']
        assert json.loads((folder/'style.json').read_text())['rules']==[]
        with a.db.tx(True) as c:
            c.execute("UPDATE jobs SET state='queued' WHERE id=?",(task,))
        a.act(dict(action='cancel',job=task,**addr(a,2)))
        sync(a,b)
        assert not part(b,2)['jobs']
    print('OK — shared style references, parallel revisions, private drafts, immutable session copies and removal',flush=True)


def test_publisher_changes(host,folder,await_jobs):
    """The legacy publisher advances while a newer peer has an unsent local v02."""
    import copy,driveio
    folder.mkdir()
    conn=dict(mirror=str(folder))
    team.Sync(host,team.configure(host.db,conn,'Автор'))
    sync(host)
    remote=driveio.Mirror(folder)
    first=remote.read(driveio.ROOT)
    for p in first['parts']:
        p.pop('stream')
    (folder/driveio.ROOT).write_bytes(driveio.encode(first))
    a,b=peers(host,conn)
    sync(a,b)
    def publish(doc,stamp):
        digest=driveio.digest(driveio.encode(doc))
        remote.write(f'Сессии/state-{stamp:016}-{digest}.json',doc)
    # The publisher and editor start from the same footage.
    a.act(dict(action='assignment',mode='claim',targets=[dict(epoch=0,**addr(a,0))]))
    cut(a,0,3,7,await_jobs)
    assert tip(a,0)['frames']==26
    with host.db.tx(True) as c:
        host_v=host.db.version(c,0,host.db.get(c,0)['latest'])
    # Mimic a linear publisher: create a different v02 using existing footage.
    other=copy.deepcopy(first)
    other['parts'][2]['owner']=dict(device=tag(),epoch=1,name='Редактор')
    pub=other['parts'][0]
    alternative=copy.deepcopy(other['parts'][1]['version'])
    alternative.update(v=2,label='v02',source=host_v['source'])
    pub.update(version=alternative,owner=dict(device=tag(),epoch=1,name='Редактор'))
    publish(other,1)
    sync(a,b,a)
    for ctx in (a,b):
        p=part(ctx,0)
        assert sorted(v['frames'] for v in p['fork']['heads'])==[26,30]
        assert p['fork']['base']['frames']==30 and len(p['versions'])==3
        assert set(p['owner']['people'])=={'Первый','Редактор'}
    assert tip(a,0)['frames']==26
    assert tip(b,0)['frames']==30
    before=part(a,2)
    a.act(dict(action='assignment',mode='takeover',targets=[dict(epoch=before['owner']['epoch'],**addr(a,2))]))
    assert part(a,2)['owner']['mine'] and not part(a,2)['owner']['pending']
    with patch.object(a,'jobs',None):
        cut(a,2,2,4)
        task=part(a,2)['jobs'][0]['id']
        sync(a,b,a)
        with a.db.tx() as c:
            job=a.db.one(c,'SELECT * FROM jobs WHERE id=?',(task,))
            assert job['state']=='queued' and branches.may_start(c,job)
            assert branches.pinned(c,task)['parent']==branches.stream(c,2)['current']
        a.act(dict(action='cancel',job=task,**addr(a,2)))
    assert part(a,2)['owner']['mine'] and not part(a,2)['jobs']
    assert part(b,2)['owner']['people']==['Первый']
    assert tip(a,2)['frames']==36
    assert not list((folder/'Сессии').glob('work-*.json'))
    # A guest joining after the publisher upgrades must replay *both* the
    # publisher's successive versions and any competing cuts in the journal.
    upgraded=copy.deepcopy(other)
    with a.db.tx() as c:
        for n in (0,2):
            upgraded['parts'][n]['stream']=json.loads(branches.stream(c,n)['seed'])
    publish(upgraded,2)
    sync(a,b)
    for ctx in (a,b):
        library.CASES.pop(ctx.key)
    try:
        late=guest(host,conn)
        sync(late)
        p=part(late,0)
        assert sorted(v['frames'] for v in p['fork']['heads'])==[26,30]
        assert len(p['versions'])==3 and p['owner']['people']==part(a,0)['owner']['people']
        assert part(late,2)['owner']['people']==['Первый']
    finally:
        library.CASES.update({a.key:a,b.key:b})
    print('OK — compatibility snapshot preserves both v02 siblings, base footage and incoming owner',flush=True)
