"""One fair pool of editing slots for every open project in the Mac app."""
from collections import deque
import threading,logging
limit=3
_busy=0
SKIPPED=object()
_queue=deque()
_lock=threading.Lock()
def start(target):
 global _busy
 with _lock:
  if target not in _queue:_queue.append(target)
  while _queue and _busy<limit:
   dispatcher=_queue.popleft()
   try:running=dispatcher.start_one()
   except Exception:
    logging.exception('Не удалось запустить рабочую сессию')
    continue
   if running:
    if running is not SKIPPED:_busy+=1
    _queue.append(dispatcher)
def finished(dispatcher):
 global _busy
 with _lock:
  assert _busy>0
  _busy-=1
 start(dispatcher)
