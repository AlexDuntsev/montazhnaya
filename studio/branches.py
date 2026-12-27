"""Shared editing without an always-on coordinator.

Every Mac appends immutable operations to the existing project folder. Seats
use observed membership tickets, cuts use explicit parents. Neither the order
in which Drive returns files nor a device's clock decides whose film survives.
The publisher closes an edition. A participant can explicitly reopen its exact revision.
"""
import collections
from contextlib import nullcontext
import json
from pathlib import Path
import re
import uuid

import driveio as io
import parallel
import references
from reviewdb import Conflict, require, enc, now, one, select, atomic_json, tc

KEY = re.compile('[0-9a-f]{32}')
ENTRY = re.compile(r'(?:branch|parallel|rework)-([0-9a-f]{32})-([0-9a-f]{64})\.json')
MOVES = ('claim','join','takeover','release')
NODE = ('cut','merge','pick')


def token():
    return uuid.uuid4().hex


def key(value):
    require(type(value) is str and KEY.fullmatch(value),'Некорректный идентификатор ветки.')
    return value


def install(db, cfg):
    with db.tx(True) as c:
        for query in (
            """CREATE TABLE IF NOT EXISTS streams(
               n INTEGER PRIMARY KEY, root TEXT UNIQUE, seed TEXT, members TEXT, current TEXT, heads TEXT)""",
            """CREATE TABLE IF NOT EXISTS journal(
               id TEXT PRIMARY KEY, clock INTEGER, kind TEXT, body TEXT, state TEXT, checksum TEXT,
               reason TEXT DEFAULT '')""",
            """CREATE TABLE IF NOT EXISTS nodes(
               id TEXT PRIMARY KEY, root TEXT, n INTEGER, vid INTEGER, parents TEXT,
               author TEXT, device TEXT, kind TEXT, plan TEXT, edition INTEGER, stamp INTEGER)""",
            "CREATE INDEX IF NOT EXISTS node_stream ON nodes(root,n)",
            "CREATE INDEX IF NOT EXISTS node_video ON nodes(vid)",
            """CREATE TABLE IF NOT EXISTS worktrees(
               job INTEGER PRIMARY KEY, root TEXT, ticket TEXT, parent TEXT, spec TEXT)""",
            """CREATE TABLE IF NOT EXISTS grants(
               root TEXT, device TEXT, ticket TEXT, PRIMARY KEY(root,device,ticket))""",
            """CREATE TABLE IF NOT EXISTS team_ui(
               n INTEGER PRIMARY KEY, pending INTEGER DEFAULT 0)""",
            "CREATE TABLE IF NOT EXISTS editions(root TEXT PRIMARY KEY, n INTEGER, seed TEXT)",
            "CREATE TABLE IF NOT EXISTS deferred(job INTEGER PRIMARY KEY, vid INTEGER, root TEXT)",
            "CREATE TABLE IF NOT EXISTS activity(n INTEGER,device TEXT,ticket TEXT,stage TEXT,engine TEXT,clock INTEGER,PRIMARY KEY(n,device))",
        ):
            c.execute(query)
        if 'guide' not in {row[1] for row in c.execute('PRAGMA table_info(activity)')}:
            c.execute('ALTER TABLE activity ADD COLUMN guide TEXT')
        c.execute("INSERT OR REPLACE INTO preferences VALUES('actor',?)",(cfg['name'],))
        c.execute("""UPDATE versions SET submitted_by=(SELECT author FROM nodes
                     WHERE vid=versions.id AND n=versions.n AND kind IN ('cut','merge')
                     ORDER BY stamp,id LIMIT 1) WHERE submitted_by IS NULL
                     AND EXISTS (SELECT 1 FROM nodes WHERE vid=versions.id AND kind IN ('cut','merge'))""")
        c.execute('INSERT OR IGNORE INTO editions SELECT root,n,seed FROM streams')
        for n in db.sequence():
            c.execute('INSERT OR IGNORE INTO team_ui(n) VALUES(?)',(n,))
            if cfg['role']=='host' and not stream(c,n) and db.get(c,n)['latest']:
                reset(c,n)
            elif cfg["role"]=="host":
                follow_handover(db,c,n)


def follow_handover(db,c,n):
    """Advance a still-unused host seed along confirmed linear deliveries.

    Never rank unrelated local v numbers. Only host registrations create a
    verified chain from the exact base. Distinct branches, active operations,
    accepted revisions, detached archives and unanswered transfers stay put.
    """
    s=stream(c,n)
    if not s or parallel.active(s) or s['current']!=s['root'] or json.loads(s['heads'])!=[s['root']]:
        return
    seed=json.loads(s['seed'])
    if seed.get('closed') or seed.get('resumeOf'):
        return
    p=db.get(c,n)
    if p['approved'] or p['busy'] or not p['latest']:
        return
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    if (not seat or seat['pending'] or seat['stage'] or seat['epoch']!=seed['epoch']
            or seat['holder']!=seed['owner'] or one(c,'SELECT 1 FROM team_ui WHERE n=? AND pending=1',(n,))
            or one(c,"SELECT 1 FROM jobs WHERE n=? AND state IN ('running','queued')",(n,))
            or one(c,"SELECT 1 FROM activity WHERE n=? AND ticket=? AND stage IN ('running','queued')",(n,s['root']))
            or one(c,"SELECT 1 FROM nodes WHERE root=? AND kind!='base'",(s['root'],))
            or one(c,'SELECT 1 FROM journal WHERE instr(body,?)>0',(s['root'],))):
        return
    root=node(c,s['root'])
    if not root or root['kind']!='base':
        return
    prev=db.version(c,n,root['vid'])
    crossed=prev['id']==p['latest']
    # Uniqueness matters. An independent cut must never be treated as a successor.
    while True:
        candidates=select(c,"""SELECT v.* FROM handovers h JOIN versions v ON v.id=h.vid
                               WHERE h.base=? AND v.n=?""",(prev['id'],n))
        if not candidates:
            break
        if len(candidates)!=1:
            return
        v=candidates[0]
        if (v['v']!=prev['v']+1 or v.get('local_archive') or not v['sha'] or not v['frames']
                or one(c,'SELECT 1 FROM nodes WHERE vid=?',(v['id'],))):
            return
        prev=v
        crossed=crossed or v['id']==p['latest']
    if prev['id']==root['vid'] or not crossed:
        return
    if not Path(prev['path']).is_file() or (prev['raw_frames'] and not Path(prev['raw']).is_file()):
        return
    if db.sha(prev['path'])!=prev['sha']:
        return
    c.execute("UPDATE parts SET latest=?,uploaded=NULL,drive='',touched=? WHERE n=?",(prev['id'],now(),n))
    reset(c,n)
    db.log(c,n,'version','Открыта последняя полученная версия · '+prev['label'],prev['id'])
    return prev['id']



def stream(c,n):
    return one(c,'SELECT * FROM streams WHERE n=?',(n,))


def members(s):
    return json.loads(s['members']) if s else []


def ticket(s,device):
    return next((x['ticket'] for x in members(s) if x['device']==device),None)


def actor(c):
    return one(c,"SELECT value FROM preferences WHERE key='device'")['value']


def make_member(device,name,grant):
    return dict(device=device,name=name,ticket=grant)


