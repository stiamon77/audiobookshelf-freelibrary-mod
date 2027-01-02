#!/usr/bin/env python3
"""Watches for new builds of the module and installs them. Runs as root, started by a timer,
by the button on the settings page, or when Audiobookshelf itself was updated.

Everything it installs is listed in manifest.json, signed with the publisher's key; the public
key came with the installation, so neither the download site nor the module can replace it.

  updater.py            timer or button: check, install when needed
  updater.py --install FILE_OR_DIR   first installation from local files

In a container (docker/abs-free-library) there is no systemd and no root of its own: the program that started
the container restarts things when it is asked through a socket, FL_CONTROL.
  updater.py --place DIR             before Audiobookshelf starts: the version that came with the image
  updater.py --remove WHAT           uninstall, purge or everything
"""
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

ROOT = os.environ.get('FL_ROOT', '/opt/abs-free-library')
DATA = os.environ.get('FL_DATA', '/var/lib/abs-free-library')
STATE = os.path.dirname(os.environ.get('FL_UPDATE_STATUS', '/var/lib/abs-free-library-update/status.json'))
RUN = os.environ.get('FL_RUN', '/run/abs-free-library')
REQUEST = f'{DATA}/update-request'
CLI = '/usr/local/bin/abs-free-library'
AUTO = f'{DATA}/update-auto'
KEY = os.environ.get('FL_KEY', f'{ROOT}/publisher.pem')
ABS_ENV = os.environ.get('FL_ABS_ENV', '/etc/default/audiobookshelf')
BOX = os.environ.get('FL_CONTROL', '')  # in a container
PORT = os.environ.get('FL_PORT', '13379')
MAX = 400 << 20


class Stop(Exception):
    pass
SILENT = 6 * 3600  # how long a module that does not answer is taken for a busy one


def sh(*a, check=True):
    return subprocess.run(a, check=check, capture_output=True, text=True)


