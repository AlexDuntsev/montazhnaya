"""Local-only helper for a machine with MLX Whisper installed. No network downloads."""
import json
from pathlib import Path
import subprocess
import sys

def main():
    import mlx_whisper
    import numpy as np
    ffmpeg,model=sys.argv[1:]
    tracks={}
    for path in sorted(Path.cwd().glob('[0-9][0-9][0-9]-*.mp4')):
        if path.is_symlink() or not path.is_file():raise ValueError()
        samples=subprocess.check_output([ffmpeg,'-nostdin','-v','error','-protocol_whitelist','file',
                  '-i',path,'-vn','-sn','-ac','1','-ar','16000','-f','f32le','-'])
        audio=np.frombuffer(samples,dtype='float32')
        if not audio.size or np.max(np.abs(audio))<.001:
            tracks[path.name]=[]
            continue
        result=mlx_whisper.transcribe(audio,path_or_hf_repo=model,language='ru',temperature=0,verbose=None,
                                      word_timestamps=True,condition_on_previous_text=False)
        tracks[path.name]=[[round(w['start']*30),round(w['end']*30),w['word'].strip()]
            for seg in result['segments'] for w in seg.get('words',[])
            if w.get('probability',1)>.25 and w.get('word','').strip()]
    Path('speech.json').write_text(json.dumps(tracks,ensure_ascii=False))

if __name__=='__main__':main()
