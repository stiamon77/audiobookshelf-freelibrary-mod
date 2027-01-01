#!/bin/bash
# Checks an image the way people use it:  check.sh IMAGE OFFICIAL_IMAGE RELEASE_DIR
# An official container is replaced by ours and back; the module is installed, updated, goes back from broken
# versions and is removed. Needs docker, python3 with libtorrent, openssl, curl and root.
set -euo pipefail
image=$1 official=$2 release=$(readlink -f "$3")
here=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d /var/tmp/free-library-check.XXXXXX)
port=13378 url=
export NO_PROXY=127.0.0.1

finish() {
  local code=$?
  [ "$code" = 0 ] || docker logs --tail 150 fl-check || true
  docker rm -f fl-check >/dev/null 2>&1 || true
  [ -z "${web:-}" ] || kill "$web" 2>/dev/null || true
  rm -rf "$work"
  exit "$code"
}
trap finish EXIT

start() { # IMAGE [docker options]
  local what=$1; shift
  docker rm -f fl-check >/dev/null 2>&1 || true
  docker run -d --name fl-check -v "$work/config:/config" -v "$work/metadata:/metadata" -v "$work/audiobooks:$work/audiobooks" "$@" "$what" >/dev/null
  answers
}
answers() {
  curl -fsS --retry 60 --retry-all-errors --retry-delay 1 -o /dev/null "$url/login" 2>/dev/null || { echo "FAIL Audiobookshelf does not answer"; exit 1; }
}
fl() { docker exec fl-check abs-free-library "$@"; }
has() { # WHAT TEXT: a line of the status
  fl status > "$work/status"
  grep -q "$2" "$work/status" || { echo "FAIL $1"; cat "$work/status"; exit 1; }
  echo "ok   $1"
}

echo '--- an official container becomes ours'
url=http://127.0.0.1:$port/audiobookshelf
if curl -s -o /dev/null "$url/login"; then echo "Port $port is taken by something else"; exit 1; fi
mkdir -p "$work"/{config,metadata,audiobooks}
start "$official" --network host -e PORT=$port
curl -fsS -X POST -H 'Content-Type: application/json' -d '{"newRoot":{"username":"root","password":"check-password"}}' "$url/init" >/dev/null
start "$image" --network host -e PORT=$port -e FL_P2P_PEERS=127.0.0.1:18098
has 'the module is there' 'with the Free Library section'
ls "$work"/config/free-library/backup/absdatabase-*.sqlite
python3 "$here/ci/make_catalog.py" "$work/check.sqlite"
python3 "$here/ci/check.py" "$url" "$work/check.sqlite" "$work/audiobooks/check"

echo '--- off and on'
fl uninstall; answers
has 'switched off' 'switched off'
python3 "$here/ci/check.py" "$url" removed
docker restart fl-check >/dev/null; answers
has 'and stays so' 'stock, without the section'
fl install; answers
has 'on again' 'with the Free Library section'
python3 "$here/ci/check.py" "$url" again
docker exec fl-check pkill -9 -f server/freelib.py; sleep 8
has 'a module that fell is started again' 'abs-free-library: active'

echo '--- everything is removed, and the official image again'
fl uninstall --everything; answers
python3 "$here/ci/check.py" "$url" wiped "$work/audiobooks/check"
start "$official" --network host -e PORT=$port
python3 "$here/ci/check.py" "$url" wiped "$work/audiobooks/check"

echo '--- updates: an ordinary network, an ordinary user'
# the same release and three newer ones, signed with a throwaway key
python3 - "$release" "$work/rel" <<'PY'
import hashlib, io, json, os, pathlib, shutil, subprocess, sys, tarfile
old, out = map(pathlib.Path, sys.argv[1:])
out.mkdir()
key = out / 'key'
subprocess.run(['openssl', 'genpkey', '-algorithm', 'ed25519', '-out', key], check=True)
(out / 'key.pem').write_bytes(subprocess.run(['openssl', 'pkey', '-in', key, '-pubout'], check=True, capture_output=True).stdout)
m = json.loads((old / 'manifest.json').read_text())
abs_ = max(m['clients'], key=lambda v: [int(x) for x in v.split('.')])


def again(source, target, change):
    with tarfile.open(source) as a, tarfile.open(target, 'w:gz', compresslevel=1) as b:
        for i in a:
            data = a.extractfile(i).read() if i.isfile() else None
            if data is not None:
                data = change(i.name.removeprefix('./'), data)
                i.size = len(data)
            b.addfile(i, io.BytesIO(data) if data is not None else None)
    return dict(file=target.name, sha256=hashlib.sha256(target.read_bytes()).hexdigest())


for name, version in (('same', m['module']), ('good', m['module'] + '.1'), ('module', m['module'] + '.2'), ('client', m['module'] + '.3')):
    d = out / name
    d.mkdir()
    new, c = dict(m, module=version, clients={abs_: m['clients'][abs_]}), m['clients'][abs_]

    def module(path, data):
        if path == 'server/VERSION':
            return version.encode() + b'\n'
        return b'raise SystemExit("broken on purpose")\n' if name == 'module' and path == 'server/freelib.py' else data
    if name == 'same':
        shutil.copy(old / m['server']['file'], d)
    else:
        new['server'] = again(old / m['server']['file'], d / f'module-{version}.tar.gz', module)
    if name == 'client':
        new['clients'] = {abs_: dict(c, **again(old / c['file'], d / 'client-broken.tar.gz', lambda p, x: b'throw new Error("broken on purpose")\n' if p == 'client-react/next.config.mjs' else x))}
    else:
        shutil.copy(old / c['file'], d)
    (d / 'manifest.json').write_text(json.dumps(new))
    subprocess.run(['openssl', 'pkeyutl', '-sign', '-inkey', key, '-rawin', '-in', d / 'manifest.json', '-out', d / 'manifest.sig'], check=True)
os.remove(key)
print(m['module'], file=open(out / 'version', 'w'))
PY
chmod -R a+rX "$work/rel"
version=$(cat "$work/rel/version")
rm -rf "$work"/{config,metadata}; mkdir "$work"/{config,metadata}; chown 1000:1000 "$work"/{config,metadata}; chmod 755 "$work"
python3 -m http.server 18077 --directory "$work/rel" >/dev/null 2>&1 & web=$!
url=http://127.0.0.1:13390/audiobookshelf
start "$image" --user 1000:1000 -p 13390:80 --add-host host.docker.internal:host-gateway -e FL_UPDATE_URL=http://host.docker.internal:18077/next \
  -v "$work/rel/key.pem:/opt/abs-free-library/publisher.pem:ro" -v "$work/rel/same:/opt/abs-free-library/release:ro"
has 'works without root' 'with the Free Library section'
next() { ln -sfn "$1" "$work/rel/next"; fl update >/dev/null; answers; }
next good; has 'an update is installed' "^Module: $version.1$"
next module; has 'a broken module is not kept' "^Module: $version.1$"; has 'and it is said' 'rolled_back'
next client; has 'a broken client is not kept' "^Module: $version.1$"; has 'the pages work' 'with the Free Library section'
docker restart fl-check >/dev/null; answers
has 'the update outlives the container' "^Module: $version.1$"
[ "$(docker inspect -f '{{.RestartCount}}' fl-check)" = 0 ]
echo 'The image is good'
