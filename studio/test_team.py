"""Isolated round-trips between two project libraries. No accounts or network in this suite."""
import base64
import json
from pathlib import Path
import uuid
from unittest.mock import patch
import subprocess

import collaboration as team
import driveio as io
import library
import providers
import reviewdb as db


def blocked(function):
    try:
        function()
    except db.Conflict:
        return
    raise AssertionError('Expected conflict')


def tag():
    return uuid.uuid4().hex


def addr(ctx,n):
    return {'n':n,'version':ctx.snapshot()['parts'][n]['latest']}


def note(ctx,n,text='Момент',at=2,end=None,lane='film'):
    return ctx.act(dict(action='save',nonce=tag(),text=text,at=at,until=end,lane=lane,**addr(ctx,n)))


def test_engines(ctx):
    x=ctx.db
    old=str(uuid.uuid4())
    with x.tx(True) as c:
        c.execute('UPDATE parts SET session=? WHERE n=2',(old,))
    x.init()
    with x.tx() as c:
        assert c.execute("SELECT sid FROM sessions WHERE n=2 AND provider='codex'").fetchone()[0]==old
    ctx.act(dict(action='provider',provider='claude',n=None))
    ctx.act(dict(action='provider',provider='antigravity',n=1))
    with x.tx(True) as c:
        for i in [0,1]:
            x.export_job(c,i,x.get(c,i)['latest'])
    ctx.act(dict(action='provider',provider='codex',n=None,reset=True))
    with x.tx(True) as c:
        assert [r[0] for r in c.execute("SELECT provider FROM jobs WHERE state='queued' ORDER BY id")]==['claude','antigravity']
        c.execute("UPDATE jobs SET state='cancelled' WHERE state='queued'")
    blocked(lambda:ctx.act(dict(action='provider',provider='bad-flag',n=0)))
    # Mock external executables, exercise production argv, stdin, parsing, resume and persistence.
    from io import BytesIO
    class Child:
        pid=123
        def __init__(self,args,**kw):
            self.stdin=BytesIO()
            self.stdin.close=lambda: None
            self.stdout=BytesIO((json.dumps(init)+'\n'+json.dumps(final)+'\n').encode())
            self.cmd=args
            calls.append(self)
        def wait(self):
            return 0
    calls=[]
    with patch.object(providers,'executable',side_effect=lambda key:'/unit/'+key),patch.object(subprocess,'Popen',Child):
        for i,key in enumerate(providers.NAMES):
            sid=str(uuid.uuid4())
            if key=='codex':
                init=dict(type='thread.started',thread_id=sid)
                final=dict(type='turn.completed')
            elif key=='claude':
                init=dict(type='system',subtype='init',session_id=sid)
                final=dict(type='result',session_id=sid,subtype='success',is_error=False,result='Сделано')
            else:
                init=dict(event='init',conversation_id=sid)
                final=dict(event='result',result=dict(conversation_id=sid,status='SUCCESS',response='Сделано'))
            req=dict(id=500+i,n=0,provider=key)
            for loop in range(2):
                result=ctx.worker.execute(req,'Образец',x.ROOT)
                args=calls[-1].cmd
                assert (sid in args)==bool(loop)
                assert args[0]=='/unit/'+key and 'Образец' not in args and '--continue' not in args
                assert not any('skip-permission' in arg or 'bypassPermissions' in arg for arg in args)
                wire=calls[-1].stdin.getvalue().decode()
                if key=='antigravity':
                    assert json.loads(wire)['message']['content']=='Образец'
                else:
                    assert wire=='Образец'
                if key!='codex':
                    assert result=='Сделано'
            with x.tx() as c:
                assert c.execute('SELECT sid FROM sessions WHERE n=0 AND provider=?',(key,)).fetchone()[0]==sid
        try:
            ctx.worker.execute(dict(req,n=1),'Образец',x.ROOT)
        except x.Conflict:
            pass
        else:
            raise AssertionError('session reuse across fragments')
        broken=providers.Reply('claude')
        broken.feed(b'{"type":"result","subtype":"success","is_error":true}')
        assert broken.failed and not broken.done
    print('OK — three CLI protocols, session migration, independent resume and provider pinning',flush=True)


def guest(host,connection):
    started=library.STARTED
    library.STARTED=False
    library.CASES.pop(host.key)
    try:
        key=team.join(library,connection,'Соавтор')['id']
        return library.get(key)
    finally:
        library.CASES[host.key]=host
        library.STARTED=started


