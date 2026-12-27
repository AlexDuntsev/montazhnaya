"""Build the native Mac application without reading a video project or user settings."""
from __future__ import annotations

import importlib.metadata
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import av
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / 'studio'
BUILD = Path(os.environ.get('MONTAGE_BUILD', ROOT/'build')).resolve()
DOWNLOAD = '--release' in sys.argv
TARGET = (BUILD / 'release' if DOWNLOAD else BUILD) / 'Монтажная.app'
PYLIB = f'python{sys.version_info.major}.{sys.version_info.minor}'
PYTHON = Path(sys.base_prefix)
BACKEND = (
    'server.py', 'library.py', 'reviewdb.py', 'slots.py', 'workers.py',
    'updateguard.py', 'syncstate.py', 'continuity.py', 'recheck.py', 'intent.py', 'local_speech.py', 'accent.py', 'humor.py',
    'styleguide.py', 'references.py', 'revisions.py',
    'project.py', 'assemble.py', 'providers.py', 'driveio.py', 'collaboration.py', 'batches.py', 'bootstrap.py', 'ownership.py', 'portable.py', 'branches.py', 'reconcile.py', 'parallel.py',
)
WEB = ('index.html', 'app.css', 'app.js', 'projects.js', 'team.js', 'team.css', 'references.js', 'references.css',
       'revisions.js', 'animations.html', 'animations.css', 'animations.js', 'icon.svg', 'font.ttf')


def run(*args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, **kwargs)


def runtime(dest: Path):
    bins = dest / 'bin'
    libs = dest / 'lib'
    bins.mkdir(parents=True)
    libs.mkdir()
    shutil.copy2(PYTHON / 'bin' / PYLIB, bins / 'python3')
    # The uv runtime has a standalone interpreter. Fail if a future version links to the build host.
    links = subprocess.check_output(['/usr/bin/otool', '-L', bins / 'python3'])
    if b'libpython' in links or str(PYTHON).encode() in links:
        raise RuntimeError('The selected Python interpreter is not standalone.')
    skip = shutil.ignore_patterns('site-packages', '__pycache__', '*.pyc', '*.a', 'test', 'tests', 'idlelib', 'tkinter', 'turtledemo')
    shutil.copytree(PYTHON / 'lib' / PYLIB, libs / PYLIB, ignore=skip)
    for conf in (libs / PYLIB).glob('_sysconfigdata_*.py'):
        text = conf.read_text().replace(str(PYTHON), '__EMBEDDED_PYTHON__')
        conf.write_text(text + '\nimport sys\nbuild_time_vars = {k: (v.replace("__EMBEDDED_PYTHON__", sys.base_prefix)'
                        ' if isinstance(v, str) else v) for k,v in build_time_vars.items()}\n')
    if DOWNLOAD:
        return
    packages = libs / PYLIB / 'site-packages'
    shutil.copytree(Path(av.__file__).parent, packages / 'av', ignore=skip)
    # Take the platform wheel's own binary, never a user's system override.
    ff = list(Path(imageio_ffmpeg.__file__).parent.glob('binaries/ffmpeg-macos-*'))
    if len(ff) != 1:
        raise RuntimeError('No unambiguous macOS FFmpeg binary in the imageio-ffmpeg wheel')
    shutil.copy2(ff[0], bins / 'ffmpeg')
    for lib in ('av', 'imageio-ffmpeg'):
        dist = importlib.metadata.distribution(lib)
        notices = dest.parent / 'Licenses' / lib
        notices.mkdir(exist_ok=True, parents=True)
        for f in dist.files or []:
            if '.dist-info/licenses/' in str(f) and Path(dist.locate_file(f)).is_file():
                shutil.copy2(dist.locate_file(f), notices / f.name)
    run(bins / 'ffmpeg', '-L', stdout=(dest.parent / 'Licenses' / 'FFmpeg.txt').open('wb'), stderr=subprocess.STDOUT)


SPARKLE = '2.11.1'
SPARKLE_SHA = 'd1ab0b72bb04127d1bc3c530a65521a69399149c772d18937e4b5a18a73ade98'


