"""Build the native Mac application without reading a video project or user settings."""
from __future__ import annotations

import importlib.metadata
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
BUILD = ROOT / 'build'
TARGET = BUILD / 'Монтажная.app'
PYLIB = f'python{sys.version_info.major}.{sys.version_info.minor}'
PYTHON = Path(sys.base_prefix)
BACKEND = (
    'server.py', 'library.py', 'reviewdb.py', 'slots.py', 'workers.py',
    'project.py', 'assemble.py',
)
WEB = ('index.html', 'app.css', 'app.js', 'projects.js', 'icon.svg', 'font.ttf')


def run(*args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, **kwargs)


def runtime(dest: Path):
    bins = dest / 'bin'
    libs = dest / 'lib'
    bins.mkdir(parents=True)
    libs.mkdir()
    shutil.copy2(PYTHON / 'bin' / PYLIB, bins / 'python3')
    shutil.copy2(PYTHON / 'lib' / f'lib{PYLIB}.dylib', libs)
    skip = shutil.ignore_patterns('site-packages', '__pycache__', '*.pyc', '*.a', 'test', 'tests', 'idlelib', 'tkinter', 'turtledemo')
    shutil.copytree(PYTHON / 'lib' / PYLIB, libs / PYLIB, ignore=skip)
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
    target = ['-swift-version', '5', '-target', 'arm64-apple-macosx13.0']
    run('xcrun', 'swiftc', *target, '-O', CODE / 'Mac.swift', '-framework', 'Cocoa',
        '-framework', 'WebKit', '-o', contents / 'MacOS' / 'Montage')
    iconset = work / 'Montage.iconset'
    iconset.mkdir()
    run('xcrun', 'swiftc', *target, CODE / 'icon.swift', '-framework', 'Cocoa', '-o', work / 'icon')
    run(work / 'icon', iconset)
    run('/usr/bin/iconutil', '-c', 'icns', iconset, '-o', resources / 'Montage.icns')
    runtime(resources / 'runtime')
    run('/usr/bin/codesign', '--force', '--deep', '--sign', '-', app)
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)


def test(app: Path, work: Path):
    resources = app / 'Contents' / 'Resources'
    rt = resources / 'runtime'
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PITCH_', 'PYTHON', 'VIRTUAL_ENV'))}
    env.update(PYTHONHOME=str(rt), PYTHONPATH=str(resources / 'studio'), PITCH_BIN=str(rt / 'bin'))
    # Copy just the tests so that all application imports come from the packaged code.
    shutil.copy2(CODE / 'test_studio.py', work)
    run(rt / 'bin' / 'python3', '-B', '-s', work / 'test_studio.py', '--blank', cwd=work, env=env)
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64' or sys.version_info[:2] != (3, 12):
        raise SystemExit('Run scripts/build.sh on an Apple Silicon Mac with managed Python 3.12.')
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD, prefix='package-') as name:
        work = Path(name)
        app = work / TARGET.name
        bundle(app, work)
        test(app, work)
        if TARGET.exists():
            if TARGET.is_symlink() or not (TARGET / 'Contents' / 'MacOS' / 'Montage').is_file():
                raise RuntimeError('Unexpected file in build directory. Move it before building again.')
            TARGET.rename(work / 'previous.app')
        app.rename(TARGET)
    print(f'Готово  {TARGET}')


if __name__ == '__main__':
    main()
