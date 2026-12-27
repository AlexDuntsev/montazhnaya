"""Locally sign the tested macOS build and its feed. Does not publish or export a key."""
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
import argparse
import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from package_macos import BUILD, SPARKLE, SPARKLE_SHA

NS = 'http://www.andymatuschak.org/xml-namespaces/sparkle'
ET.register_namespace('sparkle', NS)
REPO = 'https://github.com/AlexDuntsev/montazhnaya/releases'
ARCHIVE = 'Montazhnaya-macOS-arm64.zip'
FEED = 'appcast.xml'
ACCOUNT = 'studio.alex.montazhnaya.release'


def run(*args, capture=False, cwd=None):
    cmd = [str(x) for x in args]
    return subprocess.run(cmd, check=True, cwd=cwd, text=True, stdout=subprocess.PIPE if capture else None,
                          env={**os.environ, 'COPYFILE_DISABLE':'1'}).stdout


def sparkle(tag):
    return '{'+NS+'}'+tag


def checksum(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def feed(info, path, signature, notes):
    version = info['CFBundleShortVersionString']
    doc = ET.Element('rss', version='2.0')
    channel = ET.SubElement(doc, 'channel')
    ET.SubElement(channel, 'title').text = 'Монтажная'
    ET.SubElement(channel, sparkle('bundleIdentifier')).text = info['CFBundleIdentifier']
    ET.SubElement(channel, 'language').text = 'ru'
    item = ET.SubElement(channel, 'item')
    ET.SubElement(item, 'title').text = 'Монтажная '+version
    ET.SubElement(item, sparkle('version')).text = info['CFBundleVersion']
    ET.SubElement(item, sparkle('shortVersionString')).text = version
    ET.SubElement(item, sparkle('minimumSystemVersion')).text = info['LSMinimumSystemVersion']
    ET.SubElement(item, 'description', {sparkle('format'):'plain-text'}).text = notes
    ET.SubElement(item, 'pubDate').text = format_datetime(datetime.now(timezone.utc), usegmt=True)
    ET.SubElement(item, 'enclosure', {
        'url': f'{REPO}/download/v{version}/{path.name}',
        'type': 'application/octet-stream',
        'length': str(path.stat().st_size), sparkle('edSignature'):signature,
    })
    ET.indent(doc, space='  ')
    ET.ElementTree(doc).write(path.parent / FEED, encoding='utf-8', xml_declaration=True)


def sign(app, dest, notes, key=None):
    app=app.resolve(strict=True)
    info=plistlib.loads((app / 'Contents' / 'Info.plist').read_bytes())
    version=info['CFBundleShortVersionString']
    if (app.name!='Монтажная.app' or not re.fullmatch(r'\d+[.]\d+[.]\d+',version)
            or not info['CFBundleVersion'].isdecimal() or info['CFBundleIdentifier']!='studio.alex.montazhnaya'
            or info.get('SUFeedURL')!=f'{REPO}/latest/download/{FEED}'
            or not all(info.get(k) is True for k in ('SURequireSignedFeed','SUVerifyUpdateBeforeExtraction',
                                                       'SURequireFeedBundleIdentifier'))):
        raise SystemExit('Проверьте версию и данные обновлений в Info.plist.')
    if (app/'Contents/Resources/runtime/bin/ffmpeg').exists():
        raise SystemExit('Сначала соберите облегчённый вариант с флагом --release.')
    run('/usr/bin/codesign','--verify','--deep','--strict',app)
    archive=BUILD / ('sparkle-'+SPARKLE) / ('Sparkle-'+SPARKLE+'.tar.xz')
    if checksum(archive)!=SPARKLE_SHA:
        raise SystemExit('Проверьте установочный архив Sparkle.')
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest,prefix='.sign-') as name:
        work=Path(name)
        run('/usr/bin/tar','-xf',archive,'-C',work,'bin/sign_update','bin/generate_keys')
        tools = archive.parent/'bin'
        tools.mkdir(exist_ok=True)
        for file in ('generate_keys','sign_update'):
            pinned=work/'bin'/file
            installed=tools/file
            if not installed.exists():
                shutil.copy2(pinned,installed)
            if installed.is_symlink() or checksum(installed)!=checksum(pinned):
                raise SystemExit('Проверьте утилиты подписи Sparkle.')
        keys=tools/'generate_keys'
        signer=tools/'sign_update'
        if key is not None:
            if key.is_symlink() or not key.is_file() or key.stat().st_uid!=os.getuid() or key.stat().st_mode & 0o077:
                raise SystemExit('Подпись возможна только личным файлом с правами 0600.')
            key=key.resolve(strict=True)
            if key.is_relative_to(Path(__file__).resolve().parents[1]) or key.is_relative_to(dest.resolve()):
                raise SystemExit('Ключ нельзя хранить в проекте или в каталоге публикации.')
            identity=['--ed-key-file',key]
            public=key.with_suffix('.pub').read_text().strip()
        else:
            identity=['--account',ACCOUNT]
            public=run(keys,*identity,'-p',capture=True).strip()
        if public!=info['SUPublicEDKey']:
            raise SystemExit('У этой сборки другой ключ обновления.')
        out=work/ARCHIVE
        run('/usr/bin/ditto','-c','-k','--norsrc','--keepParent',app,out)
        run('/usr/bin/ditto','-x','-k',out,work/'unpack')
        run('/usr/bin/codesign','--verify','--deep','--strict',work/'unpack'/app.name)
        sig=run(signer,*identity,'-p',out,capture=True).strip()
        run(signer,*identity,'--verify',out,sig)
        feed(info,out,sig,notes)
        run(signer,*identity,work/FEED)
        run(signer,*identity,'--verify',work/FEED)
        ET.parse(work/FEED)
        (work/'SHA256SUMS.txt').write_text(''.join(f'{checksum(work/file)}  {file}\n' for file in (ARCHIVE,FEED)))
        for file in (ARCHIVE,FEED,'SHA256SUMS.txt'):
            (work/file).replace(dest/file)
    print(f'Проверена сборка v{version} ({info["CFBundleVersion"]}) · {dest}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--app',type=Path,default=BUILD/'release'/'Монтажная.app')
    parser.add_argument('--output',type=Path,default=BUILD/'publish')
    parser.add_argument('--notes',type=Path,required=True,help='Короткие примечания для окна обновления, обычный текст.')
    parser.add_argument('--ed-key-file',type=Path,help='Локальный ключ разработчика. Публичный ключ в соседнем .pub.')
    args=parser.parse_args()
    sign(args.app,args.output.resolve(),args.notes.read_text().strip(),args.ed_key_file)
