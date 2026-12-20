"""Join exactly the approved clean editions. Review chapters are never inputs."""
if __package__:
 from .reviewdb import *
 from .workers import notice
else:
 from reviewdb import *
 from workers import notice
import av,xml.etree.ElementTree as ET,math

def chosen(c,j):
 order=sequence()
 job=one(c,"SELECT * FROM jobs WHERE id=? AND kind='merge' AND state='running'",(j['id'],))
 require(job and job['n']==j['n'] and job['version']==j['version'],'Сборка остановлена.')
 require(not one(c,"SELECT id FROM jobs WHERE id!=? AND kind IN ('edit','release','merge') AND state IN ('queued','running')",(j['id'],)),'Ещё идут правки.')
 require(not one(c,"SELECT id FROM notes WHERE state IN ('draft','sent')"),'Остались открытые замечания.')
 require(len(select(c,'SELECT n FROM parts'))==len(order),'Состав фрагментов изменился.')
 out=[]
 for n in order:
  p=get(c,n)
  require(not p['busy'] and p['latest'] and p['latest']==p['approved'],'Не все части утверждены.')
  v=version(c,n,p['approved'])
  require(v['v']>0 and v['sha'] and not v['first'] and v['frames']>0,'Нужна утверждённая монтажная версия.')
  require(v['path']!=v['raw'] and (v['raw_start']==v['frames'] or GENERIC or n==0 or not v['raw']),'Главы ролика не совпали с монтажным листом.')
  out.append(dict(id=v['id'],n=n,v=v['v'],label=v['label'],title=p['title'],frames=v['frames'],sha=v['sha'],path=v['path'],
                  portable=(MEDIA/f'{n:02}'/f"v{v['v']:03}"/'portable.json').is_file()))
 require(out and any(r['id']==job['version'] and r['n']==job['n'] for r in out),'Согласование изменилось.')
 return out

def verify(src,nframes):
 total,w,h=probe(src)
 require((total,w,h)==(nframes,1920,1080),'Длительность или разрешение монтажа изменились.')
 with av.open(str(src))as c:
  require(len(c.streams.video)==1 and len(c.streams.audio)==1,'В чистовике должна быть одна видеодорожка и один сведённый звук.')
  v=c.streams.video[0];a=c.streams.audio[0]
  require(a.cctx.sample_rate==48000 and a.cctx.channels==2,'Нужна стереодорожка 48 кГц.')
  return (v.name,v.cctx.pix_fmt,bytes(v.cctx.extradata or b''),v.time_base,v.start_time)

def run(args,work,output=None):
 with (work/'ffmpeg.log').open('ab') as log:
  rc=subprocess.run([str(BIN/'ffmpeg'),'-nostdin','-v','error','-xerror','-y',*map(str,args)],cwd=work,stdout=output or subprocess.DEVNULL,stderr=log)
 require(rc.returncode==0,'Не удалось объединить клипы. Утверждённые версии сохранены.')

def fcpxml(rows,dst,media):
 sec=lambda fr:f'{fr}/30s'if fr else'0s'
 def node(p,t,**props):return ET.SubElement(p,t,{k:str(v)for k,v in props.items()})
 doc=ET.Element('fcpxml',version='1.10')
 res=node(doc,'resources')
 node(res,'format',id='r1',name='FFVideoFormat1080p30',frameDuration='1/30s',width=1920,height=1080,colorSpace='1-1-1 (Rec. 709)')
 lib=node(doc,'library');ev=node(lib,'event',name=PROJECT);proj=node(ev,'project',name=PROJECT)
 seq=node(proj,'sequence',format='r1',duration=sec(sum(r['frames']for r in rows)),tcStart='0s',tcFormat='NDF',audioLayout='stereo',audioRate='48k')
 spine=node(seq,'spine');off=0
 for i,(r,path) in enumerate(zip(rows,media),2):
  dur=sec(r['frames']);ref='r'+str(i)
  a=node(res,'asset',id=ref,name=r['title'],start='0s',duration=dur,hasVideo=1,hasAudio=1,format='r1',audioSources=1,audioChannels=2,audioRate=48000)
  node(a,'media-rep',kind='original-media',src=Path(path).as_uri())
  shot=node(spine,'asset-clip',name=r['title'],ref=ref,start='0s',offset=sec(off),duration=dur,format='r1')
  node(shot,'marker',start='0s',duration='1/30s',value=r['title']+' · '+r['label'])
  off+=r['frames']
 ET.indent(doc)
 dst.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'+ET.tostring(doc,encoding='utf-8'))
 require(len(ET.parse(dst).findall('.//asset-clip'))==len(rows),'Не удалось проверить монтажный проект.')

