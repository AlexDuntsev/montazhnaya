"""Offline checks for the paired editor. No accounts or external services."""
import copy
import json
import sqlite3
import uuid
from unittest.mock import patch
import intent
import humor
import providers
import continuity as qa
from test_continuity import blocked

def test_intent(ctx,folder):
    folder.mkdir()
    with patch.object(providers,'executable',return_value='/unit/codex'):
        for sid in (None,str(uuid.uuid4())):
            argv,_=providers.invocation('codex','test',folder,sid,studio=True)
            assert argv[argv.index('--model')+1]=='gpt-6.3-astra'
            assert argv[argv.index('--effort')+1]=='high'
            assert ('resume'in argv)==bool(sid) and ('--no-subagents'in argv)!=bool(sid)
            if sid:assert argv.index('resume')<argv.index('--effort')<argv.index(sid)
        argv,_=providers.invocation('codex','test',folder,None,studio=True,read_only=True,images=[folder/'frame.jpg'])
        assert 'read-only' in argv and '--ephemeral' in argv and str(folder/'frame.jpg') in argv
        for provider in providers.NAMES:
            argv,_=providers.invocation(provider,'task',folder,None)
            assert '--effort' not in argv and providers.STUDIO_MODEL not in argv
    assert not intent.local(ctx.db)
    source=dict(v=6,frames=900,spans=json.dumps([[1000,1300,0,'cut'],[1300,1550,None,'out'],[1550,2150,300,'cut']]))
    notes=[dict(id=20,source_version=5,lane='film',frame=777,end=None,original=qa.tc(1560),time=qa.tc(777)),
           dict(id=30,source_version=6,lane='raw',frame=400,end=450,original=qa.tc(1400),time=qa.tc(400))]
    assert intent.anchor(source,notes[0])==(310,311,'mapped',[310])
    assert intent.anchor(source,notes[1])==(300,350,'gap',[])
    assert intent.anchor(source,dict(notes[0],source_version=6))[:3]==(777,778,'exact')
    assert intent.anchor(source,dict(notes[0],whole=True))[:3]==(0,900,'whole')
    assert intent.anchor(source,dict(notes[0],original=None))[2]=='search'
    repeated=dict(source,spans=json.dumps([[1550,1740,0,'cut'],[1550,1740,495,'cut']]))
    assert intent.anchor(repeated,notes[0])[2:]==('repeat',[10,505])
    windows=intent.group_bounds(source,notes)
    spans=[dict(w,request=n,after=dict(start=0,end=600),speech=[[51,70,'А'],[71,94,'кто'],[95,131,'платит?']]) for w,n in zip(windows,notes)]
    payload=dict(id='ctx',regions=spans)
    items=[dict(id=x['id'],status='ready',speaker='Зритель',meaning='Реплика перед курсором',lane='after',
                frame=85,context='Кто оплачивает доставку?',quote='кто платит',keep='Подводка и ответ',
                test='Зритель виден во время вопроса',topics=['question','guest','timing'],proposal=['public','question','hold','answer']) for x in notes]
    accepted=intent.interpret(payload,dict(id='ctx',comments=items))
    assert len(accepted)==2 and accepted[0]['target']['start']==310
    for new in [items[:1],items[::-1],items[:1]*2]+[[dict(items[0],**k),items[1]]for k in (
            dict(frame=901),dict(frame=567),dict(quote='Другая строка'),dict(status='uncertain'),dict(topics=['someone@example.test']))]:
        blocked(lambda:intent.interpret(payload,dict(id='ctx',comments=new)))
    # Nothing from user prose or editor output is a valid consulting field.
    private='Do not share this private comment'
    marked=[dict(row,comment=private,speaker=private,meaning=private,quote=private) for row in accepted]
    with patch.object(humor,'outline',return_value=['Разговор с ведущим.']):
        obj=humor.advisory_input(ctx.db,0,marked)
        assert private not in str(obj) and len(obj['edits'])==2
        assert list(obj['edits'][0])==['index','needs','sequence']
        blocked(lambda:humor.advisory_input(ctx.db,0,[dict(marked[0],topics=[private])]))
    brief=dict(comments=accepted,notes=qa.digest(notes))
    assert [q['frame'] for q in intent.mapped_notes(notes,brief)]==[310,300]
    blocked(lambda:intent.mapped_notes(notes[::-1],brief))
    region=dict(id=1,start=50,end=700,speech=spans[0]['speech'])
    body=dict(regions=[region],requests=dict(comments=[dict(e,reviewFrame=140)for e in accepted]))
    result=[dict(id=x['id'],region=1,verdict='ok',frame=142,meaning='Вопрос есть',picture='Зритель в Zoom',
                 humor='Подводка цела',reason='Реплика целиком',quote='кто платит') for x in accepted]
    assert not intent.per_comment(body,dict(comments=result))
    for bad in [None,[],result[:1],result[::-1],result[:1]*2]+[[dict(result[0],**k),result[1]] for k in (
            dict(humor=''),dict(picture='ок'),dict(quote='мимо'),dict(frame=800),dict(verdict='uncertain'),dict(region=2))]:
        blocked(lambda:intent.per_comment(body,dict(comments=bad)))
    fixes=intent.per_comment(body,dict(comments=[result[0],dict(result[1],verdict='fix')]))
    assert len(fixes)==1 and fixes[0][1]['request']['id']==30
    assert intent.relocate(100,dict(shots=[dict(a=0,b=60),dict(a=175,b=250)]),135)==60
    assert intent.relocate(177,dict(shots=[dict(a=0,b=60),dict(a=175,b=250)]),135)==62
    with sqlite3.connect(':memory:') as c:
        c.executescript("""CREATE TABLE versions(id,n,sha);
        INSERT INTO versions VALUES (17,2,'before');
        CREATE TABLE notes(id,job,n,state,version,at);
        INSERT INTO notes VALUES(20,1,2,'sent',17,12),(30,1,2,'sent',17,26),(40,NULL,2,'draft',17,26);""")
        for name in ('text','lane','until','src','whole','refs'):
            c.execute('ALTER TABLE notes ADD COLUMN '+name)
        j=dict(id=1,n=2,version=17)
        brief.update(job=1,part=2,version=17,film='before',selection=qa.digest(intent.sent_notes(c,j)))
        brief['id']=qa.digest(brief)
        sheet=qa.straight(450)
        receipt=dict(state='passed',brief=brief['id'],film='after',plan=qa.digest(sheet),reviewed=[20,30])
        proof=dict(brief=brief,receipt=receipt)
        intent.verify_commit(c,j,proof,'after',sheet)
        blocked(lambda:intent.verify_commit(c,j,proof,'other',sheet))
        blocked(lambda:intent.verify_commit(c,j,proof,'after',qa.straight(451)))
        wrong=copy.deepcopy(proof)
        wrong['brief']['comments'][0]['meaning']='Другая задача'
        blocked(lambda:intent.verify_commit(c,j,wrong,'after',sheet))
        c.execute("UPDATE notes SET text='другой запрос' WHERE id=30")
        blocked(lambda:intent.verify_commit(c,j,proof,'after',sheet))
        c.execute('UPDATE notes SET text=NULL WHERE id=30')
        c.execute('UPDATE notes SET job=1,state="sent" WHERE id=40')
        blocked(lambda:intent.verify_commit(c,j,proof,'after',sheet))
    test_recheck(folder)
    print('OK — Astra high, raw and older cues, isolated Opus advice, every note checked before registration',flush=True)