def reset(c,n,seed=None):
    """Only invoked by the publisher or when receiving its new edition."""
    import collaboration as co
    p=one(c,'SELECT latest,approved FROM parts WHERE n=?',(n,))
    v=one(c,'SELECT * FROM versions WHERE id=?',(p['latest'],))
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    migrating=seed is None and not stream(c,n)
    if seed is None:
        prior=one(c,'SELECT edition FROM nodes WHERE vid=? ORDER BY edition DESC LIMIT 1',(v['id'],))
        seed=dict(root=token(),owner=seat['holder'],name=seat['who'],epoch=seat['epoch'],
                  sha=v['sha'],edition=prior['edition'] if prior else v['v'],closed=bool(p['approved']))
        if migrating and p['approved']:
            seed['legacyApproval']=True
    root=key(seed['root'])
    require(seed['sha']==v['sha'] and seed['closed'] is bool(p['approved']),'Изменилась основа фрагмента.')
    co.valid_int(seed['epoch'],10**10)
    co.valid_int(seed['edition'],999999,1)
    people=[]
    if seed['owner']:
        require(not seed['closed'],'Утверждённая часть закрыта для монтажа.')
        people=[make_member(key(seed['owner']),co.author(seed['name']),root)]
        c.execute('INSERT OR IGNORE INTO grants VALUES(?,?,?)',(root,seed['owner'],root))
    c.execute('INSERT OR IGNORE INTO editions VALUES(?,?,?)',(root,n,enc(seed)))
    c.execute('INSERT OR REPLACE INTO streams VALUES(?,?,?,?,?,?)',
              (n,root,enc(seed),enc(people),root,enc([root])))
    existing=node(c,root)
    if existing:
        saved=one(c,'SELECT seed FROM editions WHERE root=?',(root,))
        require(existing['n']==n and existing['kind']=='base' and existing['vid']==v['id']
                and json.loads(saved['seed'])==seed,'Изменилась основа сохранённой ветки.')
    else:
        c.execute("INSERT INTO nodes VALUES(?,?,?,?,?,'','','base',NULL,?,?)",
                  (root,root,n,v['id'],'[]',seed['edition'],v['stamp']))
    if not migrating:
        c.execute("UPDATE seats SET pending='',holder=?,who=?,epoch=?,info='',stage='',engine='',synced=? WHERE n=?",
                  (seed['owner'],seed['name'],seed['epoch'],v['v'],n))
    c.execute("UPDATE team_ui SET pending=0 WHERE n=?",(n,))
    cancel_unowned(c,n)


def cancel_unowned(c,n):
    """Do not start a waiting task on a different branch or after a takeover."""
    s=stream(c,n)
    current=ticket(s,actor(c))
    for j in select(c,"""SELECT j.id,w.root,w.ticket FROM jobs j LEFT JOIN worktrees w ON j.id=w.job
                       WHERE j.n=? AND j.state='queued' AND j.kind IN ('edit','resolve')""",(n,)):
        if current and (j['root'] is None or j['root']==s['root'] and current==j['ticket']):
            continue
        c.execute("UPDATE jobs SET state='cancelled',ended=? WHERE id=?",(now(),j['id']))
        c.execute("""UPDATE notes SET job=NULL,state=CASE WHEN author IS NULL THEN 'draft' ELSE 'received' END
                     WHERE job=? AND state='sent'""",(j['id'],))


def node(c,idx):
    return one(c,'SELECT * FROM nodes WHERE id=?',(idx,))


def graph(c,s):
    return {v['id']:v for v in select(c,'SELECT * FROM nodes WHERE root=? AND n=?',(s['root'],s['n']))}


def ranks(c):
    return c.execute('SELECT COALESCE(MAX(clock),0)+1 FROM journal').fetchone()[0]


def operation(c,kind,**payload):
    return dict(id=token(),clock=ranks(c),device=actor(c),
                user=one(c,"SELECT value FROM preferences WHERE key='actor'")['value'],
                kind=kind,**payload)


def put(c,msg,state='out',checksum=None):
    require(len(io.encode(msg))<=io.LIMIT,'Изменения слишком объёмные. Разделите задачу.')
    c.execute("INSERT INTO journal(id,clock,kind,body,state,checksum) VALUES(?,?,?,?,?,?)",
              (msg['id'],msg['clock'],msg['kind'],enc(msg),state,checksum))


def playing(c,n):
    return bool(one(c,"SELECT id FROM jobs WHERE n=? AND state IN ('running','queued') AND kind IN ('edit','resolve')",(n,)))


def outstanding(c,n):
    return bool(one(c,"""SELECT 1 FROM journal j JOIN nodes v ON j.id=v.id
                    WHERE j.state='out' AND v.n=?""",(n,)))


def same_seats(people):
    return io.digest(io.encode(sorted((p['device'],p['ticket']) for p in people)))


def taking(c,pending):
    return bool(pending and one(c,"""SELECT 1 FROM journal WHERE id=? AND kind='takeover'
                AND state IN ('out','seen') AND json_extract(body,'$.continueEditing')=1""",(pending,)))


def change(ctx,body,*,transaction=None):
    """Start work immediately, then fence previous editors after checking Drive."""
    db=ctx.db
    mode=body.get('mode')
    rows=body.get('targets')
    require(mode in MOVES and type(rows) is list and 0<len(rows)<=500,'Выберите фрагменты.')
    enter=mode in ('claim','join')
    if mode=='release':
        require(not ctx.team.cfg['paused'],'Возобновите синхронизацию проекта.')
    # A bulk edit commits its explicit joins and the jobs in one transaction.
    with (db.tx(True) if transaction is None else nullcontext(transaction)) as c:
        device=actor(c)
        targets=[]
        seen=set()
        for row in rows:
            n=row.get('n') if type(row) is dict else None
            require(type(n) is int and n not in seen,'Проверьте выбор.')
            seen.add(n)
            p=db.get(c,n)
            seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
            s=stream(c,n)
            if not s and ctx.peer:
                require(not row.get('root'),'Состав изменился. Проверьте выбор.')
                s=parallel.start(db,c,ctx.team.cfg,n,parallel.origin(c,n))
            require(s,'Откройте свежую версию фрагмента и повторите выбор.')
            group=members(s)
            mine=ticket(s,device)
            stamp=same_seats(group)
            require(row.get('version')==p['latest'] and row.get('epoch')==seat['epoch'] and
                    row.get('roster',stamp)==stamp and row.get('root',s['root'])==s['root'] and
                    row.get('head',s['current'])==s['current'],'Состав или версия изменились. Проверьте выбор.')
            require(not p['approved'] and not p['busy'] and not seat['pending'],'Эта часть уже утверждена или обновляется.')
            if mode=='claim':
                require(not group,'Часть уже заняли. Выберите совместный монтаж или перехват.')
            elif mode=='join':
                require(group and not mine,'Состав участников изменился.')
            elif mode=='takeover':
                require(any(x['device']!=device for x in group),'Нет другого участника для перехвата.')
            elif mode=='release':
                require(mine,'Этот Mac не монтирует выбранную часть.')
                require(not playing(c,n) and not outstanding(c,n),'Дождитесь передачи вашей версии на Диск.')
                for r in select(c,"SELECT body FROM requests WHERE state IN ('new','sent') AND kind IN ('art','cut')"):
                    msg=json.loads(r['body'])
                    require(not any(t and t['n']==n for t in msg.get('targets',[msg.get('base')])),
                            'Дождитесь передачи обложки или монтажа.')
            targets.append(dict(n=n,root=s['root'],epoch=seat['epoch'],roster=stamp,head=s['current'],ticket=mine,
                                **parallel.params(s)))
            if mode=='claim' and not seat['epoch'] and json.loads(s['seed']).get('resumeOf'):
                targets[-1]['resumeOf']=json.loads(s['seed'])['resumeOf']
        if mode=='takeover':
            # Use an ordinary additive grant first. The user can submit work
            # offline. If the roster has moved, only the exclusion is rejected.
            joins=[t for t in targets if not t['ticket']]
            if joins:
                put(c,operation(c,'join',instant=True,targets=joins))
                apply_seats(db,c)
                for t in joins:
                    s=stream(c,t['n'])
                    t.update(ticket=ticket(s,device),roster=same_seats(members(s)),
                             epoch=one(c,'SELECT epoch FROM seats WHERE n=?',(t['n'],))['epoch'])
                    require(t['ticket'],'Состав изменился. Проверьте выбор.')
        msg=operation(c,mode,targets=targets)
        if mode=='takeover':
            msg['continueEditing']=True
        if enter:
            msg['instant']=True
        put(c,msg)
        if enter:
            apply_seats(db,c)
            for t in targets:
                require(ticket(stream(c,t['n']),device)==msg['id'],'Состав изменился. Проверьте выбор.')
        else:
            for t in targets:
                c.execute("UPDATE seats SET pending=?,info='' WHERE n=?",(msg['id'],t['n']))
                db.log(c,t['n'],'info','Можно монтировать. Обновляю состав на Диске.' if mode=='takeover'
                       else 'Освобождаю часть на Диске.',db.get(c,t['n'])['latest'])
    if transaction is None:
        ctx.team.wake.set()
    return dict(pending=mode=='release',count=len(targets))