def archive_prior(last,folder):
 if not last:return
 path=Path(last['path'])
 if path.parent!=folder or not path.is_file():return
 require(not path.is_symlink() and sha(path)==last['sha256'],'Ранее собранный выпуск изменён вручную. Он оставлен на месте.')
 archive=DESK/'Архив сборок'/str(last['checked'])
 clone(path,archive/path.name)
 if last.get('project') and Path(last['project']).is_file():clone(Path(last['project']),archive/Path(last['project']).name)

def assemble(j):
 with tx()as c:rows=chosen(c,j)
 folder=DESK/'Выпуск';folder.mkdir(parents=True,exist_ok=True)
 versions=[r['id'] for r in rows];order=[r['n']for r in rows]
 total=sum(r['frames']for r in rows)
 head=re.sub(r'[\x00-\x1f/:]',' ',PROJECT).strip()[:76]or'Выпуск'
 dst=folder/(head+' — final.mp4')
 state=DATA/'assembled.json'
 last=load(state)if state.is_file()else None
 if dst.exists():
  require(last and str(dst)==last.get('path') and dst.is_file() and not dst.is_symlink() and sha(dst)==last['sha256'],'Файл на рабочем столе был изменён. Сохраните его под другим именем перед повтором.')
  if last.get('versions')==versions and last.get('sequence')==order and Path(last.get('project','')).is_file():
   verify(dst,total);return last
 receipt={'versions':versions,'sequence':order,'path':str(dst),'frames':total,'checked':now(),'clips':rows}
 jobdir=DATA/'jobs'/str(j['id']);jobdir.mkdir(exist_ok=True,parents=True)
 notice(j,'Проверяю утверждённые файлы и порядок фрагментов.')
 signatures=[]
 for r in rows:
  p=Path(r['path']);final=DESK/'Финалы'/(short(r['n'])+' — final.mp4')
  require(p.is_file() and not p.is_symlink()and sha(p)==r['sha'] and final.is_file() and sha(final)==r['sha'],'Не удалось проверить чистовую копию «'+r['title']+'».')
  proof=DATA/'receipts'/f"{r['n']:02}.json"
  if proof.is_file():require(load(proof).get('vid')==r['id']and load(proof).get('sha256')==r['sha'],'Сохранение чистового файла ещё не завершено.')
  else:raise Conflict('Чистовой файл ещё не сохранён.')
  signatures.append(verify(p,r['frames']))
 estimate=sum(Path(r['path']).stat().st_size for r in rows)+total*6400+30_000_000
 require(shutil.disk_usage(folder).free>estimate*1.35,'Не хватает места на диске для выпуска и звука.')
 with tempfile.TemporaryDirectory(dir=folder,prefix='.assembly-')as tmp:
  work=Path(tmp);samples=work/'mix.pcm';movie=work/'episode.mp4'
  try:
   overlays={};media=[]
   if not GENERIC:
    notice(j,'Сверяю номера презентаций и свожу звук. В полученных частях сохраняю утверждённую дорожку.')
    # The episode renderer uses the project's own scientific Python; the generic app is self-contained.
    plan=work/'order.json';atomic_json(plan,receipt)
    script=ROOT/'tools/episode/parts_join_score.py';python=ROOT/'.work/env/bin/python'
    require(script.is_file()and python.is_file(),'Для этой сборки нужна локальная папка выпуска.')
    env={k:v for k,v in os.environ.items()if k not in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV')}
    env.update(PYTHONPATH=str(script.parent),PATH=str(BIN)+':'+env.get('PATH','/usr/bin:/bin'))
    with (jobdir/'music.log').open('wb')as musiclog:
     rc=subprocess.run([str(python),str(script),str(plan)],env=env,cwd=ROOT,stdout=musiclog,stderr=subprocess.STDOUT)
    require(not rc.returncode,'Не удалось сверить дорожки с утверждёнными монтажными листами.')
    overlays=load(work/'corrections.json')
   # Demux each track separately to drop encoder delay and movie-level chapter metadata.
   entries=['ffconcat version 1.0'];pos=0;marks=[';FFMETADATA1']
   for i,r in enumerate(rows):
    path=Path(r['path']);n=r['frames'];media.append(path)
    name=f'piece{i:04}.mp4'
    run(['-i',path,'-map','0:v:0','-an','-sn','-dn','-map_metadata','-1','-map_chapters','-1','-c:v','copy','-video_track_timescale','30000',name],work)
    entries.extend(['file '+name,f'duration {n/30:.9f}'])
    title=re.sub(r'[\r\n;#=\\]',' ',r['title'])
    marks.extend(['[CHAPTER]','TIMEBASE=1/30','START='+str(pos),'END='+str(pos+n),'title='+title])
    pos+=n
    if GENERIC:
     with samples.open('ab')as out:
      run(['-threads','2','-i',path,'-map','0:a:0','-vn','-sn','-af',f'aresample=48000,apad,atrim=end_sample={n*1600}','-ar','48000','-ac','2','-f','s16le','-'],work,out)
   require(samples.stat().st_size==total*1600*4,'Длина звука не совпадает с кадрами.')
   (work/'list.txt').write_text('\n'.join(entries)+'\n')
   (work/'chapters.txt').write_text('\n'.join(marks)+'\n')
   notice(j,'Собираю один MP4 с главами. В исходниках остаются все версии.')
   args=['-threads','3','-f','concat','-safe','1','-i','list.txt','-f','s16le','-ar','48000','-ac','2','-i','mix.pcm','-i','chapters.txt']
   reuse=len(set(signatures))==1 and signatures[0][0]=='h264'and not overlays
   if overlays:
    filters=['[0:v]settb=1/30,setpts=N[plain]'];prior='plain'
    for k,item in enumerate(overlays):
     args+=['-i',item['path']]
     filters.append(f"[{k+3}:v]format=rgba,settb=1/30,setpts=N[o{k}]")
     filters.append(f"[{prior}][o{k}]overlay=0:0:eof_action=repeat:repeatlast=1:enable='between(n,{item['a']},{item['b']-1})'[q{k}]")
     prior=f'q{k}'
    args+=['-filter_complex_threads','3','-filter_complex',';'.join(filters),'-map',f'[{prior}]']
   else:
    args+=['-map','0:v:0']
    if not reuse:args+=['-vf','settb=1/30,setpts=N']
   args+=['-map','1:a:0','-map_metadata','-1','-map_chapters','2','-metadata','title='+PROJECT,'-c:a','aac','-b:a','256k']
   if reuse:args+=['-c:v','copy']
   else:args+=['-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-threads','5','-r','30','-g','60']
   args+=['-movflags','+faststart',movie]
   run(args,work)
   notice(j,'Проверяю звук, все кадры и точки перехода между главами.')
   verify(movie,total)
   run(['-threads','4','-i',movie,'-map','0:v:0','-map','0:a:0','-f','null','-'],work)
   receipt['sha256']=sha(movie)
   project=DESK/'Проект'/(head+' — '+str(receipt['checked'])+'.fcpxml')
   project.parent.mkdir(parents=True,exist_ok=True)
   fcpxml(rows,work/'project.fcpxml',media)
   receipt['project']=str(project)
   archive_prior(last,folder)
   with tx(True)as c:
    require(chosen(c,j)==rows,'Согласование изменилось. Соберу заново после утверждения частей.')
    require(not dst.exists() or last and str(dst)==last.get('path')and dst.is_file()and not dst.is_symlink()and sha(dst)==last['sha256'],'Файл на рабочем столе изменился.')
    (work/'project.fcpxml').replace(project)
    movie.replace(dst);atomic_json(state,receipt)
    log(c,j['n'],'approved','Выпуск готов на Mac. '+tc(total),j['version'])
  finally:
   if (work/'ffmpeg.log').is_file():shutil.copy2(work/'ffmpeg.log',jobdir/'ffmpeg.log')
 return receipt
