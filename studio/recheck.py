"""Resume a failed local check with the same cut, review copy and sent notes."""
import json
import continuity as qa
import intent, ownership, branches
from reviewdb import Conflict, require, one, sha

def ordinary(root,path):
    require(path.is_file() and not path.is_symlink() and path.resolve()==root.resolve()/path.relative_to(root),
            'Копия проверки недоступна. Собери новую версию.')
    return path

def checked_json(root,path):
    ordinary(root,path)
    require(path.stat().st_size<=8*1024*1024,'Проверь файлы сессии.')
    return json.loads(path.read_bytes())

def selection(db,c,j,p):
    """Only original, unchanged local notes. Never sweep up new drafts."""
    require(j and j['attempt']>0 and j['state']=='failed' and j['kind']=='edit' and not j['output'] and
            j['provider']=='codex' and (p['provider'] or db.default_provider(c))=='codex' and
            j['version']==p['latest'] and j['n']==p['n'] and not p['approved'] and not p['busy'] and
            not one(c,'SELECT 1 FROM revision_jobs WHERE job=?',(j['id'],)) and
            not one(c,"SELECT 1 FROM jobs WHERE n=? AND (state IN ('running','queued') OR (id>? AND state!='cancelled'))",
                    (j['n'],j['id'])),'Проверь последнюю версию части и её статус.')
    ownership.guard(c,j['n'])
    require(intent.local(db),'Проверь настройки совместного разбора.')
    root=db.DATA/'jobs'/str(j['id'])
    receipt=checked_json(root,root/'continuity.json')
    require(receipt.get('state')=='checking','Сначала заверши монтаж.')
    brief=checked_json(root,root/'Правка'/'brief.json')
    require(brief['job']==j['id'] and brief['part']==p['n'] and brief['version']==p['latest'] and
            brief['film']==receipt['source']==db.version(c,p['n'],p['latest'])['sha'] and
            brief['id']==qa.digest({k:v for k,v in brief.items() if k!='id'}),
            'Сохранённый разбор относится к другой версии.')
    ids=[x['id']for x in brief['comments']]
    require(0<len(ids)<=500 and all(type(x)is int for x in ids) and len(ids)==len(set(ids)),
            'Не найден исходный список правок.')
    require(intent.paired(db,j,ids),'Проверь настройки совместного разбора.')
    rows=[]
    for i in ids:
        r=c.execute("""SELECT id,version,text,lane,at,until,src,whole,refs FROM notes WHERE n=? AND id=?
                       AND job IS NULL AND author IS NULL AND state='draft'""",(j['n'],i)).fetchone()
        require(r,'Список замечаний изменился. Отправь новые правки.')
        rows.append(list(r))
    require(qa.digest(rows)==brief['selection'],'Замечания изменились. Отправь обновлённый список.')
    ordinary(root,root/'film.mp4')
    ordinary(root,root/'result.txt')
    ordinary(root,root/'Правка'/'plan.json')
    if db.version(c,p['n'],p['latest']).get('raw_frames'):
        ordinary(root,root/'Правка'/'review.mp4')
    require(any(root.glob('Проверка логики/*/*/check.json')),'Нет сохранённого участка проверки.')
    return ids

def available(db,c,j,p):
    if not db.HAS_PITCH or db.GENERIC or not j or j['kind']!='edit':
        return 0
    try:
        return len(selection(db,c,j,p))
    except (Conflict,db.Conflict,OSError,ValueError,TypeError,AttributeError,KeyError):
        return 0

def queue(db,c,jid,p):
    j=one(c,'SELECT * FROM jobs WHERE id=?',(jid,))
    try:ids=selection(db,c,j,p)
    except (OSError,ValueError,TypeError,AttributeError,KeyError) as e:
        raise Conflict('Не нашёл сохранённую проверку. Отправь замечания заново.')from e
    require(not ownership.identity(c) or branches.may_start(c,j),'Права или сборка уже изменились.')
    c.execute("""UPDATE jobs SET state='queued',approve=0,ended=NULL,started=NULL,detail='Жду повторной проверки' WHERE id=?""",(jid,))
    for i in ids:c.execute("UPDATE notes SET job=?,state='sent' WHERE id=? AND n=?",(jid,i,p['n']))
    db.log(c,p['n'],'sent','Повторная проверка готового монтажа. Замечаний — '+str(len(ids))+'.',j['version'])
    return {'job':jid}

def candidate(db,j,v,notes,work):
    """Require the approval input from the original unsuccessful pass, including its hashes."""
    import portable
    brief=checked_json(work,work/'Правка'/'brief.json')
    prior=sorted(work.glob('Проверка логики/*/*/check.json'),key=lambda f:f.stat().st_mtime_ns)
    require(prior,'Не найден исходный отчёт проверки.')
    report=checked_json(work,prior[-1])
    require(report['id']==qa.digest({k:v for k,v in report.items()if k!='id'}) and
            report['requests']['id']==brief['id']==qa.digest({k:v for k,v in brief.items()if k!='id'}) and
            brief['job']==j['id'] and brief['version']==v['id']==j['version'] and brief['part']==j['n'] and
            brief['film']==v['sha'] and brief['notes']==qa.digest(notes)==qa.digest(report['notes']),
            'Изменились версия или комментарии. Отправь замечания заново.')
    with db.tx() as c:
        require(brief['selection']==qa.digest(intent.sent_notes(c,j)),'Проверь состав правок.')
    if v.get('raw_frames'):
        original=ordinary(work,work/'Правка'/'review.mp4')
        previous=report.get('source')
        actual=sha(original)
        require(not previous or (previous['sha256']==actual and previous['rawStart']==(v['raw_start'] or 0)
                and previous['rawFrames']==v['raw_frames']),'Поменялся исходник проверки.')
        require(actual==sha(v['raw']),'Поменялся исходник монтажа. Отправь замечания заново.')
    plan=portable.validate(checked_json(work,work/'Правка'/'plan.json'),v)
    require(qa.digest(plan)==report['plan'] and
            sha(ordinary(work,work/'film.mp4'))==report['film'] and
            (not (work/'Правка'/'result.mp4').exists() or
             sha(ordinary(work,work/'Правка'/'result.mp4'))==report['film']),
            'Проверяемый файл или монтажный лист изменился. Отправь замечания заново.')
    return brief,plan