def checkpoint_id(op,n):
    return io.digest((op+'-'+str(n)).encode())[:32]


def apply_seats(db,c):
    """Replay the same immutable log on each Mac, including overlapping batches.

    Clock + nonce order independent attempts consistently. Takeover fences the
    selected tip with a lightweight checkpoint, so even a late, previously
    started edit can be offered for merge but cannot replace the new cut.
    """
    import revisions
    revisions.receive(db,c)
    rows={s['root']:s for s in select(c,'SELECT * FROM streams')}
    editions={s['root']:s for s in select(c,'SELECT * FROM editions')}
    seeds={k:json.loads(s['seed']) for k,s in editions.items()}
    active={n:([make_member(t['owner'],t['name'],t['root'])] if t['owner'] else []) for n,t in seeds.items()}
    counts={n:t['epoch'] for n,t in seeds.items()}
    barriers={}
    results={}
    waves={}
    for rec in select(c,"""SELECT * FROM journal WHERE
            (state='seen' AND kind IN ('claim','release','join','takeover')) OR
            (state='out' AND kind IN ('claim','join') AND json_extract(body,'$.instant')=1)
            ORDER BY clock,id"""):
        event=json.loads(rec['body'])
        mode=rec['kind']
        device=event['device']
        who=event['user']
        idx=rec['id']
        # Replay against original editions, including retired ones. Approving
        # part A cannot turn a previously rejected A+B request into a grant on B.
        live=event['targets']
        if not all(t['root'] in seeds and editions[t['root']]['n']==t['n'] for t in live):
            continue
        valid=True
        for t in live:
            n=t['root']
            people=active[n]
            own=next((x for x in people if x['device']==device),None)
            if seeds[n]['closed']:
                valid=False
            elif mode=='release':
                valid &= bool(own and own['ticket']==t['ticket'])
            elif mode in ('claim','join'):
                # Offline edits are additive. They never evict a teammate, even
                # if a different roster was published while the Mac was offline.
                concurrent=waves.get(n)==(mode,t['epoch'],t['roster'])
                fresh=(counts[n]==t['epoch'] and same_seats(people)==t['roster'] and
                       bool(people)==(mode=='join'))
                valid &= bool(not own and (event.get('instant') is True or concurrent or fresh))
            else:
                valid &= bool(counts[n]==t['epoch'] and same_seats(people)==t['roster'] and
                              any(p['device']!=device for p in people))
                if event.get('continueEditing') is True:
                    valid &= bool(own and own['ticket']==t['ticket'])
        if valid:
            for t in live:
                n=t['root']
                waves[n]=(mode,t['epoch'],t['roster'])
                if mode=='takeover':
                    active[n]=[]
                    barriers[checkpoint_id(idx,t['n'])]=(t['n'],n,t['head'],who,device)
                    if device==actor(c) and event.get('continueEditing') is True:
                        # Preserve the shared protocol's new ticket, including
                        # on an older replica. Rebind our own unfinished work.
                        c.execute("""UPDATE worktrees SET ticket=? WHERE root=? AND ticket=?
                                     AND job IN (SELECT id FROM jobs WHERE n=? AND state IN ('queued','running'))""",
                                  (idx,n,t['ticket'],t['n']))
                if mode=='release':
                    active[n]=[p for p in active[n] if p['device']!=device]
                else:
                    active[n].append(make_member(device,who,idx))
                    c.execute("INSERT OR IGNORE INTO grants VALUES(?,?,?)",(t['root'],device,idx))
                counts[n]+=1
        results[idx]=valid
    current=actor(c)
    for root,s in rows.items():
        n=s['n']
        prev=one(c,'SELECT * FROM seats WHERE n=?',(n,))
        people=active[root]
        pending=prev['pending']
        settled=pending in results
        if people==members(s) and counts[root]==prev['epoch'] and not settled:
            continue
        mine=any(x['device']==current for x in people)
        lost=ticket(s,current) and not mine and not settled
        lead=people[0] if people else {}
        info=('Состав изменился. Вы продолжаете монтаж вместе.' if settled and not results[pending] and mine and taking(c,pending)
              else 'Состав изменился. Откройте распределение заново.' if settled and not results[pending]
              else 'Часть передана. Черновики и начатый монтаж сохранены.' if lost else '')
        c.execute("UPDATE streams SET members=? WHERE n=?",(enc(people),n))
        c.execute("""UPDATE seats SET holder=?,who=?,epoch=?,stage='',engine='',info=?,pending=? WHERE n=?""",
                  (lead.get('device',''),lead.get('name',''),counts[root],info,'' if settled else pending,n))
        cancel_unowned(c,n)
        db.log(c,n,'info',info or ('Монтаж · '+', '.join(a['name'] for a in people) if people else 'Часть свободна.'),
               db.get(c,n)['latest'])
    return barriers


def bind(c,job,n,spec=None):
    """Pin the exact branch seen at submission, including the selected side of a conflict."""
    s=stream(c,n)
    if not s:
        return
    grant=ticket(s,actor(c))
    require(grant,'Сначала возьмите эту часть в работу.')
    c.execute("INSERT INTO worktrees VALUES(?,?,?,?,?)",(job,s['root'],grant,s['current'],enc(spec or {})))


def pinned(c,job):
    return one(c,'SELECT * FROM worktrees WHERE job=?',(job,))


def may_start(c,j):
    w=pinned(c,j['id'])
    if not w:
        return True
    s=stream(c,j['n'])
    if not s or w['root']!=s['root'] or ticket(s,actor(c))!=w['ticket']:
        return False
    spec=json.loads(w['spec'])
    if spec and not set(spec['parents'])<=set(json.loads(s['heads'])):
        return False
    # A second queued edit follows this editor's preceding result only.
    if not spec and w['parent']!=s['current']:
        tip=node(c,s['current'])
        if tip['device']!=actor(c) or w['parent'] not in ancestors(graph(c,s),s['current']):
            return False
        c.execute('UPDATE worktrees SET parent=? WHERE job=?',(s['current'],j['id']))
    return True