def test_transport():
    from tempfile import TemporaryDirectory
    sample='h'*22
    remote=io.Drive(sample)
    def result(rc,err=b''):
        return subprocess.CompletedProcess(['gdrive'],rc,b'[]',err)
    # The CLI includes flag names in the usage footer. They are not actual errors.
    with patch.object(io,'tool',return_value='/unit/gdrive'),patch.object(io.time,'sleep') as delay:
        with patch.object(subprocess,'run',side_effect=[
                result(1,b'Error 403: Quota exceeded for requests per minute.'),result(0)]) as call:
            assert remote.items(sample)==[] and call.call_count==2 and delay.called
        with patch.object(subprocess,'run',return_value=result(1,b'Error 403: forbidden\nUsage:\n--quota_project_id')) as call:
            try:
                remote.items(sample)
            except db.Conflict as exc:
                assert 'доступа' in str(exc)
            else:
                raise AssertionError('missing permissions')
            assert call.call_count==1
        with patch.object(subprocess,'run',return_value=result(1,b'network error')) as call:
            blocked(lambda:remote.run('mutate','upload','/unit/file'))
            assert call.call_count==1
        with TemporaryDirectory() as d:
            partial=Path(d)/'partial'
            def transfer(*args,**kwargs):
                assert not partial.exists()
                partial.write_bytes(b'123' if not delay.call_count else b'123456')
                return result(1,b'Error 502') if not delay.call_count else result(0)
            delay.reset_mock()
            with patch.object(subprocess,'run',side_effect=transfer):
                remote.run('readonly','download',sample,'--out',str(partial))
                assert partial.read_bytes()==b'123456'
    print('OK — interrupted read, request limits, permissions and no blind retry of writes',flush=True)


def test_inbox(ctx,peer):
    x=ctx.db
    notes=ctx.snapshot()['parts'][1]['notes']
    received=next(z for z in notes if z['author'])
    draft=next(z for z in notes if not z['author'])
    def req(n):
        return dict(id=n['id'],nonce=n['nonce'],version=n['version'],text=n['text'],latest=addr(ctx,1)['version'])
    row=req(received)
    def send(*items):
        return ctx.act(dict(action='dispatch',selection=list(items)))
    blocked(lambda:peer.act(dict(action='dispatch',selection=[row])))
    blocked(lambda:send(row,req(draft)))
    blocked(lambda:send(dict(row,text='Уже изменили')))
    blocked(lambda:send(row,row))
    assert ctx.snapshot()['parts'][1]['drafts']==2
    with patch.object(ctx,'jobs',None):
        assert send(row)['queued']==1
        blocked(lambda:send(row))
        with x.tx() as c:
            assert c.execute("SELECT state FROM notes WHERE id=?",(draft['id'],)).fetchone()[0]=='draft'
            task=c.execute("SELECT job FROM notes WHERE id=?",(row['id'],)).fetchone()[0]
            assert c.execute('SELECT COUNT(*) FROM notes WHERE job=?',(task,)).fetchone()[0]==1
        ctx.act(dict(action='cancel',job=task,**addr(ctx,1)))
        mine=ctx.act(dict(action='submit',**addr(ctx,1)))['job']
        with x.tx() as c:
            assert c.execute("SELECT id FROM notes WHERE job=?",(mine,)).fetchall()[0][0]==draft['id']
            assert c.execute("SELECT state FROM notes WHERE id=?",(row['id'],)).fetchone()[0]=='draft'
        blocked(lambda:team.configure(x,{'mirror':'unused'},'Автор'))
        ctx.act(dict(action='cancel',job=mine,**addr(ctx,1)))
    assert ctx.snapshot()['parts'][1]['drafts']==2
    print('OK — targeted team feedback does not submit personal drafts',flush=True)


