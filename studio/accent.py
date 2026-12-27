"""Local T9 focus pass. Media and cue sheets are input data. No external executable in a project is trusted."""
from pathlib import Path
import os,json,subprocess
from reviewdb import require
import portable,styleguide,humor

def available(db):
    return not db.GENERIC and db.HAS_PITCH and db.ROOT.parent.parent==Path('/Volumes/T9') and (db.ROOT/'Акценты/Разметка').is_dir()

def path(db,n):
    require(available(db) and type(n) is int and 0<=n<=17,'Открой основной проект на T9.')
    p=db.ROOT/'Акценты/Разметка'/f'{n:02}'
    require(p.resolve()==p and p.is_dir(),'Проверь разметку фрагмента на T9.')
    return p

def read(db,n,src,tag=None):
    folder=path(db,n)
    f=folder/'manifest.json'
    require(f.is_file() and not f.is_symlink() and f.stat().st_size<64000,'Сначала подготовь разметку фрагмента.')
    h=db.sha(f)
    require(not tag or tag==h,'Разметка изменилась во время сборки.')
    data=db.load(f)
    require(data['n']==n and data['source']==src['sha'] and data['frames']==src['frames'],
            'Разметка относится к другой версии.')
    require(isinstance(data['cues'],list) and len(data['cues'])<=12 and type(data.get('summary')) is str and len(data['summary'])<750,'Проверь акценты.')
    prev=0
    for cue in data['cues']:
        a,b,x,y=[cue[k] for k in ('a','b','x','y')]
        require(all(type(i) is int for i in [a,b,x,y]) and prev<=a<b<=src['frames'] and b-a<=120
                and 0<=x<1920 and 0<=y<1080,'Проверь координаты акцента.')
        prev=b
    return h,data

def media(db,folder,filename,digest):
    p=folder/filename
    require(p.is_file() and not p.is_symlink() and db.sha(p)==digest,'Проверь файл '+filename+' на T9.')
    return p

def check_picture(p,frames):
    import av
    with av.open(str(p),options={'protocol_whitelist':'file'}) as f:
        s=f.streams.video[0]
        require(s.frames==frames and s.average_rate==30 and s.width==1920 and s.height==1080,
                'Видеоряд должен точно совпадать с монтажом.')

def render(db,worker,j,v,work,op):
    n=j['n'];spec=json.loads(op['spec'])
    folder=path(db,n)
    with db.tx() as c:
        src=db.version(c,n,spec['source'])
    tag,data=read(db,n,src,spec['digest'])
    styleguide.prepare(db,dict(j,kind='edit'),work)
    humor.for_job(db,j,work,worker.notice)
    worker.notice(j,'Проверяю оригинальный звук, плитки Zoom и подсказки в наушнике.')
    film=Path(src['path']);frames=src['frames']
    require(film.is_file() and db.sha(film)==src['sha'],'Файл на диске изменился.')
    plate=media(db,folder,'visual.mp4',data['plate'])
    check_picture(plate,frames)
    out=work/'film.mp4'
    args=[db.BIN/'ffmpeg','-nostdin','-v','error','-n','-threads','3','-protocol_whitelist','file','-i',plate,
          '-protocol_whitelist','file','-i',film]
    filters=[];label='0:v:0'
    for k,cue in enumerate(data['cues']):
        img=media(db,folder,f'{k:02}.png',cue['sha'])
        args+=['-protocol_whitelist','file','-i',img]
        x,y,a,b=[cue[t] for t in ('x','y','a','b')]
        next_label='cue'+str(k)
        filters.append(f"[{label}][{2+k}:v:0]overlay={x}:{y}:eof_action=repeat:enable='between(n,{a},{b-1})'[{next_label}]")
        label=next_label
    if filters:
        args+=['-filter_complex_threads','2','-filter_complex',';'.join(filters),'-map',f'[{label}]',
               '-c:v','libx264','-preset','veryfast','-crf','15','-threads','4','-g','60','-pix_fmt','yuv420p']
    else:
        args+=['-map','0:v:0','-c:v','copy']
    args+=['-map','1:a:0','-c:a','copy','-map_chapters','-1','-map_metadata','-1','-movflags','+faststart',out]
    worker.notice(j,'Собираю монтаж с точечными акцентами.' if filters else 'Собираю монтаж без речевых субтитров.')
    with (work/'render.log').open('wb') as log:
        proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT)
    require(proc.returncode==0 and db.probe(out)==(frames,1920,1080),'Не удалось проверить результат. Предыдущий монтаж сохранён.')
    pair=chapter=None
    if src['raw_frames']:
        worker.notice(j,'Сверяю длительность и добавляю полную запись второй главой.')
        pair=work/'joined.mp4'
        worker.combine_review(out,Path(src['raw']),pair,work,frames,src['raw_frames'],src['raw_start'] or 0)
        chapter=dict(a=frames,b=frames+src['raw_frames'],src=src['source'],spans=json.loads(src['spans'] or '[]'),
                     slides=(film.parent/'slide.json').is_file())
    with db.tx() as c:
        number=c.execute('SELECT MAX(v)+1 FROM versions WHERE n=?',(n,)).fetchone()[0]
    while worker.version_path(n,number,'film.mp4').parent.exists():number+=1
    db.atomic_json(work/'revision.json',dict(action='accentPass',settings=spec,source=src['sha'],recipe=data))
    plan=dict(shots=[dict(a=0,b=frames)],captions=[])
    summary=data['summary']+' · '+('Без сплошных субтитров' if not filters else 'Акценты '+', '.join(db.tc(q['a'])[:5] for q in data['cues']))
    require(db.sha(folder/'manifest.json')==tag,'Разметка изменилась. Проверь сборку перед повтором.')
    vid=db.register(n,number,f'v{number:02}',out,summary,pair,chapter,job=j['id'],portable_plan=plan,direct=True)
    with db.tx() as c:
        current=db.get(c,n)['latest']==vid
        label=db.version(c,n,vid)['label']
    if current and pair:portable.save_desktop(db,n,v,pair,label)
    return vid