def capture(db,c,j,vid,plan,slides,direct=False):
    """Capture a finished render and its outbox item in the same transaction."""
    w=pinned(c,j['id'])
    if not w:
        return None
    n=j['n']
    s=stream(c,n)
    spec=json.loads(w['spec'])
    parents=spec.get('parents',[w['parent']])
    op=operation(c,'merge' if spec else 'cut',n=n,root=w['root'],ticket=w['ticket'],parents=parents)
    if j.get('submitter'):
        op['user']=j['submitter']
    v=db.version(c,n,vid)
    depth=1+max(node(c,k)['edition'] for k in parents)
    require(depth<=999999,'Лимит версий фрагмента.')
    op['edition']=depth
    if s and s['root']==w['root'] and w['ticket']==s['root'] and parallel.active(s):
        op.update(parallel.params(s))
    op['slides']=bool(slides)
    op['plan']=None if direct else plan
    op['stamp']=v['stamp']
    op['method']=spec.get('method','')
    op['notes']=select(c,"""SELECT x.at,x.until,x.lane,x.text,x.nonce,x.whole,x.author,x.stamp,x.edited,x.refs,v.sha
                    FROM notes x JOIN versions v ON v.id=x.version WHERE x.job=?""",(j['id'],))
    for row in references.unpack(op['notes']):
        row['author']=row['author'] or op['user']
    label=f'v{depth:02}'
    c.execute('UPDATE versions SET label=? WHERE id=?',(label,vid))
    if plan is not None:
        # Store stable references to the parent cuts, independent of local version numbers.
        path=Path(v['path']).parent/'portable.json'
        atomic_json(path,dict(plan=plan,source=v['source'],parents=parents,
                    movie=v['sha'],kind=op['kind'],direct=bool(direct)))
    add_node(c,op,vid)
    if w['root']!=s['root'] or db.get(c,n)['approved']:
        db.log(c,n,'info','Рабочая версия сохранена в истории этого Mac. Утверждение не изменено.',vid)
        return False
    put(c,op)
    # A cut already in progress when the seat changed remains a sibling.
    valid=ticket(s,actor(c))==w['ticket'] and s['current'] in parents
    if valid:
        c.execute('UPDATE streams SET current=? WHERE n=?',(op['id'],n))
    else:
        db.log(c,n,'info','Получена параллельная версия. Оба монтажа сохранены.',vid)
    project(db,c,n,keep=True)
    return valid


def add_node(c,op,vid):
    c.execute('INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?,?)',
              (op['id'],op['root'],op['n'],vid,enc(op['parents']),op['user'],op['device'],op['kind'],
               enc(op.get('plan')) if op.get('plan') else None,op['edition'],op['stamp']))
    if op['kind'] in ('cut','merge'):
        # The publisher will need this credit in future snapshots even after
        # the stream is closed or a different editor takes the seat.
        c.execute('UPDATE versions SET submitted_by=COALESCE(submitted_by,?) WHERE id=? AND n=?',
                  (op['user'],vid,op['n']))


def ancestors(nodes,tip):
    dist={tip:0}
    queue=collections.deque([tip])
    while queue:
        child=queue.popleft()
        for parent in json.loads(nodes[child]['parents']):
            if parent not in dist:
                dist[parent]=dist[child]+1
                queue.append(parent)
    return dist


def common(nodes,heads):
    distances=[ancestors(nodes,h) for h in heads]
    shared=set.intersection(*(set(d) for d in distances))
    require(shared,'Не нашёл общую исходную версию. Обновите проект.')
    return min(shared,key=lambda k:(max(d[k] for d in distances),sum(d[k] for d in distances),k))


def project(db,c,n,keep=False):
    """Project the DAG onto the player. A diverged branch never silently wins."""
    s=stream(c,n)
    if not s:
        return
    nodes=graph(c,s)
    parents={p for item in nodes.values() for p in json.loads(item['parents'])}
    heads=sorted(set(nodes)-parents)
    require(heads and parents<=nodes.keys(),'Неполная история веток. Синхронизируйте проект.')
    cur=s['current']
    if not keep and not playing(c,n) and not db.get(c,n)['approved'] and cur not in heads:
        mine=actor(c)
        candidates=[k for k in heads if cur in ancestors(nodes,k)] or heads
        # A takeover checkpoint protects exactly the previously selected cut.
        cur=max(candidates,key=lambda k:(nodes[k]['kind']=='takeover',nodes[k]['device']==mine,
                                         nodes[k]['edition'],k))
    if not keep and not playing(c,n) and not db.get(c,n)['approved']:
        vid=nodes[cur]['vid']
        if db.get(c,n)['latest']!=vid:
            c.execute("UPDATE parts SET latest=?,uploaded=NULL,drive='',stage='',touched=? WHERE n=?",(vid,now(),n))
            db.log(c,n,'version','Обновлён монтаж · '+nodes[cur]['author'],vid)
    if len(heads)>1 and heads!=json.loads(s['heads']):
        db.log(c,n,'info','Есть параллельные версии. Сравните их или поручите слияние агенту.',nodes[cur]['vid'])
    if heads!=json.loads(s['heads']) or cur!=s['current']:
        c.execute('UPDATE streams SET current=?,heads=? WHERE n=?',(cur,enc(heads),n))


def add_checkpoint(c,idx,details):
    n,root,head,who,device=details
    prev=node(c,head)
    if not prev or prev['root']!=root or prev['n']!=n:
        return False
    add_node(c,dict(id=idx,root=root,n=n,parents=[head],user=who,device=device,kind='takeover',
                    edition=prev['edition'],stamp=prev['stamp']),prev['vid'])
    if device==actor(c):
        # A local render may already be running while the takeover travels.
        # Advance only our pinned jobs, never a teammate's late result.
        c.execute("""UPDATE worktrees SET parent=? WHERE root=? AND parent=? AND ticket=?
                     AND job IN (SELECT id FROM jobs WHERE n=? AND kind='edit' AND state IN ('queued','running'))""",
                  (idx,root,head,ticket(stream(c,n),device),n))
        c.execute("UPDATE streams SET current=? WHERE n=? AND root=? AND current=?",(idx,n,root,head))
    return True


def progress_ok(c,n,device,epoch):
    s=stream(c,n)
    r=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    return bool(s and r['epoch']==epoch and ticket(s,device))


def check_op(msg,cfg,count):
    import collaboration as co
    require(msg.get('project')==cfg['id'] and msg.get('format')=='branches/1','Сообщение из другого проекта.')
    key(msg['device'])
    key(msg['id'])
    co.author(msg['user'])
    co.valid_int(msg['clock'],10**12,1)
    if msg['kind']=='activity':
        import providers
        co.valid_int(msg['n'],count-1)
        key(msg['root'])
        key(msg['ticket'])
        require(msg['stage'] in ('','running','queued') and msg['engine'] in ('','local',*providers.NAMES),
                'Проверьте состояние сессии.')
        if 'guide' in msg:
            require(type(msg['guide']) is str and re.fullmatch('[a-f0-9]{64}',msg['guide']),
                    'Не удалось определить версию оформления.')
        return
    if msg['kind'] in MOVES:
        items=msg['targets']
        require(type(items) is list and 0<len(items)<=count,'Неверный список частей.')
        seen=set()
        for t in items:
            n=co.valid_int(t['n'],count-1)
            key(t['root'])
            key(t['head'])
            co.valid_int(t['epoch'],10**10)
            require(n not in seen and co.HEX.fullmatch(t['roster']),'Проверьте назначение.')
            if t['ticket'] is not None:
                key(t['ticket'])
            if 'resumeOf' in t:
                key(t['resumeOf'])
                require(msg['kind']=='claim' and len(items)==1,'Проверьте возврат версии.')
            seen.add(n)
        return
    require(msg['kind'] in NODE,'Неизвестная операция с версией.')
    co.valid_int(msg['n'],count-1)
    key(msg['root'])
    key(msg['ticket'])
    co.valid_int(msg['edition'],999999,1)
    co.valid_int(msg['stamp'],10**16)
    parents=msg['parents']
    require(type(parents) is list and (len(parents)==1 if msg['kind']=='cut' else len(parents)==2)
            and len({key(p) for p in parents})==len(parents) and msg['id'] not in parents,'Неверные родительские версии.')
    if msg['kind']=='pick':
        require(msg['chosen'] in parents,'Выбрана неизвестная ветка.')
    else:
        co.verify_media(msg['version'])
        require(type(msg.get('notes')) is list and len(msg['notes'])<=500,'Проверьте замечания к ветке.')