def test_team(host, folder, await_jobs):
    test_transport()
    test_engines(host)
    folder.mkdir()
    x=host.db
    # Previous comments and any unsent material must stay local.
    note(host,1,'Только у автора')
    conn=dict(mirror=str(folder))
    cfg=team.configure(x,conn,'Автор')
    s=team.Sync(host,cfg)
    s.sync()
    for val in ['Только у автора',str(x.ROOT),'session_id','account.conf','/Users/']:
        assert val not in (folder/io.ROOT).read_text()
    assert len(list((folder/'Видео').glob('*.mp4')))==6
    peer=guest(host,conn)
    assert peer.key!=host.key and not peer.jobs
    y=peer.db
    assert peer.snapshot()['cloud']['role']=='peer' and len(peer.snapshot()['parts'])==3
    assert not peer.snapshot()['parts'][1]['notes']
    with y.tx() as c:
        v=y.version(c,0,y.get(c,0)['latest'])
    assert not Path(v['path']).exists()
    peer.team.media(v,'film')
    assert y.sha(v['path'])==v['sha']
    blocked(lambda:peer.act(dict(action='approve',**addr(peer,0))))
    peer.act(dict(action='provider',n=1,provider='codex'))
    # Two distinct installations can use the same Google account and display name.
    def seat(ctx,n):
        return ctx.snapshot()['parts'][n]['owner']
    def take(ctx,*ns,mode='claim'):
        items=[dict(epoch=seat(ctx,n)['epoch'],**addr(ctx,n)) for n in ns]
        return ctx.act(dict(action='assignment',mode=mode,targets=items))
    def tick(*clients):
        for who in clients:
            who.team.sync()
        s.sync()
        for who in clients:
            who.team.sync()
    library.CASES.pop(peer.key)
    try:
        rival=guest(host,conn)
    finally:
        library.CASES[peer.key]=peer
    assert rival.key!=peer.key and rival.team.cfg['device']!=peer.team.cfg['device']
    assert take(peer,0,2)['pending']
    assert take(rival,0)['pending']
    assert not seat(peer,0)['mine']
    # Offline proposals remain drafts on their own computer until delivery.
    note(peer,0,'вырежи',at=8,end=11)
    blocked(lambda:peer.act(dict(action='submit',**addr(peer,0))))
    tick(peer,rival)
    assert seat(peer,0)['mine'] and seat(peer,2)['mine']
    assert seat(rival,0)['held'] and not seat(rival,0)['mine'] and not seat(rival,0)['pending']
    assert seat(rival,0)['info']
    assert not seat(host,0)['mine'] and seat(host,0)['held']
    blocked(lambda:take(host,0))
    blocked(lambda:take(rival,0))
    blocked(lambda:host.act(dict(action='approve',**addr(host,0))))
    blocked(lambda:host.act(dict(action='submit',**addr(host,0))))
    blocked(lambda:rival.act(dict(action='assignment',mode='release',targets=[dict(epoch=seat(rival,0)['epoch'],**addr(rival,0))])))
    # Lock is per part. On the host, a different part can be edited independently.
    take(host,1)
    tick(peer,rival)
    assert seat(host,1)['mine'] and not seat(peer,1)['mine']
    note(peer,1,'Второе окно',at=4)
    offline=folder.with_name(folder.name+'-offline')
    folder.rename(offline)
    peer.act(dict(action='suggest',**addr(peer,1)))
    blocked(peer.team.sync)
    assert peer.snapshot()['parts'][1]['notes'][0]['state']=='sending'
    offline.rename(folder)
    tick(peer)
    s.sync()
    assert host.snapshot()['parts'][1]['drafts']==2
    assert peer.snapshot()['parts'][1]['notes'][0]['state']=='received'
    test_inbox(host,peer)
    # While reviewing another person's part you can only send a suggestion.
    note(host,0,'Реакция в зале',at=2)
    blocked(lambda:host.act(dict(action='submit',**addr(host,0))))
    host.act(dict(action='suggest',**addr(host,0)))
    tick(peer)
    assert any(z['state']=='received' for z in peer.snapshot()['parts'][0]['notes'])
    # No automatic execution on any machine.
    assert not any(z['jobs'] for z in host.snapshot()['parts'])
    # A bad second target cancels the entire operation and a local note stays personal.
    batch=dict(action='batch',kind='caption',text='Общая надпись',placement='top',span='first',
               targets=[addr(peer,0),addr(peer,2)],batch=tag(),send=False)
    blocked(lambda:peer.act(dict(batch,targets=[addr(peer,0),addr(peer,1)])))
    assert peer.snapshot()['parts'][0]['drafts']==1
    blocked(lambda:host.act(batch))
    cover=folder.parent/'art.jpg'
    subprocess.run([x.BIN/'ffmpeg','-v','error','-f','lavfi','-i','color=blue:s=640x360','-frames:v','1',cover],check=True)
    config=dict(action='batch',kind='cover',jpeg=base64.b64encode(cover.read_bytes()).decode(),
                batch=tag(),targets=[addr(peer,0),addr(peer,2)])
    before=addr(peer,0)
    peer.act(config)
    assert peer.act(config)['repeat']
    assert addr(peer,0)==before and not peer.snapshot()['parts'][1]['cover']
    tick(peer,rival)
    assert peer.snapshot()['parts'][2]['cover']==host.snapshot()['parts'][2]['cover']==rival.snapshot()['parts'][2]['cover']
    assert peer.snapshot()['parts'][2]['cover']
    blocked(lambda:rival.act(dict(config,targets=[addr(rival,0)])))
    peer.act(dict(config,kind='resetCover',batch=tag()))
    tick(peer)
    assert not host.snapshot()['parts'][2]['cover']
    # The editor's own dispatcher renders even when the coordinator is offline.
    peer.jobs=peer.worker.Dispatcher()
    peer.act(dict(action='submit',**addr(peer,0)))
    await_jobs(peer)
    assert peer.snapshot()['parts'][0]['versions'][0]['frames']==27
    assert host.snapshot()['parts'][0]['versions'][0]['frames']==30
    blocked(lambda:take(peer,0,mode='release'))
    peer.team.sync()
    assert not host.snapshot()['parts'][0]['jobs']
    tick(peer,rival)
    for ctx in (host,peer,rival):
        p=ctx.snapshot()['parts'][0]
        assert p['versions'][0]['frames']==27 and len(p['versions'])==2
    assert not seat(peer,0)['waiting']
    b2=dict(batch,targets=[addr(peer,0),addr(peer,2)],batch=tag(),send=True)
    assert peer.act(b2)['queued']==2 and peer.act(b2)['repeat']
    await_jobs(peer)
    tick(peer,rival)
    for ctx in (host,peer,rival):
        assert len(ctx.snapshot()['parts'][0]['versions'])==3
        assert len(ctx.snapshot()['parts'][2]['versions'])==2
    # Releasing disables edits locally before the next computer may take over.
    take(peer,0,2,mode='release')
    assert seat(peer,0)['pending']
    blocked(lambda:peer.act(dict(b2,batch=tag(),targets=[addr(peer,0)])))
    tick(peer,rival)
    assert not seat(host,0)['held']
    take(rival,0)
    tick(rival,peer)
    assert seat(rival,0)['mine'] and not seat(peer,0)['mine']
    assert seat(host,1)['mine']
    assert host.snapshot()['parts'][1]['drafts']==2
    print('OK — exclusive claims, separate Macs, delivery, returned edits, manual hand-off, covers and offline approval safety',flush=True)

    # Only the coordinator exports the approved sequence, including both returned edits.
    take(rival,0,mode='release')
    tick(rival,peer)
    for p in host.snapshot()['parts']:
        for row in p['notes']:
            if row['state']=='draft':
                host.act(dict(action='discard',n=p['n'],version=row['version'],id=row['id']))
    for n in (1,0,2):
        host.act(dict(action='approve',**addr(host,n)))
        await_jobs(host)
    tick(rival,peer)
    assert not seat(host,1)['held']
    assert all(ctx.snapshot()['completed']==3 for ctx in (host,peer,rival))
    assert not any('final' in ctx.snapshot() for ctx in (peer,rival))
    receipt=x.load(x.DATA/'assembled.json')
    assert [r['portable'] for r in receipt['clips']]==[True,False,True]
    assert receipt['frames']==27+30+36 and x.probe(receipt['path'])==(93,1920,1080)
    assert x.sha(receipt['path'])==receipt['sha256']
    print('OK — coordinator joined approved local and received editions, clean video and audio only',flush=True)
    # Malformed remote metadata, identical-name conflicts and symlinks are rejected.
    blocked(lambda:io.folder_id('https://drive.google.com.other.net/drive/folders/'+'a'*25))
    blocked(lambda:io.folder_id('https://drive.google.com/file/d/'+'b'*25+'/view'))
    blocked(lambda:io.check_key('Видео/../../outside.mp4'))
    remote=io.Mirror(folder)
    blocked(lambda:remote.write(io.ROOT,{'bad':1}))
    link=folder/'Видео'/'link.mp4'
    link.symlink_to(cover)
    blocked(lambda:remote.download('Видео/link.mp4',folder/'escaped',''))
    fil=next(p for p in (folder/'Видео').glob('*.mp4') if not p.is_symlink())
    blocked(lambda:remote.download('Видео/'+fil.name,folder/'corrupt','0'*64))
    assert not (folder/'corrupt').exists()
    print('OK — two computers, offline queue, unique delivery, batch atomicity, cover, verified media and a returned cut',flush=True)