def sparkle(work: Path):
    # Both the archive and the license come from the same pinned upstream tag.
    cache = BUILD / ('sparkle-' + SPARKLE)
    cache.mkdir(exist_ok=True, parents=True)
    name = f'Sparkle-{SPARKLE}.tar.xz'
    archive = cache / name
    if not archive.exists():
        download = work / name
        run('/usr/bin/curl', '--fail', '--location', '--retry', '3', '--proto', '=https',
            '--proto-redir', '=https', '--output', download,
            f'https://github.com/sparkle-project/Sparkle/releases/download/{SPARKLE}/{name}')
        if hashlib.sha256(download.read_bytes()).hexdigest() != SPARKLE_SHA:
            raise RuntimeError('Unexpected Sparkle SDK digest')
        download.replace(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SPARKLE_SHA:
        raise RuntimeError('Unexpected Sparkle SDK digest')
    sdk = work / 'sdk'
    sdk.mkdir()
    run('/usr/bin/tar', '-xf', archive, '-C', sdk, 'Sparkle.framework', 'LICENSE')
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', sdk / 'Sparkle.framework')
    return sdk


def bundle(app: Path, work: Path):
    contents = app / 'Contents'
    resources = contents / 'Resources'
    engine = resources / 'studio'
    (engine / 'web').mkdir(parents=True)
    (contents / 'MacOS').mkdir()
    shutil.copy2(CODE / 'Info.plist', contents)
    shutil.copy2(CODE / 'web' / 'Onest-OFL.txt', resources)
    for name in BACKEND:
        shutil.copy2(CODE / name, engine)
    for name in WEB:
        shutil.copy2(CODE / 'web' / name, engine / 'web')
    shutil.copytree(CODE / 'web' / 'motion', engine / 'web' / 'motion', ignore=shutil.ignore_patterns('.*'))
    target = ['-swift-version', '5', '-target', 'arm64-apple-macosx14.0']
    sdk = sparkle(work)
    frameworks = contents / 'Frameworks'
    frameworks.mkdir()
    run('/usr/bin/ditto', sdk / 'Sparkle.framework', frameworks / 'Sparkle.framework')
    (resources/'Licenses').mkdir(exist_ok=True)
    shutil.copyfile(sdk/'LICENSE', resources/'Licenses'/'Sparkle.txt')
    shutil.copyfile(CODE/'Mac.swift', work/'main.swift')
    run('xcrun', 'swiftc', *target, '-O', work/'main.swift', CODE/'ReleaseController.swift',
        '-framework', 'Cocoa', '-framework', 'WebKit', '-F', sdk, '-framework', 'Sparkle',
        '-Xlinker', '-rpath', '-Xlinker', '@executable_path/../Frameworks',
        '-o', contents / 'MacOS' / 'Montage')
    iconset = work / 'Montage.iconset'
    iconset.mkdir()
    run('xcrun', 'swiftc', *target, CODE / 'icon.swift', '-framework', 'Cocoa', '-o', work / 'icon')
    run(work / 'icon', iconset)
    run('/usr/bin/iconutil', '-c', 'icns', iconset, '-o', resources / 'Montage.icns')
    runtime(resources / 'runtime')
    run('/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none', app)
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)


def test(app: Path, work: Path):
    resources = app / 'Contents' / 'Resources'
    rt = resources / 'runtime'
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PITCH_', 'PYTHON', 'VIRTUAL_ENV'))}
    env.update(PYTHONHOME=str(rt), PYTHONPATH=str(resources / 'studio'), PITCH_BIN=str(rt / 'bin'))
    if DOWNLOAD:
        base=work/'Clean Mac'
        run(rt/'bin/python3','-s','-B',resources/'studio/bootstrap.py',base,cwd=work,env=env)
        media=base/'av19.1.0-ff0.8.2'
        env.update(PYTHONPATH=env['PYTHONPATH']+os.pathsep+str(media/'modules'),PITCH_BIN=str(media/'bin'))
    # Copy just the tests so that all application imports come from the packaged code.
    shutil.copy2(CODE / 'test_studio.py', work)
    shutil.copy2(CODE / 'test_team.py', work)
    shutil.copy2(CODE / 'test_branches.py', work)
    shutil.copy2(CODE / 'test_syncstate.py', work)
    shutil.copy2(CODE / 'test_continuity.py', work)
    shutil.copy2(CODE / 'test_intent.py', work)
    run(rt / 'bin' / 'python3', '-B', '-s', work / 'test_studio.py', '--blank', cwd=work, env=env)
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64' or sys.version_info[:2] != (3, 12):
        raise SystemExit('Run scripts/build.sh on an Apple Silicon Mac with managed Python 3.12.')
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD, prefix='package-') as name:
        work = Path(name)
        app = work / TARGET.name
        bundle(app, work)
        test(app, work)
        private_prefix = os.fsencode(Path.home()) + b'/'
        for f in app.rglob('*'):
            if f.is_symlink():
                frame=app/'Contents/Frameworks/Sparkle.framework'
                if not f.is_relative_to(frame) or not f.resolve(strict=True).is_relative_to(frame):
                    raise RuntimeError('Unexpected link in bundle')
                continue
            if f.is_file() and private_prefix in f.read_bytes():
                raise RuntimeError('Unexpected machine-local resource: ' + str(f.relative_to(app)))
        if TARGET.exists():
            if TARGET.is_symlink() or not (TARGET / 'Contents' / 'MacOS' / 'Montage').is_file():
                raise RuntimeError('Unexpected file in build directory. Move it before building again.')
            TARGET.rename(work / 'previous.app')
        app.rename(TARGET)
    print(f'Готово  {TARGET}')


if __name__ == '__main__':
    main()