def describe(sync,remote,msg):
    import collaboration as co
    db=sync.db
    n=msg['n']
    references.send(db,remote,msg['notes'],sync)
    with db.tx() as c:
        v=db.version(c,n,node(c,msg['id'])['vid'])
    index=db.sequence().index(n)+int(db.BOARD.get('teamGeneric',True) if db.GENERIC else False)
    info={k:v[k] for k in ('label','first','frames','source','raw_start','raw_frames','stamp','summary')}
    info.update(v=msg['edition'],spans=json.loads(v['spans'] or '[]'),slides=msg['slides'])
    info['by']=co.author(msg['user'])
    for lane in ('film','raw'):
        if lane=='raw' and not v['raw_frames']:
            continue
        meta=co.local_file(db,v,index,v['label'],lane,sync.cache)
        info[lane]=meta
        if sync.sent.get(meta['name'])==meta['sha']:
            continue
        require(not sync.cfg['paused'],'Передача остановлена.')
        sync.upload_video(remote,n,v,lane,meta,Path(v['path' if lane=='film' else 'raw']))
    msg['version']=co.verify_media(info)


def progress(c):
    """Report a local session only. Receiving this can never cause a job."""
    device=actor(c)
    for s in select(c,'SELECT * FROM streams'):
        mine=ticket(s,device)
        if not mine:
            continue
        n=s['n']
        j=one(c,"""SELECT j.state,j.provider,g.stamp AS guide FROM jobs j
                  LEFT JOIN guide_runs g ON g.job=j.id WHERE j.n=? AND j.state IN ('queued','running')
                  AND j.kind IN ('edit','resolve') ORDER BY j.state DESC,j.id LIMIT 1""",(n,))
        stage,engine=(j['state'],j['provider']) if j else ('','')
        guide=j['guide'] if stage=='running' else None
        previous=one(c,"SELECT * FROM activity WHERE n=? AND device=?",(n,device))
        if not previous and not stage:
            continue
        if previous and (previous['ticket'],previous['stage'],previous['engine'],previous['guide'])==(mine,stage,engine,guide):
            continue
        row=operation(c,'activity',n=n,root=s['root'],ticket=mine,stage=stage,engine=engine)
        if guide:
            row['guide']=guide
        put(c,row)
        mark_activity(c,row)


def mark_activity(c,msg):
    c.execute("""INSERT INTO activity(n,device,ticket,stage,engine,clock,guide) VALUES(?,?,?,?,?,?,?)
                 ON CONFLICT(n,device) DO UPDATE SET ticket=excluded.ticket,
                 stage=excluded.stage,engine=excluded.engine,clock=excluded.clock,guide=excluded.guide
                 WHERE excluded.clock>activity.clock""",
              (msg['n'],msg['device'],msg['ticket'],msg['stage'],msg['engine'],msg['clock'],msg.get('guide')))


def read_journal(sync,remote,listing,cached):
    db=sync.db
    for name in sorted(listing):
        m=ENTRY.fullmatch(name)
        if not m:
            continue
        if m[1] in cached:
            if cached[m[1]] and cached[m[1]]!=m[2]:
                sync.issue='Одинаковые идентификаторы изменений. Сохранены предыдущие копии.'
            continue
        try:
            require(listing[name]<=io.LIMIT,'Сообщение превышает допустимый размер.')
            msg=remote.read('Сессии/'+name,m[2])
            require(msg['id']==m[1],'Несовпадение имени ветки.')
            check_op(msg,sync.cfg,len(db.sequence()))
            with db.tx(True) as c:
                if name.startswith(('parallel-','rework-')):
                    parallel.receive(sync,c,msg)
                put(c,msg,'seen',m[2])
                if msg['kind']=='activity':
                    mark_activity(c,msg)
            cached[m[1]]=m[2]
        except parallel.Busy:
            continue
        except io.TransferError:
            raise
        except (ValueError,TypeError,KeyError,IndexError,Conflict,db.Conflict):
            sync.issue='Пропущено повреждённое сообщение. Остальные части продолжают обновляться.'


def obsolete(db,c,msg):
    for t in msg['targets']:
        s=stream(c,t['n'])
        seat=one(c,'SELECT * FROM seats WHERE n=?',(t['n'],))
        if (not s or s['root']!=t['root'] or same_seats(members(s))!=t['roster']
                or seat['epoch']!=t['epoch'] or db.get(c,t['n'])['approved']):
            return True
        if msg['kind']=='takeover' and msg.get('continueEditing') is True:
            # Own edits may have finished offline. Only follow that direct
            # chain. Never take over an unseen cut or a different selection.
            at=s['current']
            while at!=t['head']:
                v=node(c,at)
                if not v or v['root']!=s['root'] or v['kind']!='cut' or v['device']!=msg['device']:
                    return True
                at=json.loads(v['parents'])[0]
            t['head']=s['current']
        if msg['kind']=='takeover' and (s['current']!=t['head'] or one(c,
                """SELECT 1 FROM journal j WHERE j.state='seen' AND j.kind IN ('cut','pick','merge')
                   AND json_extract(j.body,'$.root')=? AND NOT EXISTS (SELECT 1 FROM nodes v WHERE v.id=j.id)""",
                (s['root'],))):
            return True
    return False


def exchange(sync,remote,listing):
    """Files are content verified and replayable, even if a parent appears later."""
    db=sync.db
    with db.tx(True) as c:
        progress(c)
        cached={x[0]:x[1] for x in c.execute('SELECT id,checksum FROM journal')}
        pending=select(c,"SELECT * FROM journal WHERE state='out' ORDER BY CASE WHEN kind IN ('cut','merge','pick') THEN 1 ELSE 0 END,clock,id")
    read_journal(sync,remote,listing,cached)
    if pending:
        with db.tx(True) as c:
            apply_seats(db,c)
    dirty=False
    for row in pending:
        if sync.cfg['paused']:
            return
        msg=dict(json.loads(row['body']),format='branches/1',project=sync.cfg['id'])
        with db.tx() as c:
            compat=(any('base' in t for t in msg['targets']) if row['kind'] in MOVES else
                    parallel.active(one(c,'SELECT seed FROM editions WHERE root=?',(msg['root'],))))
            roots=([t['root'] for t in msg['targets']] if row['kind'] in MOVES else [msg['root']])
            reopened=any(one(c,"SELECT 1 FROM editions WHERE root=? AND json_extract(seed,'$.resumeOf') IS NOT NULL",
                             (root,)) for root in roots)
        prefix='rework-' if reopened else 'parallel-' if compat else 'branch-'
        joining=row['kind'] in ('claim','join') and msg.get('instant') is True
        if row['kind'] in MOVES and not joining and not any(name.startswith(prefix+row['id']+'-') for name in listing):
            with db.tx(True) as c:
                if obsolete(db,c,msg):
                    why=('Состав или версия изменились. Чужой монтаж сохранён.' if msg.get('continueEditing')
                         else 'Состав изменился. Откройте распределение заново.')
                    c.execute("UPDATE journal SET state='stale',reason=? WHERE id=?",(why,row['id']))
                    c.execute("UPDATE seats SET pending='',info=? WHERE pending=?",(why,row['id']))
                    for t in msg['targets']:
                        db.log(c,t['n'],'info',why)
                    continue
                if msg.get('continueEditing'):
                    # Preserve the exact head across retries after a lost
                    # upload response, even if an offline cut just completed.
                    c.execute("UPDATE journal SET body=? WHERE id=? AND state='out'",(enc(msg),row['id']))
        if row['kind'] in ('cut','merge'):
            describe(sync,remote,msg)
        check_op(msg,sync.cfg,len(db.sequence()))
        digest=io.digest(io.encode(msg))
        name=prefix+msg['id']+'-'+digest+'.json'
        sync.activity='Сохраняю версии' if msg['kind'] in NODE else 'Сверяю состав на Диске'
        remote.write('Сессии/'+name,msg)
        with db.tx(True) as c:
            c.execute("UPDATE journal SET state='seen',checksum=?,body=? WHERE id=?",(digest,enc(msg),msg['id']))
        cached[msg['id']]=digest
        dirty=True
    if dirty:
        listing=remote.listing('Сессии')
        read_journal(sync,remote,listing,cached)
    replay(sync,remote)
    return listing


