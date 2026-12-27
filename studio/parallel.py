"""Direct collaboration on a project whose publisher still sends linear snapshots.

Opening a lane never requires an outbound request. Editors derive the same
base from existing, verified footage. Old snapshots continue along their own
line of descent. A parallel cut has its own parents and can never be silently
substituted for the version chosen by the publisher.
"""
import json

import branches
import driveio as io
from reviewdb import enc, one, select, require, now


class Busy(Exception):
    """Keep the incoming announcement on Drive for the next sync cycle."""


def active(s):
    return bool(s and json.loads(s['seed']).get('parallel'))


def identity(project,n,sha,edition):
    return io.digest(io.encode(['parallel/1',project,n,sha,edition]))[:32]


def origin(c,n):
    """The first shared version is stable across installs and offline edits."""
    return one(c,"""SELECT v.sha,v.v AS edition FROM versions v JOIN objects o ON o.vid=v.id
                    WHERE v.n=? ORDER BY v.v LIMIT 1""",(n,))


def start(db,c,cfg,n,base,*,published_seed=None):
    """Called for a local selection or a validated peer announcement, never a job."""
    import collaboration as co
    p=db.get(c,n)
    require(not p['approved'] and not p['busy'],'Часть утверждена или обновляется.')
    require(type(base) is dict and co.HEX.fullmatch(base['sha']),'Отсутствует общая версия.')
    number=co.valid_int(base['edition'],999999,1)
    first=one(c,'SELECT * FROM versions WHERE n=? AND sha=? AND v=?',(n,base['sha'],number))
    require(first,'Обновите историю фрагмента с Диска.')
    current=db.version(c,n,p['latest'])
    seat=one(c,'SELECT * FROM seats WHERE n=?',(n,))
    require(not seat['pending'] and not branches.playing(c,n),'Идёт передача фрагмента.')
    root=identity(cfg['id'],n,first['sha'],number)
    if published_seed is not None:
        require(published_seed['root']==root and published_seed['parallel'] is True,
                'Изменилась общая версия фрагмента.')
        seed=published_seed
    else:
        seed=dict(root=root,parallel=True,sha=first['sha'],edition=number,closed=False,
                  owner=seat['holder'],name=seat['who'],epoch=seat['epoch'])
    c.execute('UPDATE parts SET latest=? WHERE n=?',(first['id'],n))
    branches.reset(c,n,seed)
    # Replicas can be at different points in the old publisher's history.
    for version in select(c,"""SELECT * FROM versions WHERE n=? AND v>? AND v<=?
                        AND NOT EXISTS (SELECT 1 FROM nodes WHERE vid=versions.id AND kind IN ('cut','merge'))
                        ORDER BY v""",(n,number,current['v'])):
        append(c,n,root,version['id'],version['v'])
    c.execute('UPDATE parts SET latest=? WHERE n=?',(p['latest'],n))
    branches.project(db,c,n)
    return branches.stream(c,n)


def append(c,n,root,vid,edition):
    """Import an old publisher's cut as a sibling of concurrent editor cuts."""
    v=one(c,'SELECT sha,stamp,submitted_by FROM versions WHERE id=? AND n=?',(vid,n))
    idx=identity(root,n,v['sha'],edition)
    if branches.node(c,idx):
        return
    parent=one(c,"""SELECT * FROM nodes WHERE root=? AND kind IN ('base','published')
                    ORDER BY edition DESC LIMIT 1""",(root,))
    require(parent and edition>parent['edition'],'Версии автора с одним номером отличаются.')
    branches.add_node(c,dict(id=idx,root=root,n=n,parents=[parent['id']],
                             user=v['submitted_by'] or 'Автор не указан',device='',
                             kind='published',edition=edition,stamp=v['stamp']),vid)


def snapshot(db,c,pub,s):
    """Refresh only the publisher's side. Never replace a local version by number."""
    import collaboration as co
    n=pub['n']
    v=co.verify_media(pub['version'])
    seed=json.loads(s['seed'])
    lead=pub.get('owner',{})
    epoch=lead.get('epoch',0)
    owner=lead.get('device','')
    require(epoch>=seed['epoch'] and (epoch!=seed['epoch'] or owner==seed['owner']),
            'Устаревший состав участников.')
    if epoch!=seed['epoch']:
        seed.update(owner=owner,name=lead.get('name',''),epoch=epoch)
        for table in ('streams','editions'):
            c.execute(f'UPDATE {table} SET seed=? WHERE root=?',(enc(seed),s['root']))
        if owner:
            c.execute('INSERT OR IGNORE INTO grants VALUES(?,?,?)',(s['root'],owner,s['root']))
    known=one(c,"""SELECT b.vid,v.sha FROM nodes b JOIN versions v ON b.vid=v.id
                   WHERE b.root=? AND b.kind IN ('base','published') AND b.edition=?""",
              (s['root'],v['v']))
    if known:
        require(known['sha']==v['film']['sha'],'Версии автора с одним номером отличаются.')
        vid=known['vid']
    else:
        vid=branches.store_video(db,c,n,v,None,{})
        append(c,n,s['root'],vid,v['v'])
    if v.get('by'):
        c.execute('UPDATE versions SET submitted_by=COALESCE(submitted_by,?) WHERE id=?',(co.author(v['by']),vid))
    p=db.get(c,n)
    if pub['accepted'] is True:
        c.execute('UPDATE parts SET latest=?,approved=?,touched=? WHERE n=?',(vid,vid,now(),n))
        c.execute('UPDATE streams SET current=(SELECT id FROM nodes WHERE root=? AND vid=? LIMIT 1) WHERE n=?',
                  (s['root'],vid,n))
    elif p['approved']:
        c.execute('UPDATE parts SET approved=NULL WHERE n=?',(n,))
    branches.project(db,c,n)


def params(s):
    if not active(s):
        return {}
    seed=json.loads(s['seed'])
    return dict(base=dict(sha=seed['sha'],edition=seed['edition']))


def receive(sync,c,msg):
    """An announcement can only refer to media already in this project's library."""
    if msg['kind'] in branches.MOVES:
        targets=msg['targets']
    elif msg['kind']=='cut' and msg.get('base') and msg['ticket']==msg['root']:
        targets=[msg]
    else:
        return
    for target in targets:
        base=target.get('base')
        if not base:
            continue
        n=target['n']
        existing=branches.stream(c,n)
        if existing and existing['root']==target['root']:
            continue
        p=sync.db.get(c,n)
        if p['approved']:
            continue
        if existing:
            # Upgrade from a linear publisher with an unused auto-created seed.
            # A real stream with any editing history always wins.
            if sync.peer or active(existing) or one(c,
                    "SELECT 1 FROM nodes WHERE root=? AND kind!='base'",(existing['root'],)) or one(c,
                    "SELECT 1 FROM journal WHERE instr(body,?)>0",(existing['root'],)):
                continue
        require(target['root']==identity(sync.cfg['id'],n,base['sha'],base['edition']),
                'Проверьте базовую версию ветки.')
        if p['busy'] or branches.playing(c,n) or one(c,"SELECT 1 FROM seats WHERE n=? AND pending!=''",(n,)):
            # A pre-journal render has no pinned worktree. Let it register
            # against the original grant before replaying the new roster.
            raise Busy()
        start(sync.db,c,sync.cfg,n,base)
