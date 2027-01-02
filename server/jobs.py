"""Long jobs: making the library, putting a new version of the catalog into it. Tens of thousands of cards take hours, and meanwhile
Audiobookshelf may be restarted, may be too busy to answer in time, and the module itself may be updated. So what has to be done is written
down first. A job that was broken off begins again by itself, after a while or after a restart, and goes on from where it was: every step
first looks what is there already.
"""
import http.client
import logging
import os
import queue
import re
import time
import urllib.error

log = logging.getLogger('freelib')
WAITS = [float(x) for x in os.environ.get('FL_JOB_WAITS', '15,60,180,600,1800').split(',')]
PATIENCE = float(os.environ.get('FL_JOB_PATIENCE', 300))  # Audiobookshelf does not answer: seconds before the job is put off
AGAIN = {'internal', 'scan_incomplete', 'abs_down', 'folder_not_writable', 'busy'}  # with time it may pass; the rest is for a person to decide
LASTING = {'build': 'build', 'finish_update': 'update', 'refresh_texts': 'texts'}
PAGE = int(os.environ.get('FL_JOB_PAGE', 1000))


class Jobs:
    """Part of the module, see freelib.py"""
    job_tries, job_lost, job_last = 0, None, None

    def put(self, kind, f, *a):
        if not self.supported():
            raise self.Fail('unsupported')
        with self.turn:
            if self.working():
                raise self.Fail('busy')
            if f.__name__ in LASTING:
                self.st.set('dropped', False)
                self.job_add(f.__name__)
            elif kind in ('erase', 'leave'):  # there is nothing to go on with after that
                self.st.set('todo', [])
            self.job_tries, self.job_lost = 0, None
            self.job = dict(kind=kind, stage='wait', done=0, total=0)
        self.jobs.put(None if f.__name__ in LASTING else (kind, f, a))

    def job_add(self, name):
        todo = self.st.get('todo')
        if name not in todo:
            self.st.set('todo', [*todo, name])

    def working(self):
        return bool(self.job and 'stage' in self.job)

    def job_due(self):
        """Something is not finished yet. What can wait, waits for it."""
        return self.working() or bool(self.st.get('todo'))

    def job_now(self):
        """The button: do not wait any longer"""
        with self.turn:
            if self.job and self.job.get('again'):
                self.job = dict(kind=self.job['kind'], stage='wait', done=0, total=0)
        self.jobs.put(None)

    def job_drop(self):
        with self.turn:
            if self.job and self.job.get('again'):
                self.st.set('todo', [])
                self.st.set('plan', None)
                self.st.set('dropped', True)
                self.job = None

    def job_resume(self):
        """After a start. Audiobookshelf is often started at the same time. What an older version of the module has given up, the new one tries again."""
        if self.st.get('ran') != self.VERSION:
            self.st.set('ran', self.VERSION)
            if not self.st.get('todo') and not self.st.get('dropped') and self.lost():
                self.st.set('todo', ['build'])
        if todo := self.st.get('todo'):
            log.info('goes on: %s', ', '.join(todo))
            self.job = dict(kind=LASTING[todo[0]], again=time.time() + WAITS[0] / 2, why=None, params={})

    def job_loop(self):
        while True:
            again = (self.job or {}).get('again')
            try:
                x = self.jobs.get(timeout=max(0, again - time.time()) if again else None)
            except queue.Empty:
                x = None
            if x:
                self.job_run(*x)
            while (todo := self.st.get('todo')) and not self.stopping and (self.job or {}).get('again', 0) <= time.time():
                name = next((n for n in todo if n in LASTING), None)
                if not name:
                    self.st.set('todo', [])
                elif not self.job_run(LASTING[name], getattr(self, name), (), name):
                    break

    def job_run(self, kind, f, a, name=None):
        """True: done with it, well or not. False: later"""
        with self.turn:
            self.job = dict(kind=kind, stage='wait', done=0, total=0)
        self.job_last = None
        code, params = None, {}
        try:
            f(*a)
        except self.Fail as x:
            log.warning('%s: %s', kind, x)
            code, params = x.code, x.params
        except (OSError, http.client.HTTPException) as x:  # no answer, or "internal error" of Audiobookshelf
            log.warning('%s: %r', kind, x)
            own = isinstance(x, OSError) and x.errno and not isinstance(x, (ConnectionError, TimeoutError, urllib.error.URLError))  # the disk
            code = 'internal' if own else 'abs_down'
        except Exception:
            log.exception('%s failed', kind)
            code = 'internal'
        if name and code in AGAIN:
            # as long as there is progress between the attempts they stay frequent
            self.job_tries = 1 if self.job_last and self.job_last != self.job_lost else self.job_tries + 1
            self.job_lost = self.job_last or self.job_lost
            if code not in ('scan_incomplete', 'internal') or self.job_tries <= 6:
                last = self.job or {}
                self.job = dict(kind=kind, again=time.time() + WAITS[min(self.job_tries, len(WAITS)) - 1], why=code, params=params, done=last.get('done'), total=last.get('total'))
                return False
        if name:
            self.st.set('todo', [n for n in self.st.get('todo') if n != name])
            self.job_tries, self.job_lost = 0, None
        self.job = dict(kind=kind, error=code, params=params) if code else dict(kind=kind, finished=int(time.time()))
        if not code and (more := next((n for n in self.st.get('todo') if n in LASTING), None)):  # the other half of it comes at once: not a moment without work in between
            self.job = dict(kind=LASTING[more], stage='wait', done=0, total=0)
        self.people_wake.set()
        return True

    # ---------- Audiobookshelf, which may be busy ----------
    def patient(self, method, path, body=None, timeout=120):
        """Ask until there is an answer, but not for ever. In the middle of a scan of a big library it may take minutes."""
        until, pause = time.time() + PATIENCE, 1
        while True:
            try:
                return self.api(method, path, body, timeout=timeout)
            except urllib.error.HTTPError as x:
                if x.code < 500 and x.code != 429:
                    raise
                why = x
            except (OSError, http.client.HTTPException) as x:
                why = x
            if self.stopping or time.time() > until:
                raise why
            log.info('Audiobookshelf is not answering (%s), once more in %d s', why, pause)
            time.sleep(pause)
            pause = min(30, pause * 2)

    def every_item(self, *sorts, ask=None):
        """Everything in the library, page by page: in one piece a list of a hundred thousand books is too much for Audiobookshelf."""
        lib, seen = self.st.get('library_id'), set()
        for sort in sorts or ('addedAt',):
            n = 0
            while True:
                rows = (ask or self.patient)('GET', f'/api/libraries/{lib}/items?limit={PAGE}&page={n}&minified=1&sort={sort}', timeout=600)['results']
                for x in rows:
                    if x['id'] not in seen:
                        seen.add(x['id'])
                        yield x
                n += 1
                if len(rows) < PAGE:
                    break

    def scan(self, total):
        """Audiobookshelf reads the folder. It is asked again as long as every time it finds more: a restart breaks a scan off without a word."""
        lib, before = self.st.get('library_id'), None
        while True:
            self.step('scan', 0, total)
            self.patient('POST', f'/api/libraries/{lib}/scan')
            time.sleep(1)
            until, seen = time.time() + 6 * 3600, 0
            while time.time() < until:
                if self.stopping:
                    raise InterruptedError
                running = [t for t in self.patient('GET', '/api/tasks')['tasks'] if not t.get('isFinished') and (t.get('data') or {}).get('libraryId') == lib]
                if not running:
                    break
                now = self.patient('GET', f'/api/libraries/{lib}/items?limit=1&minified=1').get('total', 0)
                if now > seen:  # about 15 books a second: hundreds of thousands take longer than any fixed time
                    until, seen = time.time() + 6 * 3600, now
                self.step('scan', now, total)
                time.sleep(2)
            found = {}
            for x in self.every_item('addedAt', 'media.metadata.title') if self.lost() else self.every_item():
                m = re.fullmatch(r'\d\d/(\d+)', x['relPath'].replace('\\', '/'))
                if m:
                    found[int(m[1])] = x['id']
            with self.st.lock:
                for r in self.st.q('select id,abs_id from items'):
                    if found.get(r['id']) and found[r['id']] != r['abs_id']:
                        self.st.q('update items set abs_id=? where id=?', found[r['id']], r['id'])
            lost = self.lost()
            if not lost:
                return
            log.warning('%d books are not in the library after the scan: %s', len(lost), lost[:20])
            self.job_last = len(lost)
            if before is not None and len(lost) >= before:
                raise self.Fail('scan_incomplete', n=len(lost))
            before = len(lost)

    def lost(self):
        return [r['id'] for r in self.st.q('select id from items where abs_id is null and gone=0')]