def verify_cut(db,c,msg,parents):
    import collaboration as co
    import portable
    n=msg['n']
    v=co.verify_media(msg['version'])
    base=db.version(c,n,parents[0]['vid'])
    require(v['v']==msg['edition']==max(p['edition'] for p in parents)+1 and
            v['label']==f"v{v['v']:02}" and v['first']==0 and v['source']==base['source'] and
            v['raw_frames']==base['raw_frames'] and
            (not v['raw_frames'] or v['raw_start']==v['frames']),'Изменились границы исходного материала.')
    position=db.sequence().index(n)+int(db.BOARD.get('teamGeneric',True) if db.GENERIC else False)
    for lane in ('film','raw'):
        if lane=='raw' and not v['raw_frames']:
            continue
        meta=v[lane]
        require(meta['name']==co.media_name(db,n,position,v['label'],lane,meta['sha']),
                'Некорректное имя файла ветки.')
    if msg['kind']=='cut' and msg.get('plan') is not None:
        plan=portable.validate(msg['plan'],base)
        require(plan==msg['plan'] and sum(x['b']-x['a'] for x in plan['shots'])==v['frames'] and
                portable.remap(base,plan)==v['spans'],'Монтажный лист расходится с видео.')
    if msg['kind']=='merge':
        import reconcile
        reconcile.verify_merge(db,c,msg)
    require(v['film']['sha']!=base['sha'] or msg['kind']=='merge','Нет изменений в ветке.')
    return v


def stage(sync,remote,msg,v):
    """The publishing Mac must have verified bytes before an edition can be selected."""
    db=sync.db
    folder=db.DATA/'receipts'/'branches'/msg['id']
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    for lane in ('film','raw'):
        if lane=='raw' and not v['raw_frames']:
            continue
        meta=v[lane]
        path=folder/(lane+'.mp4')
        sync.activity='Получаю монтаж · '+db.title(msg['n'])
        if not path.is_file() or path.is_symlink() or db.sha(path)!=meta['sha']:
            remote.download('Видео/'+meta['name'],path,meta['sha'],meta['size'])
        frames=v['frames']+(v['raw_frames'] if lane=='raw' else 0)
        require(db.probe(path)==(frames,1920,1080),'Повреждено видео участника. Прежняя версия сохранена.')
        sync.sent[meta['name']]=meta['sha']
    db.poster(folder/'film.mp4',min(36,v['frames']-1),folder/'poster.jpg')
    return folder


def notes_in(db,c,msg,vid):
    import collaboration as co
    n=msg['n']
    for row in msg['notes']:
        v=one(c,'SELECT * FROM versions WHERE n=? AND sha=?',(n,row['sha']))
        if not v:
            continue
        lane,at,end,text,nonce=co.note_fields(row,v)
        old=one(c,'SELECT * FROM notes WHERE nonce=?',(nonce,))
        if old:
            if old['version']==v['id'] and old['author'] and old['text']==text and old['state'] in ('draft','received','delivered'):
                c.execute("UPDATE notes SET state='done',resolved=? WHERE id=?",(vid,old['id']))
            continue
        c.execute("""INSERT INTO notes(n,version,lane,at,until,src,text,stamp,nonce,author,state,resolved,whole)
                   VALUES(?,?,?,?,?,?,?,?,?,?,'done',?,?)""",
                  (n,v['id'],lane,at,end,db.source_for(v,lane,at,c),text,co.valid_int(row.get('stamp',0),10**16),nonce,co.author(row['author']),
                   vid,int(row.get('whole')==1)))
        references.import_fields(c,row,nonce,v['id'])


