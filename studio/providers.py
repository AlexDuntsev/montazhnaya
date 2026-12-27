"""Local CLI adapters. Only typed requests and final model text leave these parsers."""
from pathlib import Path
import concurrent.futures
import json
import os
import subprocess
import uuid

NAMES = {'codex': 'Codex', 'claude': 'Claude Code', 'antigravity': 'Antigravity'}
BINARIES = {'codex': 'codex', 'claude': 'claude', 'antigravity': 'agy'}
AUTH = {'codex': ['login', 'status'], 'claude': ['auth', 'status'], 'antigravity': ['login', '--status']}


def executable(key):
    home = Path.home()
    tool = BINARIES[key]
    roots = [
        home / 'Library/Application Support/Монтажная/CLI/bin',
        home / '.local/bin', Path('/opt/homebrew/bin'), Path('/usr/local/bin'),
        home / '.npm-global/bin', home / '.volta/bin', home / '.bun/bin',
        home / '.antigravity/bin', home / '.claude/local',
    ]
    if key == 'codex':
        roots[:0] = [Path('/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS'),
                     Path('/Applications/Codex.app/Contents/Resources')]
    roots.extend(sorted((home / '.nvm/versions/node').glob('v*/bin'), reverse=True))
    for root in roots:
        f = root / tool
        if f.is_file() and os.access(f, os.X_OK):
            return str(f)
    return None


def environment():
    # Embedded Python, cloud storage and other providers' settings must stay local.
    env = {k:v for k,v in os.environ.items()
           if not k.startswith(('PYTHON', 'PITCH_', 'RCLONE_', 'GCLI_', 'CLAUDECODE'))}
    env['PATH'] = str(Path.home() / '.local/bin') + ':/opt/homebrew/bin:/usr/local/bin:' + env.get('PATH','/usr/bin:/bin')
    return env


def availability(key):
    binary = executable(key)
    info = dict(key=key, name=NAMES[key], installed=bool(binary), signedIn=None)
    if not binary:
        return info
    try:
        # CLI auth commands may print the account email. Don't retain or return their output.
        check = subprocess.run([binary, *AUTH[key]], env=environment(), cwd=Path.home(),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=7)
        if check.returncode in (0, 1):
            info['signedIn'] = check.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        pass
    return info


def status():
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        return list(pool.map(availability, NAMES))


STUDIO_MODEL='gpt-6.3-astra'
STUDIO_EFFORT='high'


def invocation(key, prompt, cwd, session, *, studio=False, read_only=False, images=()):
    binary = executable(key)
    if not binary:
        raise FileNotFoundError(NAMES[key])
    sid = str(uuid.UUID(session)) if session else None
    if key == 'codex':
        args = [binary, 'exec', '--skip-git-repo-check', '--json', '-s',
                'read-only' if read_only else 'workspace-write', '-C', str(cwd)]
        if studio:
            if not sid:args += ['--web-search','disabled','--no-subagents']
            if not sid and read_only:
                args += ['--ephemeral', '--no-read-memories']
            if sid:
                args += ['resume']
            args += ['--model', STUDIO_MODEL, '--effort', STUDIO_EFFORT]
            for image in images:
                args += ['-i', str(image)]
            args += [sid, '-'] if sid else ['-']
        else:
            args += ['resume', sid, '-'] if sid else ['--no-subagents', '-']
    elif key == 'claude':
        args = [binary, '-p', '--verbose', '--input-format', 'text', '--output-format', 'stream-json',
                '--permission-mode', 'acceptEdits', '--disable-slash-commands', '--strict-mcp-config',
                '--tools', 'Read,Glob,Grep,Write,Edit,Bash']
        if sid:
            args.extend(['--resume', sid])
    elif key == 'antigravity':
        args = [binary, '--input-format', 'stream-json', '--output-format', 'stream-json',
                '--mode', 'accept-edits', '--disable-slash-commands']
        if sid:
            args.extend(['--conversation', sid])
        prompt = json.dumps({'event':'user', 'message':{'content':prompt}}, ensure_ascii=False) + '\n'
    return args, prompt.encode('utf-8')


class Reply:
    def __init__(self, key):
        self.key = key
        self.session = None
        self.text = ''
        self.done = False
        self.failed = False

    def feed(self, line):
        try:
            e = json.loads(line)
        except (ValueError, UnicodeError):
            return
        if not isinstance(e, dict):
            return
        kind = e.get('type')
        sid = None
        if self.key == 'codex':
            if kind == 'thread.started':
                sid = e.get('thread_id')
            elif kind == 'item.completed':
                item = e.get('item') or {}
                if item.get('type') == 'agent_message':
                    message = str(item.get('text') or '').strip()
                    if item.get('phase') == 'commentary':
                        return message[:650]
                    self.text = message
            elif kind == 'turn.completed':
                self.done = True
            elif kind == 'turn.failed':
                self.failed = True
        elif self.key == 'claude':
            if kind == 'system' and e.get('subtype') == 'init':
                sid = e.get('session_id')
            elif kind == 'result':
                sid = e.get('session_id')
                self.done = e.get('subtype') == 'success' and e.get('is_error') is False
                self.failed = not self.done
                if self.done:
                    self.text = str(e.get('result') or '').strip()
        elif self.key == 'antigravity':
            if e.get('event') == 'init':
                sid = e.get('conversation_id')
            elif e.get('event') == 'result':
                result = e.get('result') or {}
                sid = result.get('conversation_id')
                self.done = result.get('status') == 'SUCCESS'
                self.failed = not self.done
                if self.done:
                    self.text = str(result.get('response') or '').strip()
            elif e.get('event') == 'error':
                self.failed = True
        if sid:
            try:
                sid = str(uuid.UUID(str(sid)))
            except ValueError:
                self.failed = True
                return
            if self.session and self.session != sid:
                self.failed = True
            else:
                self.session = sid



def begin_login(key):
    """Only explicit clicks run the standard local sign-in entry point."""
    binary = executable(key)
    if not binary:
        return False
    args = [binary] + (['auth', 'login'] if key == 'claude' else ['login'])
    try:
        proc = subprocess.Popen(args, env=environment(), cwd=Path.home(), start_new_session=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    import threading
    def reap():
        try:
            proc.wait(timeout=600)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait()
    threading.Thread(target=reap,daemon=True,name='provider-login').start()
    return True
