"""Install the two pinned media wheels from PyPI, only for the small macOS download."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

# Also referenced by Mac.swift. Install a new version alongside older releases.
VERSION = 'av19.1.0-ff0.8.2'
WHEELS = (
    ('https://files.pythonhosted.org/packages/2e/34/b13c48f65a1003dfd95d7578861bd32205775f8ef63a4f152d103bcccc73/av-19.1.0-cp312-abi3-macosx_14_0_arm64.whl',
     '13cc54108dbbc010a15d94692319dd4184ec21cba46616f0517bf589dbdf8143'),
    ('https://files.pythonhosted.org/packages/dc/4d/6dd3d55215c69761ffcdd5042ac761cc8b70f2777f363e0e7850336523d0/imageio_ffmpeg-0.8.2-py3-none-macosx_12_0_arm64.whl',
     '113f7c0b6ea4bbc67005ddb0d8b63ed27a35b01c13c79ea9c459442f627aa4f3'),
)


def fetch(record, temp):
    url, expected = record
    path = temp / url.split('/')[-1]
    subprocess.run(['/usr/bin/curl','-q','--fail','--silent','--show-error','--proto','=https',
                    '--max-time','240','--retry','2','--connect-timeout','20',
                    '--max-filesize','26000000','-o',path,url],check=True)
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=expected:
            raise ValueError('The media package did not match the pinned SHA-256.')
    return path


def verify(at):
    env = dict(os.environ,PYTHONPATH=str(at/'modules'))
    subprocess.run([sys.executable,'-s','-B','-c',
                    'import av, pathlib, sys; assert av.__version__=="19.1.0" and '
                    'pathlib.Path(av.__file__).is_relative_to(pathlib.Path(sys.argv[1]))',at/'modules'],
                   check=True,env=env,cwd=at,timeout=30)
    subprocess.run([at/'bin/ffmpeg','-version'],stdout=subprocess.DEVNULL,check=True,timeout=30)


def install(parent):
    parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    dest = parent/VERSION
    if dest.exists():
        verify(dest)
        return dest
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        temp = Path(tmp)
        stage = temp/'ready'
        (stage/'bin').mkdir(parents=True)
        (stage/'modules').mkdir()
        with ThreadPoolExecutor(max_workers=2) as pool:
            wheels = list(pool.map(lambda rec: fetch(rec,temp),WHEELS))
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as package:
                for name in package.namelist():
                    if name.startswith('av/') or '.dist-info/licenses/' in name:
                        package.extract(name,stage/'modules')
                    elif name=='imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v9.0':
                        ff=stage/'bin/ffmpeg'
                        with package.open(name) as src,ff.open('xb') as out:
                            shutil.copyfileobj(src,out)
                        ff.chmod(0o700)
        verify(stage)
        (stage/'ready').write_text(VERSION)
        stage.rename(dest)
    return dest


if __name__=='__main__':
    install(Path(sys.argv[1]).resolve())