def store_video(db,c,n,v,folder,msg):
    import collaboration as co
    # Numbers on disk are local. Different edits can both be v02 on the wire.
    existing=one(c,'SELECT id FROM versions WHERE n=? AND sha=?',(n,v['film']['sha']))
    if existing:
        return existing['id']
    number=max(v['v'],1+c.execute('SELECT COALESCE(MAX(v),0) FROM versions WHERE n=?',(n,)).fetchone()[0])
    while (db.MEDIA/f'{n:02}'/f'v{number:03}').exists():
        number+=1
    if not folder:
        return co.mirror_version(db,c,dict(n=n,version=dict(v,v=number)))
    store=db.MEDIA/f'{n:02}'/f'v{number:03}'
    store.mkdir(mode=0o700,parents=True,exist_ok=True)
    db.clone(folder/'film.mp4',store/'film.mp4')
    db.clone(folder/'poster.jpg',store/'poster.jpg')
    if v['raw_frames']:
        db.clone(folder/'raw.mp4',store/'review.mp4')
    atomic_json(store/'portable.json',dict(plan=msg.get('plan'),parents=msg['parents'],source=v['source'],
                                           movie=v['film']['sha'],kind=msg['kind']))
    if v.get('slides') is True:
        atomic_json(store/'slide.json',dict(layout='slide02'))
    return c.execute("""INSERT INTO versions(n,v,label,path,first,frames,raw,raw_start,raw_frames,source,
                      spans,summary,sha,poster,stamp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (n,number,v['label'],str(store/'film.mp4'),0,v['frames'],
                   str(store/'review.mp4') if v['raw_frames'] else None,v['raw_start'],v['raw_frames'],
                   v['source'],enc(v['spans']),v['summary'][:800],v['film']['sha'],str(store/'poster.jpg'),v['stamp'])).lastrowid


def import_node(sync,remote,msg,*,bridge=False):
    db=sync.db
    n=msg['n']
    with db.tx() as c:
        s=stream(c,n)
        edition=one(c,'SELECT seed FROM editions WHERE n=? AND root=?',(n,msg['root']))
        if not s or not edition or json.loads(edition['seed'])['closed']:
            return False
        if not one(c,'SELECT 1 FROM grants WHERE root=? AND device=? AND ticket=?',
                   (msg['root'],msg['device'],msg['ticket'])):
            return False
        parents=[node(c,i) for i in msg['parents']]
        if not all(parents):
            return False
        require(all(p['root']==msg['root'] and p['n']==n for p in parents),'Ветки относятся к разным фрагментам.')
        pick=msg['kind']=='pick'
        if pick:
            chosen=node(c,msg['chosen'])
            require(msg['edition']==chosen['edition'],'Неверная версия для выбора.')
            vid=chosen['vid']
        else:
            v=verify_cut(db,c,msg,parents)
            if playing(c,n):
                return False
    folder=stage(sync,remote,msg,v) if not pick and not sync.peer else None
    with db.tx(True) as c:
        s=stream(c,n)
        if not s or playing(c,n):
            return False
        # A new Mac may first see these cuts after approval. Keep the whole
        # history, but never project a retired edit onto a newer edition.
        archived=s['root']!=msg['root'] or db.get(c,n)['approved']
        if not pick:
            vid=store_video(db,c,n,v,folder,msg)
            if not archived:
                notes_in(db,c,msg,vid)
        add_node(c,msg,vid)
        if bridge:
            put(c,msg)
            project(db,c,n)
        label=msg['user']+(' выбрал версию.' if pick else ' · '+v['label'])
        db.log(c,n,'info',('В истории · ' if archived else '')+label,vid)
    if folder:
        for f in ('film.mp4','raw.mp4','poster.jpg'):
            (folder/f).unlink(missing_ok=True)
        if v['raw_frames'] and not archived:
            import portable
            with db.tx() as c:
                out=db.version(c,n,vid)
                base=db.version(c,n,parents[0]['vid'])
                chosen=stream(c,n)['current'] in msg['parents'] and len(json.loads(s['heads']))==1
            if chosen:
                portable.save_desktop(db,n,base,Path(out['raw']),out['label'])
    return True


def legacy_cut(sync,remote,msg):
    """Bridge a 0.1.0 editor's last sent cut, even if a newer Mac took over."""
    import collaboration as co
    db=sync.db
    ref=msg['base']
    n=co.valid_int(ref['n'],len(db.sequence())-1)
    with db.tx() as c:
        s=stream(c,n)
        if not s:
            return False
        seed=json.loads(s['seed'])
        require(not seed['closed'],'Часть уже утверждена. Копия сохранена у монтажёра.')
        old=node(c,msg['id'])
        if old:
            require(old['device']==msg['device'] and old['root']==s['root'],'Несовпадение полученной версии.')
            return True
        require(seed['owner']==msg['device'] and seed['epoch']==ref['epoch'],
                'Для новой передачи откройте проект в Монтажной 0.1.1. Ваши материалы сохранены.')
        base=one(c,"""SELECT b.* FROM nodes b JOIN versions v ON b.vid=v.id
                    WHERE b.root=? AND b.edition=? AND v.sha=? AND b.kind IN ('base','cut')""",
                 (s['root'],ref['v'],ref['sha']))
        require(base,'Сначала синхронизируйте базовую версию.')
        v=co.verify_media(msg['version'])
        op=dict(id=msg['id'],clock=ranks(c),device=msg['device'],user=co.author(msg['user']),
                kind='cut',root=s['root'],ticket=s['root'],parents=[base['id']],edition=v['v'],n=n,
                stamp=v['stamp'],version=v,slides=v.get('slides') is True,notes=msg['notes'],
                plan=msg['plan'],format='branches/1',project=sync.cfg['id'])
    check_op(op,sync.cfg,len(db.sequence()))
    require(import_node(sync,remote,op,bridge=True),'Дождитесь окончания монтажа и синхронизируйте снова.')
    sync.wake.set()
    return True


def replay(sync,remote):
    db=sync.db
    with db.tx(True) as c:
        fences=apply_seats(db,c)
        pending={x['id']:json.loads(x['body']) for x in select(c,"""SELECT j.* FROM journal j
                 JOIN editions s ON json_extract(j.body,'$.root')=s.root
                 WHERE j.state='seen' AND j.kind IN ('cut','merge','pick')
                   AND NOT EXISTS (SELECT 1 FROM nodes v WHERE v.id=j.id) ORDER BY j.clock,j.id""")}
        known={x[0] for x in c.execute('SELECT id FROM nodes')}
    remaining={i:t for i,t in fences.items() if i not in known}
    # A peer can receive children, memberships and parent publications in any order.
    while remaining or pending:
        before=len(known)
        for idx,t in list(remaining.items()):
            if t[2] not in known:
                continue
            with db.tx(True) as c:
                if add_checkpoint(c,idx,t):
                    known.add(idx)
            del remaining[idx]
        for idx,op in list(pending.items()):
            if not set(op['parents'])<=known:
                continue
            try:
                if import_node(sync,remote,op):
                    known.add(idx)
                    del pending[idx]
            except io.TransferError:
                raise
            except (KeyError,ValueError,TypeError,IndexError,Conflict,db.Conflict):
                sync.issue='Одна из веток не прошла проверку. Предыдущий монтаж сохранён.'
                del pending[idx]
        if len(known)==before:
            break
    with db.tx(True) as c:
        for s in select(c,'SELECT * FROM streams'):
            n=s['n']
            project(db,c,n)
            p=db.get(c,n)
            waiting=any(m['root']==s['root'] for m in pending.values()) or any(t[1]==s['root'] for t in remaining.values())
            c.execute('UPDATE team_ui SET pending=? WHERE n=?',(int(waiting),n))
            if not outstanding(c,n):
                c.execute('UPDATE seats SET synced=(SELECT v FROM versions WHERE id=?) WHERE n=?',(p['latest'],n))
            if p['latest'] and not outstanding(c,n):
                sync.state.setdefault('readyParts',{})[str(n)]=db.version(c,n,p['latest'])['v']


def approval(c,n):
    s=stream(c,n)
    if not s:
        return
    require(len(json.loads(s['heads']))==1 and not one(c,'SELECT 1 FROM team_ui WHERE n=? AND pending=1',(n,)),
            'Сначала объедините параллельные версии и дождитесь передачи всех веток.')
    require(not outstanding(c,n),'Дождитесь передачи версии на Диск.')
    require(not any(a['device']!=actor(c) for a in members(s)),'Часть у соавтора. Освободите или перехватите её.')


def intro_maps(c):
    """Derive the frame correspondence for a legacy split-screen intro.

    Original intros have two equal-length views and no explicit source map.
    Their descendants keep the old on-disk/Drive format so that 0.1.1 peers
    can still verify the clips. Rebuild the map only for the player and notes.
    """
    import reconcile
    clips={x['id']:x for x in select(c,
        'SELECT id,frames,raw_frames,source,spans FROM versions WHERE n=0 AND raw_frames>0')}
    result={}
    for vid,v in clips.items():
        if v['frames']==v['raw_frames'] and not json.loads(v['spans'] or '[]'):
            lo=v['source'] or 0
            result[vid]=[[lo,lo+v['frames'],0,'cut']]
            v['spans']=enc(result[vid])
    if not result or not one(c,"SELECT 1 FROM sqlite_master WHERE type='table' AND name='nodes'"):
        return result
    nodes={x['id']:x for x in select(c,'SELECT id,vid,parents,kind,plan FROM nodes WHERE n=0')}
    todo={}
    for x in nodes.values():
        if x['kind'] not in ('cut','merge') or not x['plan'] or x['vid'] not in clips:
            continue
        parents=json.loads(x['parents'])
        base=common(nodes,parents) if x['kind']=='merge' else parents[0]
        ids={lane:nodes[key]['vid'] for lane,key in zip(('film','left','right'),[base,*parents])}
        if x['vid'] not in ids.values() and all(vid in clips for vid in ids.values()):
            todo[x['vid']]=(ids,json.loads(x['plan']))
    # A peer can receive approved descendants before their archived parents.
    while todo:
        ready=[vid for vid,(ids,_) in todo.items() if not todo.keys() & ids.values()]
        if not ready:
            break
        for vid in ready:
            ids,plan=todo.pop(vid)
            tracks={lane:clips[key] for lane,key in ids.items()}
            if not any(key in result for key in ids.values()):
                continue
            try:
                spans=reconcile.mapping(tracks,plan)
            except Conflict:
                continue
            result[vid]=spans
            clips[vid]['spans']=enc(spans)
    return result



def changes(item,nodes,versions):
    """Timecodes describe the parent. Playback jumps into the corresponding child."""
    parents=json.loads(item['parents'])
    if item['kind']!='cut' or not item['plan'] or len(parents)!=1:
        return {}
    plan=json.loads(item['plan'])
    limit=versions[nodes[parents[0]]['vid']]['frames']
    out=versions[item['vid']]['frames']
    cursor=0
    pos=0
    edits=[]
    def add(text,a,b,at):
        edits.append((max(0,min(at,out-1)),text+' '+tc(a)+'–'+tc(b)))
    for shot in plan['shots']:
        a,b=shot['a'],shot['b']
        if shot.get('lane')=='raw':
            add('Вставка из записи',a,b,pos)
        else:
            if a>cursor:
                add('Вырезано',cursor,a,pos)
            if a<cursor:
                add('Перестановка',a,b,pos)
            if 'db' in shot:
                add(f"Звук {shot['db']:+g} дБ",a,b,pos)
            if 'zoom' in shot:
                add('Крупнее',a,b,pos)
            cursor=max(cursor,b)
        pos+=b-a
    if cursor<limit:
        add('Вырезано',cursor,limit,pos)
    for cap in plan.get('captions',[]):
        edits.append((cap['a'],'Надпись «'+cap['text'][:50]+'» · '+tc(cap['a'])))
    if not edits:
        return {}
    edits.sort()
    suffix=' · ещё '+str(len(edits)-3) if len(edits)>3 else ''
    return dict(delta=' · '.join(v[1] for v in edits[:3])+suffix,point=max(0,edits[0][0]-30))


def describe_part(c,n,part,device):
    s=stream(c,n)
    if not s:
        part['owner']['legacy']=True
        return
    group=members(s)
    own=bool(ticket(s,device))
    transfer=own and taking(c,one(c,'SELECT pending FROM seats WHERE n=?',(n,))['pending'])
    part['owner'].update(taking=transfer,pending=part['owner']['pending'] and not transfer)
    part['owner'].update(mine=own,held=bool(group),name=', '.join(p['name'] for p in group),
                         legacy=parallel.active(s),
                         people=[x['name'] for x in group],roster=same_seats(group),root=s['root'],
                         head=s['current'],waiting=outstanding(c,n) or bool(one(c,
                            "SELECT 1 FROM requests WHERE kind='cut' AND state IN ('new','sent') "
                            "AND json_extract(body,'$.base.n')=?",(n,))),
                         loading=bool(one(c,'SELECT 1 FROM team_ui WHERE n=? AND pending=1',(n,))))
    live=[]
    for person in group:
        if person['device']==device:
            continue
        status=one(c,"SELECT * FROM activity WHERE n=? AND ticket=? AND device=? AND stage!=''",
                   (n,person['ticket'],person['device']))
        if status:
            live.append(dict(name=person['name'],stage=status['stage'],provider=status['engine'],guide=status['guide']))
    part['owner']['activity']=live
    if live and not own and not part['jobs']:
        stage='running' if any(r['stage']=='running' for r in live) else 'queued'
        part['jobs']=[dict(id=0,state=stage,kind='edit',provider=live[0]['provider'] or 'local',
                           detail='Монтаж · '+', '.join(a['name'] for a in live))]
        part['state']='working' if stage=='running' else 'queued'
    nodes=graph(c,s)
    versions={v['id']:v for v in part['versions']}
    if any(v['vid'] not in versions for v in nodes.values()):
        # A writer finished between the base snapshot and the team overlay.
        part['owner']['loading']=True
        return
    # Approval and reopening start new streams. Credits belong to the cuts in history.
    for row in select(c,"""SELECT vid,author,kind FROM nodes
                         WHERE n=? AND kind IN ('cut','merge') ORDER BY stamp,id""",(n,)):
        if row['vid'] in versions:
            versions[row['vid']].update(by=row['author'],merged=row['kind']=='merge')
    heads=json.loads(s['heads'])
    if len(heads)<2:
        return
    def brief(k):
        x=nodes[k]
        vid=x['vid']
        v=versions[vid]
        credit=(v.get('by') or 'Автор не указан') if x['kind']=='published' else (x['author'] or 'Общая версия')
        return dict(id=k,vid=vid,by=credit,label=v['label'],kind=x['kind'],
                    frames=v['frames'],summary=v['summary'][:440],stamp=x['stamp'],selected=k==s['current'],
                    **changes(x,nodes,versions))
    ordered=sorted(heads,key=lambda k:(k!=s['current'],k))
    base=common(nodes,ordered)
    heads_ui=[brief(k) for k in ordered]
    import reconcile
    for side in heads_ui[1:]:
        pair=[ordered[0],side['id']]
        shared=common(nodes,pair)
        links=dict(zip(('film','left','right'),[shared,*pair]))
        refs={l:nodes[k] for l,k in links.items()}
        tracks={l:versions[v['vid']] for l,v in refs.items()}
        try:
            reconcile.auto(tracks,refs)
            reason=''
        except Conflict as exc:
            reason=str(exc)
        side['pair']=dict(base=brief(shared),automatic=not reason,reason=reason)
    part['fork']=dict(heads=heads_ui,base=brief(base))


def check_before_publish(sync,n):
    """Do not close a part based on a stale poll when a collaborator has published."""
    db=sync.db
    with db.tx() as c:
        approval(c,n)
    require(not sync.cfg['paused'],'Возобновите синхронизацию, чтобы сверить варианты перед утверждением.')
    require(sync.cycle.acquire(timeout=3),'Уже идёт синхронизация. Утвердите после проверки Диска.')
    try:
        remote=sync.remote or io.storage(sync.cfg)
        listing=remote.listing('Сессии')
        with db.tx() as c:
            cache={v[0]:v[1] for v in c.execute('SELECT id,checksum FROM journal')}
        unseen=any(m and cache.get(m[1])!=m[2] for m in (ENTRY.fullmatch(name) for name in listing))
        if unseen:
            sync.wake.set()
            raise Conflict('На Диске появились изменения. Сверяю версии перед утверждением.')
    finally:
        sync.cycle.release()


def after_edit(c,j,vid):
    w=pinned(c,j['id'])
    if not w:
        return False
    c.execute('INSERT OR IGNORE INTO deferred VALUES(?,?,?)',(j['id'],vid,w['root']))
    return True


def close_requested(sync):
    """Honor explicit 'edit and approve' only once, after publishing and checking the branches."""
    if sync.peer:
        return
    db=sync.db
    ready=False
    with db.tx(True) as c:
        for req in select(c,"""SELECT d.*,j.n FROM deferred d JOIN jobs j ON j.id=d.job
                               WHERE j.approve=1 AND j.kind='edit' AND j.state='done'"""):
            n=req['n']
            if outstanding(c,n):
                continue
            c.execute('DELETE FROM deferred WHERE job=?',(req['job'],))
            if stream(c,n)['root']!=req['root'] or db.get(c,n)['latest']!=req['vid']:
                continue
            try:
                db.approve(c,n,req['vid'])
                ready=True
            except (Conflict,db.Conflict) as exc:
                db.log(c,n,'info','Версия ждёт проверки. '+str(exc),req['vid'])
    if ready and sync.ctx.jobs:
        sync.ctx.jobs.kick()
