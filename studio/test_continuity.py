"""Black-box checks with real video. No login, network service or model is required."""
import contextlib
from pathlib import Path
import sqlite3
from unittest.mock import patch

import continuity as qa
import updateguard as guard

def blocked(call):
    try:call()
    except qa.Conflict:return
    raise AssertionError('Expected the previous edit to be protected.')

def test_continuity(ctx,folder):
    folder.mkdir()
    prior=qa.straight(1800)
    proposed=dict(shots=[dict(a=0,b=360),dict(a=420,b=1440),dict(a=1470,b=1800)],captions=[])
    assert qa.changes(prior,proposed)==[(360,420,360,360),(1440,1470,1380,1380)]
    regions=qa.windows(prior,proposed,[])
    assert regions==[dict(id=1,start=120,end=600,beforeStart=120,beforeEnd=660),
                     dict(id=2,start=1140,end=1620,beforeStart=1200,beforeEnd=1710)]
    assert qa.windows(prior,proposed,[{'whole':True}])[0]['end']==1710
    assert len(qa.windows(prior,proposed,[],direct=True))==1
    assert qa.windows(prior,proposed,[dict(lane='film',frame=915)])[1]['start']==615
    assert not qa.changes(prior,dict(shots=[dict(a=0,b=72),dict(a=72,b=1800)],captions=[]))
    assert qa.changes(prior,dict(shots=prior['shots'],captions=[dict(a=60,b=82,text='Да')]))
    # A repair may shift good neighbouring shots but cannot rewrite or remove them.
    qa.validate_repair(proposed,prior,regions)
    blocked(lambda:qa.validate_repair(proposed,prior,regions[:1]))
    blocked(lambda:qa.validate_repair(proposed,proposed,regions))
    blocked(lambda:qa.validate_repair(proposed,qa.straight(1700),regions))
    sample=dict(id='proof',regions=[dict(id=1,start=120,end=600,speech=[[0,8,'Кто'],[9,20,'платит?']])])
    line=dict(id=1,verdict='ok',frame=376,before='Кто платит?',after='Курьер.',reason='Ответ на прямой вопрос.',quote='Кто платит')
    assert not qa.evaluate(sample,dict(id='proof',regions=[line]))
    for invalid in [dict(id='old',regions=[line]),dict(id='proof',regions=[])]+[
        dict(id='proof',regions=[dict(line,**params)]) for params in [
            dict(verdict='uncertain'),dict(quote='Другая реплика'),dict(frame=600),dict(id=2),dict(reason='OK')]]:
        blocked(lambda:qa.evaluate(sample,invalid))

    db=ctx.db
    with db.tx() as c:
        v=db.version(c,0,db.get(c,0)['latest'])
    src=Path(v['path'])
    initial=db.sha(src)
    edit=folder/'editor'
    edit.mkdir()
    plan=dict(shots=[dict(a=0,b=9),dict(a=16,b=30)],captions=[])
    repaired=dict(shots=[dict(a=0,b=13),dict(a=16,b=30)],captions=[])
    out=folder/'cut.mp4'
    def render(p,w,f):ctx.project.makevideo(p,src,w,f)
    render(plan,folder,out)
    class Agent:
        def __init__(self):self.actions=[]
        def notice(self,job,message):pass
        def execute(self,job,prompt,cwd,resume):
            assert job['provider']=='antigravity'
            self.actions.append(job['kind'])
            if job['kind']=='check':
                assert not resume
                manifest=db.load(cwd/'check.json')
                assert manifest['film']==db.sha(out)
                assert manifest['regions'][0]['after']['file']=='001-after.mp4'
                assert manifest['edits'][0][0]==(9 if len(self.actions)==1 else 13)
                item=dict(line,frame=10,verdict='fix' if len(self.actions)==1 else 'ok')
                db.atomic_json(cwd/'report.json',dict(id=manifest['id'],regions=[item]))
            else:
                assert resume and job['kind']=='repair'
                req=next(cwd.glob('стыки-*/request.json'))
                assert db.load(req)['plan']==plan and (req.parent/'001-after.mp4').is_file()
                db.atomic_json(req.parent/'corrected.json',repaired)
            return 'Готово'
    agent=Agent()
    j=dict(kind='edit',id=37,n=0,provider='antigravity')
    def start():
        return qa.review(db,agent,j,folder,qa.straight(30),plan,src,out,[dict(frame=11,lane='film',comment='Сохрани вопрос.')],
                         'Монтаж',edit,lambda p:ctx.project.check_plan(p,30),render)
    done,text=start()
    assert done==repaired and 'повторно' in text and agent.actions==['check','repair','check']
    assert db.probe(out)==(27,1920,1080) and db.sha(src)==initial
    record=db.load(folder/'continuity.json')
    assert record['state']=='passed' and record['film']==db.sha(out) and record['attempts']==2
    with patch.object(agent,'execute',return_value='OK'):blocked(start)
    assert db.load(folder/'continuity.json')['state']!='passed'
    assert db.sha(src)==initial
    with db.tx() as c:assert db.get(c,0)['latest']==v['id']
    print('OK — changed intervals, exact speech quotes, isolated review, scoped repair, actual re-render and failed report',flush=True)

    with patch.object(guard,'contexts',return_value=[ctx]):
        with guard.mutation():assert not guard.prepare()['ready']
        with patch.object(guard,'backup',side_effect=OSError('full')):
            assert guard.prepare().get('failed') and guard.status()['ready']
        try:
            assert guard.prepare()['ready'] and not guard.status()['ready']
            def mutate():
                with guard.mutation():pass
            blocked(mutate)
            fn=next((guard.SUPPORT/'Резерв перед обновлением').glob('*/*.sqlite3'))
            with contextlib.closing(sqlite3.connect(fn.as_uri()+'?mode=ro',uri=True)) as c:
                assert c.execute('PRAGMA quick_check').fetchall()==[('ok',)]
                assert c.execute('SELECT COUNT(*) FROM versions').fetchone()[0]>=3
        finally:guard.release()
        assert guard.status()['ready']
    print('OK — update refused during writes, rollback on backup failure, verified database snapshot and restart guard',flush=True)
