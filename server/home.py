"""Where the big files of the catalog lie: in .db inside the folder for books. The system disk, above all of a container, is often small,
and the folder for books is where the space is. The unpacked database, which has no pictures in it, stays with the data of the module: books
may lie on a network disk, and SQLite is not safe there.
  .db/get      what is being downloaded now        .db/up     sent through the page
  .db/made     being checked                       .db/ready  checked, waits to be taken into use
  .db/files    the packs of covers in use, as they came: covers are read from them without unpacking, and they are shared further
Archives are deleted as soon as they are not needed: what was unpacked from them is not kept twice.
"""
import logging
import os
import shutil
import threading

log = logging.getLogger('freelib')
HOME = '.db'
NAMES = ('get', 'up', 'made', 'ready', 'files', 'export')  # only these are ever deleted there. export: of an add-on


def size(folder):
    return sum(os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder)) if os.path.isdir(folder) else 0


class Home:
    """Part of the module, see freelib.py"""
    home_thread = None

    def home(self):
        return self.st.get('db_home') or self.file(HOME)

    def big(self, name):
        return os.path.join(self.home(), name)

    def home_here(self):
        """False: the disk with the books is not there. Nothing may be written in its place then."""
        home = self.st.get('db_home')
        if home and not os.path.isdir(home) and os.path.isdir(os.path.join(os.path.dirname(home), '.free-library')):
            os.makedirs(home, exist_ok=True)  # deleted by hand
        return not home or os.path.isdir(home)

    def home_clear(self, *names):
        for n in names:
            shutil.rmtree(self.big(n), ignore_errors=True)
        if 'get' in names and os.path.exists(self.big('get.json')):
            os.remove(self.big('get.json'))

    def home_erase(self, home):
        """Somebody else may have put something there too: only what is ours goes."""
        for n in NAMES:
            shutil.rmtree(os.path.join(home, n), ignore_errors=True)
        try:
            if os.path.exists(os.path.join(home, 'get.json')):
                os.remove(os.path.join(home, 'get.json'))
            os.rmdir(home)
        except OSError:
            pass

    def home_settle(self):
        """The folder for books is chosen or has changed, or it is the first start of a version that keeps the catalog there: everything moves."""
        path = self.st.get('path')
        new, old = os.path.join(path or '/nowhere', HOME), self.home()
        if not path or new == old or not os.path.isdir(path) or self.home_thread and self.home_thread.is_alive():
            return
        going = self.base and self.base['state'] in ('run', 'wait')
        if going:  # it writes there
            self.base_pause()
            self.base_thread.join(60)
        try:
            os.makedirs(new, exist_ok=True)
            os.chmod(new, 0o755)
            if os.path.isdir(old) and os.stat(old).st_dev != os.stat(new).st_dev and any(size(os.path.join(old, n)) for n in ('files', 'ready')):
                self.home_thread = threading.Thread(target=self.home_copy, args=(old, new), daemon=True, name='home')
                self.home_thread.start()  # gigabytes from disk to disk: meanwhile they are used where they are
            else:
                self.home_move(old, new)
        except OSError as x:
            log.warning('the catalog stays in %s: %s', old, x)
        if going:
            self.base_go_on()

    def home_move(self, old, new):
        """On one disk it takes no time."""
        with self.covers_lock:
            self.home_withdraw()
            for n in NAMES:
                if os.path.isdir(os.path.join(old, n)):
                    shutil.rmtree(os.path.join(new, n), ignore_errors=True)
                    try:
                        os.rename(os.path.join(old, n), os.path.join(new, n))
                    except OSError:  # another disk: what has not come whole is downloaded again
                        if n in ('files', 'ready') and size(os.path.join(old, n)):
                            raise
            if os.path.isdir(os.path.join(new, 'get')) and os.path.exists(os.path.join(old, 'get.json')):
                os.replace(os.path.join(old, 'get.json'), os.path.join(new, 'get.json'))
            self.st.set('db_home', new)
        self.home_erase(old)
        self.base_share()

    def home_copy(self, old, new):
        try:
            while not self.stopping:
                here = {(d, n): os.path.getsize(os.path.join(old, d, n)) for d in ('files', 'ready') if os.path.isdir(os.path.join(old, d)) for n in os.listdir(os.path.join(old, d))}
                there = {(d, n): os.path.getsize(os.path.join(new, d, n)) for d in ('files', 'ready') if os.path.isdir(os.path.join(new, d)) for n in os.listdir(os.path.join(new, d))}
                for k in there.keys() - here.keys():
                    os.remove(os.path.join(new, *k))
                need = [k for k in here if there.get(k) != here[k]]
                if not need:
                    with self.covers_lock:
                        if {(d, n) for d in ('files', 'ready') if os.path.isdir(os.path.join(old, d)) for n in os.listdir(os.path.join(old, d))} != here.keys():
                            continue  # a new version has been taken into use meanwhile
                        self.home_withdraw()
                        self.st.set('db_home', new)
                    self.home_erase(old)
                    self.base_share()
                    log.info('the catalog has moved to %s', new)
                    return
                if shutil.disk_usage(new).free < sum(here[k] for k in need) + (1 << 30):
                    self.home_erase(new)
                    log.warning('the catalog stays in %s: no space in %s', old, new)
                    return
                for d, n in need:
                    to = os.path.join(new, d, n)
                    os.makedirs(os.path.dirname(to), exist_ok=True)
                    try:
                        with open(os.path.join(old, d, n), 'rb') as a, open(to + '.tmp', 'wb') as b:
                            while x := a.read(4 << 20):
                                b.write(x)
                                if self.stopping:
                                    return
                        os.replace(to + '.tmp', to)
                    except FileNotFoundError:  # not needed any more
                        pass
        except OSError as x:
            log.warning('the catalog stays in %s: %s', old, x)

    def home_withdraw(self):
        for h in [h for h, p in self.p2p.offered.items() if p == self.big('files')] if self.p2p else []:
            self.p2p.withdraw(h)
