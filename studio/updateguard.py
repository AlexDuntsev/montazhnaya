"""Coordinate the native updater with all open libraries and their workers.

This module never downloads or executes anything. Sparkle runs in the native Mac
application. Its final restart may proceed only after an idle lease and a verified
SQLite backup. No user paths or command parameters are accepted from the UI.
"""
import contextlib
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import uuid
from reviewdb import Conflict, SUPPORT

_gate=threading.RLock()
_writers=0
_lease=None

@contextlib.contextmanager
def mutation():
    global _writers
    with _gate:
        if _lease:
            raise Conflict('Устанавливаю обновление. Открой проект после перезапуска.')
        _writers+=1
    try:
        yield
    finally:
        with _gate:_writers-=1

def contexts():
    import library
    with library.LOCK:return list(library.CASES.values())

def blocker(cases):
    for ctx in cases:
        if ctx.importing and not ctx.importing.done():
            return 'Дождись завершения импорта.'
        if ctx.jobs and ctx.jobs.running:
            return 'Дождись завершения монтажных сессий.'
        with ctx.db.tx() as c:
            if c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','running') LIMIT 1").fetchone():
                return 'Сначала закончу монтаж во всех открытых проектах.'
        if ctx.team and ctx.team.transfer and not ctx.team.issue and not ctx.team.cfg['paused']:
            return 'Дождись передачи видео на Диск.'
    return ''

def backup(cases):
    """SQLite's backup API includes commits in the WAL. Never touch live media."""
    if not cases:return
    directory=SUPPORT/'Резерв перед обновлением'
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    if directory.is_symlink():raise OSError()
    with tempfile.TemporaryDirectory(prefix='.prepare-',dir=directory) as tmp:
        stage=Path(tmp)/'copy'
        stage.mkdir(mode=0o700)
        for ctx in cases:
            dest=stage/((ctx.key or 'main')+'.sqlite3')
            with contextlib.closing(ctx.db.db()) as src,contextlib.closing(sqlite3.connect(dest)) as copy:
                src.backup(copy)
                if copy.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:raise IOError()
            dest.chmod(0o600)
        stamp=time.strftime('%Y-%m-%d_%H-%M-%S')
        stage.rename(directory/(stamp+'_'+uuid.uuid4().hex[:6]))

def release():
    global _lease
    with _gate:
        if not _lease:return
        for sync in _lease[1]:
            sync.updating=False
            sync.wake.set()
        _lease=None

def status():
    with _gate:
        if _lease:return {'ready':False,'reason':'Уже готовлю перезапуск.'}
        if _writers:return {'ready':False,'reason':'Сохраняю изменения.'}
    reason=blocker(contexts())
    return {'ready':not reason,'reason':reason}

def prepare():
    """Called after the user chose install and the signed update was verified."""
    global _lease
    with _gate:
        if _lease:return {'ready':True}
        if _writers:return {'ready':False,'reason':'Сохраняю правки.'}
        cases=contexts()
        reason=blocker(cases)
        if reason:return {'ready':False,'reason':reason}
        teams=[ctx.team for ctx in cases if ctx.team]
        with contextlib.ExitStack() as stack:
            for sync in teams:
                if not sync.cycle.acquire(blocking=False):
                    return {'ready':False,'reason':'Дожидаюсь окончания сверки с Диском.'}
                stack.callback(sync.cycle.release)
            reason=blocker(cases)
            if reason:return {'ready':False,'reason':reason}
            def expired():
                with _gate:
                    if _lease and _lease[0] is timer:release()
            timer=threading.Timer(120,expired)
            timer.daemon=True
            _lease=(timer,teams)
            for sync in teams:sync.updating=True
            try:
                backup(cases)
                timer.start()
            except Exception:
                release()
                return {'ready':False,'failed':True,'reason':'Не удалось проверить резервную копию. Проверь место на Mac.'}
    return {'ready':True}

def flush():
    """Best effort on normal Quit. An offline outbox survives the app closing."""
    import syncstate
    pending=[]
    for ctx in contexts():
        sync=ctx.team
        if not sync or sync.cfg['paused'] or sync.issue or sync.updating:continue
        if syncstate.pending(sync):
            pending.append(sync)
            sync.wake.set()
    deadline=time.monotonic()+4
    while pending and time.monotonic()<deadline:
        time.sleep(0.12)
        pending=[s for s in pending if not s.issue and syncstate.pending(s)]
    return {'saved':True}
