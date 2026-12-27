"""Fault-injection tests. All clients and files live in disposable test libraries."""
from pathlib import Path
from unittest.mock import patch
import json
import shutil
import collaboration as team
import driveio as io
import syncstate
import library
from test_team import guest, note, addr, blocked

def test_receipts(host,folder):
    folder.mkdir()
    conn=dict(mirror=str(folder))
    pub=team.Sync(host,team.configure(host.db,conn,'Автор'))
    pub.sync()
    assert pub.status()['verified'] and not pub.status()['queued']
    peer=guest(host,conn)
    peer.team.sync()
    assert peer.team.status()['verified'] and len(peer.team.status()['matched'])==3
    assert peer.team.status()['target']=='folder'
    assert peer.team.status()['head']==pub.status()['head']
    visible=lambda:sorted((folder/'Сессии').glob('state-*.json'))
    private='Do-not-upload-personal-comment'
    note(host,1,private,at=7)
    assert not pub.status()['queued']
    pub.sync()
    assert not visible()
    note(host,2,'Первая общая правка')
    host.act(dict(action='suggest',**addr(host,2)))
    assert pub.status()['queued'] and not pub.status()['verified']
    old_stamp=pub.status()['last']
    class Interrupted(io.Mirror):
        def write(self,name,data):
            super().write(name,data)
            if name.startswith('Сессии/state-'):
                raise io.TransferError('Обрыв перед подтверждением')
    pub.remote=Interrupted(folder)
    blocked(pub.sync)
    assert not pub.status()['verified'] and pub.status()['last']==old_stamp and pub.status()['error']
    assert len(visible())==1
    # Crash / relaunch, with a stale JSON cache, after writing to Drive.
    pub.path.write_text('{')
    pub=team.Sync(host,pub.cfg)
    assert pub.status()['queued'] and not pub.status()['verified']
    pub.sync()
    assert pub.status()['verified'] and len(visible())==1
    first=visible()[0]
    assert first.name.endswith(pub.state['head']+'.json')
    note(host,2,'Ещё одна правка')
    host.act(dict(action='suggest',**addr(host,2)))
    # Wall clock moved back. Publication is still monotone.
    with patch.object(syncstate,'now',return_value=3):
        pub.sync()
    assert int(visible()[-1].name.split('-')[1])==int(first.name.split('-')[1])+1
    assert all(private not in f.read_text() for f in visible())
    # Deliver the second entry first. Client cannot silently cross a gap.
    hidden=first.with_suffix('.partial')
    first.rename(hidden)
    blocked(peer.team.sync)
    assert peer.team.status()['cursor']==0 and not peer.team.status()['verified']
    hidden.rename(first)
    peer.team.sync()
    assert peer.team.status()['head']==pub.status()['head']
    assert len(peer.snapshot()['parts'][2]['notes'])==2
    # Crash between committing incoming notes and writing local JSON.
    note(host,2,'Последнее замечание')
    host.act(dict(action='suggest',**addr(host,2)))
    pub.sync()
    old=peer.team.state['counter']
    real=team.atomic_json
    def fail_cache(p,doc):
        if Path(p).name=='peer-state.json':raise OSError('crash')
        real(p,doc)
    with patch.object(team,'atomic_json',side_effect=fail_cache):
        try:peer.team.sync()
        except OSError:pass
        else:raise AssertionError('Failed cache write was ignored')
    assert peer.team.persisted_cursor()>old
    peer.team=team.Sync(peer,peer.team.cfg)
    peer.team.sync()
    assert len(peer.snapshot()['parts'][2]['notes'])==3
    assert peer.team.status()['head']==pub.status()['head']
    # Two distinct hashes for one cursor are a fork, never a choice by sort order.
    current=visible()[-1]
    other=current.parent/(current.name[:23]+'a'*64+'.json')
    other.write_text('{}')
    blocked(peer.team.sync)
    blocked(pub.sync)
    assert not peer.team.status()['verified'] and not pub.status()['verified']
    other.unlink()
    pub.sync()
    peer.team.sync()
    # Content already in the sent cache can disappear remotely. Detect and heal it.
    info=json.loads(current.read_bytes())['parts'][0]['version']['film']
    video=folder/'Видео'/info['name']
    video.unlink()
    peer.team.audit=True
    blocked(peer.team.sync)
    pub.audit=True
    pub.sync()
    assert video.is_file() and io.sha(video)==info['sha']
    peer.team.sync()
    assert peer.team.status()['verified']
    # One change can land while another is being sent.
    class Race(io.Mirror):
        def write(self,name,data):
            super().write(name,data)
            if name.startswith('Сессии/state-'):
                note(host,0,'Позднее дополнение')
                host.act(dict(action='suggest',**addr(host,0)))
    note(host,0,'Рабочее замечание')
    host.act(dict(action='suggest',**addr(host,0)))
    pub.remote=Race(folder)
    pub.sync()
    assert pub.status()['queued'] and not pub.status()['verified'] and pub.wake.is_set()
    pub.remote=io.Mirror(folder)
    pub.sync()
    peer.team.sync()
    assert len(peer.snapshot()['parts'][0]['notes'])==2 and pub.status()['verified']
    assert all(private not in f.read_text() for f in visible())
    # A recoverable per-item warning must not advance the global confirmation time.
    stamp=pub.status()['last']
    with patch.object(pub,'suggestions',side_effect=lambda *a:setattr(pub,'issue','Ошибка одной записи')):
        pub.sync()
    assert not pub.status()['verified'] and pub.status()['last']==stamp
    pub.sync()
    assert pub.status()['verified']
    # A Finder folder is never described as confirmed by Google's API.
    assert pub.status()['target']=='folder'
    pub.adjust(dict(pause=True))
    assert not pub.status()['verified']
    pub.adjust(dict(pause=False))
    pub.sync()
    assert pub.status()['verified']
    print('OK — acknowledgements survive crashes, missing media, out-of-order snapshots, divergent heads, clock skew and concurrent edits',flush=True)
