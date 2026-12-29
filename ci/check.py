#!/usr/bin/env python3
"""End-to-end check on a machine with a fresh Audiobookshelf and the module installed.

It walks through what an administrator does and fails if Audiobookshelf changed in a way
the module does not understand. A build is published only after this check has passed.

  check.py URL CATALOG FOLDER       e.g. check.py http://127.0.0.1:13378/audiobookshelf check.sqlite /audiobooks/check
"""
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request

base, catalog, folder = sys.argv[1].rstrip('/'), sys.argv[2], sys.argv[3]
jar = http.cookiejar.CookieJar()
web = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar))
PASSWORD = 'check-password'


def call(method, path, body=None, token=None, raw=None):
    headers = {'Content-Type': 'application/octet-stream' if raw is not None else 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    with web.open(urllib.request.Request(base + path, data, headers, method=method), timeout=60) as r:
        text = r.read().decode()
    try:
        return json.loads(text)
    except ValueError:
        return text


def page(command, body=None, raw=None):
    """The same way the settings page talks to the module."""
    x = call('GET' if body is None and raw is None else 'POST', '/internal-api/free-library/' + command, body, raw=raw)
    assert x['ok'], f"{command}: {x['error']} {x['params']}"
    return x['data']


def ok(what, passed, detail=''):
    print('ok  ' if passed else 'FAIL', what, detail, flush=True)
    if not passed:
        sys.exit(1)


def job():
    for _ in range(240):
        s = page('state')
        if not (s['job'] or {}).get('stage'):
            assert not (s['job'] or {}).get('error'), s['job']
            return s
        time.sleep(.5)
    sys.exit('FAIL the task did not finish')


for _ in range(60):
    try:
        status = call('GET', '/status')
        break
    except OSError:
        time.sleep(1)
print('Audiobookshelf', status['serverVersion'])
if not status['isInit']:
    call('POST', '/init', {'newRoot': {'username': 'root', 'password': PASSWORD}})
token = call('POST', '/login', {'username': 'root', 'password': PASSWORD})['user']['accessToken']
call('POST', '/internal-api/login', {'username': 'root', 'password': PASSWORD})
ok('signed in through the web client', any(c.name == 'access_token' for c in jar))

for lang, title in (('ru', 'Свободная библиотека'), ('en-us', 'Free Library')):
    call('PATCH', '/api/settings', {'language': lang}, token)
    for c in list(jar):
        if c.name == 'language':
            jar.clear(c.domain, c.path, c.name)
    html = call('GET', '/settings/free-library')
    ok(f'the settings page opens, language {lang}', title in html)
ok('it is in the settings menu', 'settings/free-library' in call('GET', '/settings/general'))

s = page('state')
ok('the module supports this version', s['supported'])
page('key', {})
page('upload?name=check.sqlite', raw=open(catalog, 'rb').read())
s = job()
ok('catalog accepted', s['catalog']['voices'] == 2)
page('source', {'kind': 'file', 'path': folder})
page('library', dict(s['library'], name='Check library'))
sel = page('choice?lang=en')['sel']
page('choice', sel)
page('download', {'all': False, 'fresh': False, 'listen': True, 'space': False, 'min_free_gb': 1})
page('build', {})
s = job()
ok('library created', bool(s['library_id']))


def items():
    r = call('GET', f"/api/libraries/{s['library_id']}/items?limit=0", token=token)['results']
    return {x['media']['metadata']['title']: x for x in r}


books = items()
ok('both books are visible', set(books) == {'First check book', 'Second check book'})
ok('with the right length', [round(books[t]['media']['duration'], -1) for t in sorted(books)] == [600, 1200])
one = call('GET', f"/api/items/{books['First check book']['id']}?expanded=1", token=token)['media']['metadata']
ok('author and genres', [a['name'] for a in one['authors']] == ['Ann Author'] and one['genres'] == ['Tales', 'Short tales'], one['genres'])
lib = call('GET', f"/api/libraries/{s['library_id']}", token=token)['settings']
ok('library settings are understood', lib['metadataPrecedence'] == ['absMetadata'] and lib['markAsFinishedPercentComplete'] == 95 and lib['disableWatcher'])

item = books['First check book']['id']
play = call('POST', f'/api/items/{item}/play', {'deviceInfo': {'clientName': 'check'}, 'supportedMimeTypes': ['audio/mp4']}, token)
ok('the server names the book being played', any(x['libraryItemId'] == item for x in call('GET', '/api/sessions/open', token=token)['sessions']))
for _ in range(40):  # there is no source, so the module must notice the player and report a failed download
    if page('state')['counts']['failed'] == 1:
        break
    time.sleep(1)
ok('the module noticed the player', page('state')['counts']['failed'] == 1)
call('POST', f"/api/session/{play['id']}/close", {}, token)
users = call('GET', '/api/users', token=token)['users']
ok('progress of users is readable', isinstance(call('GET', f"/api/users/{users[0]['id']}", token=token).get('mediaProgress'), list))

page('choice', dict(sel, books_off=[1]))
s = job()
ok('an unchecked book leaves the library', set(items()) == {'Second check book'})
t = page('transfers')
ok('sharing works', t['error'] is None and t['settings']['dht'] is False, f"port {t['settings']['port']}")
css = re.findall(r'href="([^"]+\.css[^"]*)"', call('GET', '/settings/free-library'))
ok('styles load', bool(css) and bool(web.open(urllib.parse.urljoin(base, css[0])).read()))
print('All checks passed')
