#!/usr/bin/env python3
"""Build a release: a web client for every Audiobookshelf version, the module, a signed manifest.

  release.py --new-key publisher.key                     once; keep the file private
  release.py client 3.0.1 [3.0.2 ...] --out dist         needs Node.js 24, pnpm, network
  release.py pack --clients dist --key publisher.key --repo owner/name --out release
  release.py notes release/manifest.json

GitHub does the same by itself, see .github/workflows/release.yml. The module version is in VERSION,
what is new in it goes to NOTES.json."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
MODULE = (HERE / 'VERSION').read_text().strip()


def run(*a, **k):
    subprocess.run(a, check=True, **k)


def tarball(repo, tag, target):
    with tempfile.NamedTemporaryFile(suffix='.tar.gz') as f:
        with urllib.request.urlopen(f'https://codeload.github.com/{repo}/tar.gz/refs/tags/{tag}') as r:
            shutil.copyfileobj(r, f)
        f.flush()
        with tarfile.open(f.name) as t:
            t.extractall(target, filter='data')
    return next(pathlib.Path(target).iterdir())


def pack(path, folder, names):
    def plain(i):
        i.uid = i.gid = 0
        i.uname = i.gname = ''
        return None if '__pycache__' in i.name else i
    with tarfile.open(path, 'w:gz', compresslevel=9) as t:
        for n in names:
            t.add(folder / n, f'./{n}', filter=plain)
    return dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def build_client(version, out):
    with tempfile.TemporaryDirectory() as tmp:
        server = tarball('advplyr/audiobookshelf', f'v{version}', f'{tmp}/server')
        tag = json.loads((server / 'package.json').read_text())['clientReactRelease']
        client = tarball('audiobookshelf/audiobookshelf-client-react', tag, f'{tmp}/client')
        run('python3', str(HERE / 'client/apply.py'), str(client))
        env = dict(os.environ, CYPRESS_INSTALL_BINARY='0', NEXT_TELEMETRY_DISABLED='1')
        for c in (['install', '--frozen-lockfile'], ['exec', 'tsc', '--noEmit'], ['build'], ['assemble-runtime']):
            run('pnpm', *c, cwd=client, env=env)
        shutil.copy(client / 'LICENSE', client / 'dist/client-react/LICENSE')
        x = dict(pack(out / f'client-{version}-{MODULE}.tar.gz', client / 'dist', ['client-react']), client=tag)
    (out / f'client-{version}.json').write_text(json.dumps(x))


def client(o):
    out = pathlib.Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    for v in o.servers:
        build_client(v, out)


def pack_release(o):
    out = pathlib.Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    (HERE / 'server/VERSION').write_text(MODULE + '\n')
    shutil.copy(HERE / 'NOTES.json', HERE / 'server/NOTES.json')
    notes = json.loads((HERE / 'NOTES.json').read_text(encoding='utf-8'))
    if not notes.get(MODULE):
        sys.exit(f'NOTES.json says nothing about {MODULE}')
    m = dict(module=MODULE, notes=notes.get(MODULE, {}), clients={})
    public = subprocess.run(['openssl', 'pkey', '-in', o.key, '-pubout'], check=True, capture_output=True, text=True).stdout.strip()
    text = (HERE / 'install.sh.in').read_text(encoding='utf-8').replace('@REPO@', o.repo).replace('@KEY@', public)
    (HERE / 'system/install.sh').write_text(text, encoding='utf-8')  # the updater puts it in the place of the command
    old = pathlib.Path(o.old) / 'manifest.json' if o.old else None
    old = json.loads(old.read_text()) if old and old.exists() else dict(module=None, clients={})
    if old['module'] == MODULE:  # only a new Audiobookshelf: the module itself stays exactly the same
        m['server'] = old['server']
        shutil.copy(pathlib.Path(o.old) / old['server']['file'], out)
    else:
        m['server'] = pack(out / f'module-{MODULE}.tar.gz', HERE, ['server', 'system'])
    new = {f.stem.removeprefix('client-'): json.loads(f.read_text()) for f in pathlib.Path(o.clients).glob('client-*.json')}
    for v in o.servers.split() or sorted(new):
        x, folder = (new[v], o.clients) if v in new else (old['clients'][v], o.old)
        shutil.copy(pathlib.Path(folder) / x['file'], out)
        m['clients'][v] = x
    (out / 'manifest.json').write_text(json.dumps(m, ensure_ascii=False, indent=1))
    run('openssl', 'pkeyutl', '-sign', '-inkey', o.key, '-rawin', '-in', str(out / 'manifest.json'), '-out', str(out / 'manifest.sig'))
    (out / 'install.sh').write_text(text, encoding='utf-8')
    os.chmod(out / 'install.sh', 0o755)
    print(*sorted(f'{x.name} {x.stat().st_size}' for x in out.iterdir()), sep='\n')


def notes(o):
    m = json.loads(pathlib.Path(o.manifest).read_text())
    print('Audiobookshelf: ' + ', '.join(m['clients']) + '\n')
    for lang in ('en', 'ru'):
        if m['notes'].get(lang):
            print(m['notes'][lang] + '\n')


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--new-key', metavar='FILE')
    s = a.add_subparsers()
    c = s.add_parser('client')
    c.add_argument('servers', nargs='+')
    c.add_argument('--out', default='dist')
    c.set_defaults(f=client)
    p = s.add_parser('pack')
    p.add_argument('--clients', default='dist')
    p.add_argument('--old')
    p.add_argument('--servers', default='')
    p.add_argument('--key', required=True)
    p.add_argument('--repo', default='')
    p.add_argument('--out', default='release')
    p.set_defaults(f=pack_release)
    n = s.add_parser('notes')
    n.add_argument('manifest')
    n.set_defaults(f=notes)
    o = a.parse_args()
    if o.new_key:
        run('openssl', 'genpkey', '-algorithm', 'ed25519', '-out', o.new_key)
        os.chmod(o.new_key, 0o600)
    elif hasattr(o, 'f'):
        o.f(o)
    else:
        a.print_help()


if __name__ == '__main__':
    main()