def tell(text):
    """Ask the program that started the container. It answers when the thing is done."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(120)
        s.connect(BOX)
        s.sendall(text.encode() + b'\n')
        return s.makefile(encoding='utf-8').readline().strip()


def restart(name):
    if BOX:
        tell(f'restart {name}')
    else:
        sh('systemctl', 'restart', f'{name}.service', check=False)


def active(name):
    return (tell(f'state {name}') if BOX else sh('systemctl', 'is-active', f'{name}.service', check=False).stdout.strip()) == 'active'


def source():
    url = os.environ.get('FL_UPDATE_URL', '').rstrip('/')
    repo = os.environ.get('FL_REPO', '')
    if not url and re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        url = f'https://github.com/{repo}/releases/latest/download'
    return url


def fetch(url, path):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'abs-free-library'}), timeout=60) as r, open(path, 'wb') as f:
            n = 0
            while b := r.read(1 << 20):
                n += len(b)
                if n > MAX:
                    raise Stop('checksum')
                f.write(b)
    except OSError as x:
        print('download:', url, x)
        raise Stop('no_release' if getattr(x, 'code', None) == 404 else 'offline') from x


def verify(folder):
    if sh('openssl', 'pkeyutl', '-verify', '-pubin', '-inkey', KEY, '-rawin', '-in', f'{folder}/manifest.json', '-sigfile', f'{folder}/manifest.sig', check=False).returncode:
        raise Stop('signature')
    return json.load(open(f'{folder}/manifest.json', encoding='utf-8'))


def key(v):
    return [int(x) for x in re.findall(r'\d+', v or '0')]


def abs_version():
    if BOX:
        try:
            return json.load(open(os.environ.get('FL_ABS_APP', '/app') + '/package.json', encoding='utf-8'))['version']
        except (OSError, ValueError, KeyError):
            return ''
    r = sh('dpkg-query', '-W', '-f', '${Version}', 'audiobookshelf', check=False)
    return r.stdout.strip() if not r.returncode else ''


def installed():
    try:
        return open(f'{ROOT}/current/server/VERSION').read().strip()
    except OSError:
        return ''


def client_build(version):
    try:
        return open(f'{ROOT}/clients/{version}/.complete').read().strip()
    except OSError:
        return ''


def get(url, x, folder):
    """A file named in the signed manifest, checked against its checksum."""
    path = os.path.join(folder, os.path.basename(x['file']))
    if not os.path.exists(path):
        fetch(f"{url}/{x['file']}", path)
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while b := f.read(1 << 20):
            h.update(b)
    if h.hexdigest() != x['sha256']:
        raise Stop('checksum')
    return path


def unpack(path, target):
    tmp = target + '.new'
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with tarfile.open(path) as t:
        t.extractall(tmp, filter='data')
    return tmp


def health(url, seconds):
    until = time.time() + seconds
    while time.time() < until:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=5) as r:
                return r.read()
        except OSError:
            time.sleep(1)
    return None


def abs_url():
    env = {}
    try:
        env = dict(x.strip().split('=', 1) for x in open(ABS_ENV, encoding='utf-8') if '=' in x and not x.startswith('#'))
    except OSError:
        pass
    host = env.get('HOST', '').strip('"\'')
    host = '127.0.0.1' if host in ('', '0.0.0.0', '::') else host
    base = env.get('ROUTER_BASE_PATH', '/audiobookshelf').strip('"\'').strip('/')
    return f"http://{host}:{env.get('PORT', '13378')}" + (f'/{base}' if base else '')


def point(link, target):
    os.symlink(target, link + '.new')
    os.replace(link + '.new', link)


def listening():
    """Somebody has an open player, or the module is in the middle of a task, such as creating the cards.

    A module that runs and says nothing is taken for a busy one, but not for ever: a new version may be what cures it."""
    r, mark = health(f'http://127.0.0.1:{PORT}/health', 20), f'{STATE}/silent'
    if r:
        if os.path.exists(mark):
            os.remove(mark)
        return bool(json.loads(r).get('busy'))
    if not active('abs-free-library'):
        return False
    if not os.path.exists(mark):
        os.makedirs(STATE, exist_ok=True)
        open(mark, 'w').close()
    return time.time() - os.path.getmtime(mark) < SILENT


def lay(url, m, version, folder):
    """Unpack the module and the client for this server version. Nothing uses them yet. Returns their folders."""
    new, c = m['module'], m['clients'][version]
    old, old_client = os.path.realpath(f'{ROOT}/current'), os.path.realpath(f'{ROOT}/clients/{version}')
    release, client = f'{ROOT}/releases/{new}-{m["server"]["sha256"][:12]}', f'{ROOT}/builds/{version}-{c["sha256"][:12]}'
    server_file, client_file = get(url, m['server'], folder), get(url, c, folder)
    if release != old:
        tmp = unpack(server_file, release)
        shutil.rmtree(release, ignore_errors=True)
        os.replace(tmp, release)
    if client != old_client or not client_build(version):
        tmp = unpack(client_file, client)
        inner = os.path.join(tmp, 'client-react')
        if not BOX:  # there everything has one owner
            sh('chown', '-R', 'audiobookshelf:audiobookshelf', inner)  # the server rewrites the base path inside
        open(os.path.join(inner, '.complete'), 'w').write(new)
        shutil.rmtree(client, ignore_errors=True)
        os.replace(inner, client)
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(f'{ROOT}/clients', exist_ok=True)
    return release, client


def install(url, m, version, folder, wait=False):
    """Put a new module and a client for this server version in place; go back if anything does not start."""
    old, old_client = os.path.realpath(f'{ROOT}/current'), os.path.realpath(f'{ROOT}/clients/{version}')
    release, client = lay(url, m, version, folder)
    if wait and listening():  # something began while the files were coming
        raise Stop('busy')

    def switch(a, b):
        """a: module folder or None, b: client folder or None"""
        if a:
            point(f'{ROOT}/current', a)
        units_changed = units(a) if a else False
        restart_abs = os.path.realpath(f'{ROOT}/clients/{version}') != (b or '') or units_changed
        if b:
            point(f'{ROOT}/clients/{version}', b)
        elif os.path.lexists(f'{ROOT}/clients/{version}'):
            os.remove(f'{ROOT}/clients/{version}')
        restart('abs-free-library')
        if restart_abs:
            restart('audiobookshelf')
        r = health(f'http://127.0.0.1:{PORT}/health', 30)
        good = bool(r) and (not a or json.loads(r)['version'] == open(f'{a}/server/VERSION').read().strip())
        if not good or health(abs_url() + '/login', 90) is None:
            return False
        try:
            chosen = open(f'{RUN}/client.env').read().strip().partition('=')[2]
        except OSError:
            chosen = ''
        if b and chosen != b:
            return False
        time.sleep(3)  # a server that keeps restarting may answer for a moment
        return active('audiobookshelf') and active('abs-free-library')

    if not switch(release, client):
        print('the new version did not start, going back')
        had = old != f'{ROOT}/current' and os.path.isdir(old)
        switch(old if had else None, old_client if os.path.isdir(old_client) else None)
        raise Stop('rolled_back')
    clean(release, old, client, old_client)


def units(release):
    if BOX:
        return False
    changed = False
    for name in os.listdir(f'{release}/system'):
        if name.startswith('abs-free-library') and '.' in name:
            text, path = open(f'{release}/system/{name}').read(), f'/etc/systemd/system/{name}'
            if not os.path.exists(path) or open(path).read() != text:
                open(path, 'w').write(text)
                changed = True
    drop = '/etc/systemd/system/audiobookshelf.service.d'
    os.makedirs(drop, exist_ok=True)
    text = open(f'{release}/system/audiobookshelf.conf').read()
    if not os.path.exists(f'{drop}/abs-free-library.conf') or open(f'{drop}/abs-free-library.conf').read() != text:
        open(f'{drop}/abs-free-library.conf', 'w').write(text)
        changed = True
    if changed:
        sh('systemctl', 'daemon-reload')
    return changed


def clean(*keep):
    for d in ('releases', 'builds'):
        for x in os.listdir(f'{ROOT}/{d}'):
            if f'{ROOT}/{d}/{x}' not in keep:
                shutil.rmtree(f'{ROOT}/{d}/{x}', ignore_errors=True)
    for x in os.listdir(f'{ROOT}/clients'):
        if not os.path.exists(f'{ROOT}/clients/{x}'):
            os.remove(f'{ROOT}/clients/{x}')


def status(**x):
    os.makedirs(STATE, exist_ok=True)
    path = f'{STATE}/status.json'
    with open(path + '.new', 'w', encoding='utf-8') as f:
        json.dump(x, f, ensure_ascii=False)
    os.chmod(path + '.new', 0o644)
    os.replace(path + '.new', path)
    os.chmod(STATE, 0o755)


def read(path):
    try:
        return open(path).read(16).strip()
    except OSError:
        return ''


def command():
    """The command abs-free-library, also the one behind the button "Delete the module", is as new as the module."""
    if BOX:  # there it belongs to the image
        return
    try:
        text = open(f'{ROOT}/current/system/install.sh', encoding='utf-8').read()
        if os.path.exists(CLI) and open(CLI, encoding='utf-8').read() != text:
            with open(CLI + '.new', 'w', encoding='utf-8') as f:
                f.write(text)
            os.chmod(CLI + '.new', 0o755)
            os.replace(CLI + '.new', CLI)
    except OSError as x:
        print('command:', x)


def leave(purge):
    """The button "Delete the module": the same as the command, in a unit of its own, because it removes this one."""
    os.remove(REQUEST)
    if BOX:
        return remove('purge' if purge else 'uninstall')
    r = sh('systemd-run', '--collect', '--unit=abs-free-library-remove', '/bin/bash', CLI, 'uninstall', *['--purge'] * purge, check=False)
    if r.returncode:
        print('removal:', r.stderr.strip())
        try:
            old = json.load(open(f'{STATE}/status.json'))
        except (OSError, ValueError):
            old = {}
        status(**{**old, 'error': 'internal'})


def check():
    command()
    asked = read(REQUEST)
    if asked in ('uninstall', 'purge'):
        return leave(asked == 'purge')
    auto = read(AUTO) != '0'
    version, now = abs_version(), int(time.time())
    m, error = None, None
    try:
        old = json.load(open(f'{STATE}/status.json'))
    except (OSError, ValueError):
        old = {}
    failed = old.get('failed')
    try:
        url = source()
        if not url:
            raise Stop('no_repo')
        with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
            fetch(f'{url}/manifest.json', f'{folder}/manifest.json')
            fetch(f'{url}/manifest.sig', f'{folder}/manifest.sig')
            m = verify(folder)
            fits = version in m['clients']
            newer = key(m['module']) > key(installed())
            this = [version, m['server']['sha256'], m['clients'].get(version, {}).get('sha256')]
            orphan = not client_build(version)  # the server was updated and has no build of ours
            if not fits:
                if orphan:
                    raise Stop('unsupported')
            elif (newer or orphan and key(m['module']) >= key(installed())) and (asked == 'install' or (orphan or auto) and this != failed and not listening()):
                print(f"installing {m['module']} for Audiobookshelf {version}")
                try:
                    install(url, m, version, folder, wait=asked != 'install' and not orphan)
                    failed = None
                except Stop as x:
                    if str(x) == 'rolled_back':  # do not restart the server every hour for the same build
                        failed = this
                    raise
    except Stop as x:
        error = None if str(x) == 'busy' else str(x)  # the next check will do it
    except Exception as x:
        print(type(x).__name__, x)
        error = 'internal'
    finally:
        if os.path.lexists(REQUEST):
            os.remove(REQUEST)
    if error:
        print('result:', error)
    elif m and failed and failed == [version, m['server']['sha256'], m['clients'].get(version, {}).get('sha256')]:
        error = 'rolled_back'
    have = installed()
    available = bool(m) and version in m['clients'] and key(m['module']) > key(have)
    status(checked=now, latest=m['module'] if m else None, notes=m.get('notes') if m else None, available=available, error=error, abs=version, failed=failed,
           servers=sorted(m['clients']) if m else old.get('servers'))  # versions of Audiobookshelf with a build of ours


# ---------- in a container ----------
def place(folder):
    """What came with the image. A module that has updated itself since then stays; for an Audiobookshelf
    that is new to it the check, which comes soon after the start, looks for a client."""
    m, version = verify(folder), abs_version()
    if version not in m['clients'] or key(m['module']) < key(installed()):
        return
    if not installed():
        backup()
    release, client = lay('file://' + os.path.abspath(folder), m, version, folder)
    point(f'{ROOT}/current', release)
    point(f'{ROOT}/clients/{version}', client)
    clean(release, client)
    status(checked=int(time.time()), latest=m['module'], notes=None, available=False, error=None, abs=version, servers=sorted(m['clients']))


def backup():
    """The module never writes to the database of Audiobookshelf, but it creates a library there through the API."""
    source, copies = os.path.join(os.environ.get('CONFIG_PATH', '/config'), 'absdatabase.sqlite'), os.path.join(os.path.dirname(ROOT), 'backup')
    if not os.path.exists(source) or os.path.isdir(copies):
        return
    os.makedirs(copies, mode=0o700)
    target = f'{copies}/absdatabase-{time.strftime("%Y-%m-%d")}.sqlite'
    try:
        a, b = sqlite3.connect(f'file:{source}?mode=ro', uri=True), sqlite3.connect(target)
        a.backup(b)
        good = b.execute('pragma quick_check').fetchone()[0] == 'ok'
    except sqlite3.Error as x:
        good = print('backup:', x)
    if not good:
        shutil.rmtree(copies, ignore_errors=True)
        raise Stop('backup')
    os.chmod(target, 0o600)
    print('Copy of the database:', target)


def remove(what):
    """The same as "abs-free-library uninstall" of the package. The image stays and works as plain Audiobookshelf."""
    code = next((x for x in (f'{ROOT}/current', f'{os.path.dirname(KEY)}/module') if os.path.exists(f'{x}/server/freelib.py')), '')
    tool = lambda x: sh(sys.executable, '-B', f'{code}/server/freelib.py', x, check=False)  # noqa: E731
    home, known = os.path.dirname(ROOT), os.path.exists(f'{DATA}/state.sqlite')
    tell('stop abs-free-library')  # it would hide them again
    wiped = keys = ''
    if known:
        tool('--release')  # nobody must be left with hidden books
        if what == 'everything':
            r = tool('--wipe')
            wiped = r.stdout.strip() if not r.returncode else 'failed'
            if wiped == 'failed':
                print((r.stderr.strip().splitlines() or [''])[-1])
        if wiped != 'failed':
            r = tool('--forget-keys')
            keys = r.stdout.strip() if not r.returncode else 'left'
    tell('off')
    for x in [ROOT, STATE] + [DATA, f'{home}/addons'] * (what == 'purge' or wiped in ('ok', 'left')):
        shutil.rmtree(x, ignore_errors=True)
    print('removed:', what, wiped, keys)
    return wiped != 'failed'


def first(folder):
    m, version = verify(folder), abs_version()
    if version not in m['clients']:
        sys.exit(f"No build for Audiobookshelf {version or '(not installed as a package)'}. Available: {', '.join(m['clients'])}")
    try:
        install('file://' + os.path.abspath(folder), m, version, folder)
    except Stop as x:
        sys.exit(f'Installation failed: {x}')
    status(checked=int(time.time()), latest=m['module'], notes=None, available=False, error=None, abs=version, servers=sorted(m['clients']))


if __name__ == '__main__':
    os.umask(0o022)
    if sys.argv[1:2] == ['--remove']:
        sys.exit(not remove(sys.argv[2]))
    for d in ('releases', 'builds', 'clients'):
        os.makedirs(f'{ROOT}/{d}', exist_ok=True)
    if len(sys.argv) == 3 and sys.argv[1] == '--install':
        first(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == '--place':
        try:
            place(sys.argv[2])
        except Stop as x:
            sys.exit(f'The module from the image was not installed: {x}')
    else:
        check()