def test_recheck(folder):
    """Retry a real failed selection alongside a private draft without resubmitting it."""
    import contextlib
    from types import SimpleNamespace
    import portable, recheck, reviewdb as db
    root=folder/'jobs'/'12'
    edit=root/'Правка'
    check=root/'Проверка логики'/'проход-test'/'01'
    edit.mkdir(parents=True)
    check.mkdir(parents=True)
    movie=root/'film.mp4'
    movie.write_bytes(b'changed')
    (root/'result.txt').write_text('Собран комментарий 1.')
    raw=folder/'original.mp4'
    raw.write_bytes(b'Zoom and local cameras')
    db.clone(raw,edit/'review.mp4')
    doc=edit/'build.txt'
    doc.write_text('Ответ и смех на одном плане.')
    source=dict(path=raw,start=310,frames=460,clock=7500,spans=[],description=doc,sha256=db.sha(raw))
    src=qa.review_copy(db,check,source)
    assert src['sha256']==db.sha(raw) and src['editorNotes']==doc.read_text()
    assert src['rawStart']==310 and src['rawFrames']==460 and src['zoomFrame']==7500
    assert (check/src['file']).read_bytes()==raw.read_bytes()
    blocked(lambda:qa.review_copy(db,check,dict(source,start=-1)))
    blocked(lambda:qa.review_copy(db,check,dict(source,frames=0)))
    blocked(lambda:qa.review_copy(db,check,dict(source,sha256='other')))
    link=folder/'link.mp4'
    link.symlink_to(raw)
    blocked(lambda:qa.review_copy(db,check,dict(source,path=link)))
    p=dict(n=7,latest=19,provider='codex',busy=False,approved=None)
    v=dict(id=19,n=7,frames=500,sha='first',raw=raw,raw_start=310,raw_frames=460)
    plan=portable.validate(qa.straight(411),v)
    db.atomic_json(edit/'plan.json',plan)
    notes=[dict(id=20,comment='Сохранить ответ',lane='film',frame=35)]
    with sqlite3.connect(':memory:')as c:
        c.row_factory=sqlite3.Row
        c.executescript("""
        CREATE TABLE notes(id,job,n,state,version,at,text,lane,until,src,whole,refs,author);
        INSERT INTO notes VALUES(20,12,7,'sent',19,35,'Сохранить ответ','film',NULL,NULL,0,'[]',NULL);
        INSERT INTO notes VALUES(21,NULL,7,'draft',19,41,'Не отправлял','film',NULL,NULL,0,'[]',NULL);
        CREATE TABLE revision_jobs(job);
        CREATE TABLE jobs(id,n,version,state,kind,provider,approve,ended,started,detail,output,attempt);
        INSERT INTO jobs VALUES(12,7,19,'failed','edit','codex',1,5,4,'Ошибка',NULL,1);
        """)
        brief=dict(selection=qa.digest(intent.sent_notes(c,dict(id=12,n=7))),job=12,part=7,
                   version=19,film='first',comments=notes,notes=qa.digest(notes))
        brief['id']=qa.digest(brief)
        db.atomic_json(edit/'brief.json',brief)
        report=dict(plan=qa.digest(plan),film=db.sha(movie),requests=dict(id=brief['id']),notes=notes,source=src)
        report['id']=qa.digest(report)
        db.atomic_json(check/'check.json',report)
        db.atomic_json(root/'continuity.json',dict(state='checking',source='first'))
        c.execute("UPDATE notes SET job=NULL,state='draft'")
        j=db.one(c,'SELECT * FROM jobs')
        ctx=SimpleNamespace(DATA=folder,version=lambda *args:v,HAS_PITCH=True,GENERIC=False,
                            tx=lambda:contextlib.nullcontext(c),Conflict=db.Conflict,log=lambda *args:None)
        with patch.object(intent,'local',return_value=True),patch.object(humor,'enabled',return_value=True), \
             patch.object(recheck.ownership,'guard'),patch.object(recheck.ownership,'identity',return_value=None):
            assert recheck.available(ctx,c,j,p)==1
            for other in (dict(p,busy=True),dict(p,approved=19),dict(p,latest=20),dict(p,provider='claude')):
                assert recheck.available(ctx,c,j,other)==0
            with patch.object(intent,'local',return_value=False):
                assert recheck.available(ctx,c,j,p)==0
            c.execute("UPDATE notes SET author='друг' WHERE id=20")
            assert recheck.available(ctx,c,j,p)==0
            c.execute("UPDATE notes SET author=NULL,text='изменено' WHERE id=20")
            blocked(lambda:recheck.queue(ctx,c,12,p))
            c.execute("UPDATE notes SET text='Сохранить ответ' WHERE id=20")
            assert recheck.queue(ctx,c,12,p)==dict(job=12)
            assert db.one(c,'SELECT state,approve FROM jobs')==dict(state='queued',approve=0)
            assert [tuple(x)for x in c.execute('SELECT id,state,job FROM notes ORDER BY id')]==[
                (20,'sent',12),(21,'draft',None)]
            blocked(lambda:recheck.queue(ctx,c,12,p))
            def retry():return recheck.candidate(ctx,j,v,notes,root)
            assert retry()==(brief,plan)
            blocked(lambda:recheck.candidate(ctx,j,v,[],root))
            for f in [movie,raw,edit/'review.mp4']:
                original=f.read_bytes()
                f.write_bytes(b'modified')
                blocked(retry)
                f.write_bytes(original)
            db.atomic_json(edit/'plan.json',qa.straight(403))
            blocked(retry)
            assert db.one(c,'SELECT * FROM notes WHERE id=21')['job'] is None
    print('OK — original source and cut pinned, private drafts untouched on recheck',flush=True)
