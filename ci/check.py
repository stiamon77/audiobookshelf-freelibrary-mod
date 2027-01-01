#!/usr/bin/env python3
"""End-to-end check on a machine with a fresh Audiobookshelf and the module installed.

It walks through what an administrator does and fails if Audiobookshelf changed in a way
the module does not understand. A build is published only after this check has passed.

  check.py URL CATALOG FOLDER       e.g. check.py http://127.0.0.1:13378/audiobookshelf check.sqlite /audiobooks/check
  check.py URL removed              after the module was removed
  check.py URL again                after it was installed again
  check.py URL wiped FOLDER         after it was removed with everything
"""
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

base, catalog, folder = sys.argv[1].rstrip('/'), sys.argv[2], sys.argv[-1]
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
        b = s['base'] or {}
        assert b.get('state') in (None, 'run'), b
        if not b and not (s['job'] or {}).get('stage'):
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
if catalog == 'removed':
    listener = call('POST', '/login', {'username': 'listener', 'password': PASSWORD})['user']
    ok('nobody is left with hidden books', listener['permissions']['accessAllTags'] and not listener['itemTagsSelected'], listener['itemTagsSelected'])
    root = call('POST', '/login', {'username': 'root', 'password': PASSWORD})['user']['accessToken']
    tags = call('GET', '/api/tags', token=root)['tags']
    ok('and no hidden tags', not any(t.startswith(('Hidden', 'Скрыто')) for t in tags), tags)
    keys = [k['name'] for k in call('GET', '/api/api-keys', token=root)['apiKeys']]
    ok('and no API keys of the module', not any(k.startswith('Free Library') for k in keys), keys)
    sys.exit()
if catalog == 'wiped':
    ok('no library of the module', not any(x['name'] == 'Check library' for x in call('GET', '/api/libraries', token=token)['libraries']))
    ok('no user of the module', not any(u['username'] == 'free-library' for u in call('GET', '/api/users', token=token)['users']))
    ok('no API keys', not call('GET', '/api/api-keys', token=token)['apiKeys'])
    ok('no folder', not os.path.exists(folder))
    sys.exit()
call('POST', '/internal-api/login', {'username': 'root', 'password': PASSWORD})
ok('signed in through the web client', any(c.name == 'access_token' for c in jar))

for lang, title in (('ru', 'Семь шагов'), ('en-us', 'Seven steps')):
    call('PATCH', '/api/settings', {'language': lang}, token)
    for c in list(jar):
        if c.name == 'language':
            jar.clear(c.domain, c.path, c.name)
    html = call('GET', '/settings/free-library')
    ok(f'the settings page opens, language {lang}', title in html)
ok('it is in the settings menu', 'settings/free-library' in call('GET', '/settings/general'))

if catalog == 'again':  # installed again after a removal: a new key, the library is still there
    page('key', {})
    s = page('state')
    ok('the library is remembered', bool(s['library_id']) and s['has_key'])
    sys.exit()
s = page('state')
ok('the module supports this version', s['supported'])
page('key', {})
page('upload?name=check.sqlite', raw=open(catalog, 'rb').read())
s = job()
ok('catalog accepted', s['catalog']['voices'] == 2)
ok('a folder with files is refused', call('POST', '/internal-api/free-library/folder', {'path': '/etc'})['error'] in ('folder_not_empty', 'folder_not_writable', 'folder_inside'))  # the last one in a container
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
for _ in range(40):  # nobody shares this book: the module notices the player and looks for somebody
    if page('my/item?id=' + item)['state'] == 'loading':
        break
    time.sleep(1)
ok('the module noticed the player', page('my/item?id=' + item)['state'] == 'loading', page('my/item?id=' + item))
call('POST', f"/api/session/{play['id']}/close", {}, token)
page('my/cancel', {'items': [item]})
for _ in range(20):
    if page('my/item?id=' + item)['state'] == 'stub':
        break
    time.sleep(1)
users = call('GET', '/api/users', token=token)['users']
ok('progress of users is readable', isinstance(call('GET', f"/api/users/{users[0]['id']}", token=token).get('mediaProgress'), list))

# ratings and stop lists
info = page(f'my/item?id={item}&lang=en')
ok('the block on the book page', info['state'] == 'stub' and [x['kind'] for x in info['hide']] == ['book', 'author', 'genre', 'genre'], info)
ok('the owner may download and delete files', info['can_download'] and info['can_remove'] and info['size'] >= 0, info)
ok('nothing to delete yet', page('my/remove', {'items': [item]}) == {'done': 0, 'playing': 0})
ok('recordings of the book', [v['item'] for v in page('my/voices?item=' + item)] == [item])
page('my/rate', {'item': item, 'kind': 'book', 'value': 8})
call('POST', '/api/users', {'username': 'listener', 'password': PASSWORD, 'type': 'user', 'isActive': True}, token)
listener = call('POST', '/login', {'username': 'listener', 'password': PASSWORD})['user']['accessToken']


def settled():
    time.sleep(1)
    for _ in range(60):
        if not page('my/stops')['busy']:
            return time.sleep(.5)
        time.sleep(.5)
    sys.exit('FAIL stop lists were not applied')


settled()
text = call('GET', f'/api/items/{item}', token=token)['media']['metadata']['description']
ok('the average is in the description', '8.0' in text or '8,0' in text, text)
ok('icons and ratings for the cards', page('my/cards', {'items': [item, 'none']}) == {item: {'book': 1, 'voices': 1, 'main': [False, False], 'rating': [None, 8.0, None], 'audio': False, 'sound': 'away', 'text': 'away', 'size': info['size'], 'narrators': [], 'genres': [[2, 'Short tales'], [1, 'Tales']], 'wish': False}}, page('my/cards', {'items': [item]}))


# this check is the other server: it shares what ci/make_catalog.py has made. The module is told its address, see release.yml
import libtorrent as lt  # noqa: E402

seeds = lt.session({'listen_interfaces': '127.0.0.1:18098', 'out_enc_policy': 0, 'in_enc_policy': 0, 'allowed_enc_level': 2, 'prefer_rc4': True, 'enable_dht': False,
                    'enable_lsd': False, 'enable_upnp': False, 'enable_natpmp': False, 'allow_multiple_connections_per_ip': True})
for n in (2, 3):
    p = lt.add_torrent_params()
    p.ti, p.save_path = lt.torrent_info(f'{catalog}.seed/{n}.torrent'), catalog + '.seed'
    seeds.add_torrent(p)
second = books['Second check book']['id']
page('my/download', {'items': [second]})
for _ in range(90):
    if page('my/item?id=' + second)['state'] == 'audio':
        break
    time.sleep(1)
media = call('GET', f'/api/items/{second}?expanded=1', token=token)['media']
ok('a book is downloaded by its link', page('my/item?id=' + second)['state'] == 'audio' and [f['metadata']['filename'] for f in media['audioFiles']] == ['001.m4b'], [f['metadata']['filename'] for f in media['audioFiles']])
page('my/text', {'item': item, 'do': 'load'})
for _ in range(60):
    found = page('my/item?id=' + item)['text']
    if found['state'] not in ('queued', 'loading'):
        break
    time.sleep(1)
ok('the text of a book is downloaded', found['state'] == 'here' and found['cards'] == [{'item': item, 'state': 'here', 'format': 'epub'}], found)
media = call('GET', f'/api/items/{item}?expanded=1', token=token)['media']
ok('and Audiobookshelf opens it beside the recording', (media['ebookFile'] or {}).get('ebookFormat') == 'epub' and len(media['audioFiles']) == 1, media['ebookFile'])
page('my/text', {'item': item, 'do': 'remove'})
media = call('GET', f'/api/items/{item}?expanded=1', token=token)['media']
ok('and forgets it when it is deleted', not media['ebookFile'] and len(media['audioFiles']) == 1, media['ebookFile'])
ok('the average of an author', page('my/authors').get('Ann Author') == [None, 8.0], page('my/authors'))
# the lists of the web client, which go through the module to show a book once
lists = lambda path: page('my/page', {'path': path})  # noqa: E731
shelf = f"/api/libraries/{s['library_id']}"
x = lists(shelf + '/items?limit=1&page=1&minified=1&sort=media.metadata.title')
ok('a page of the shelf', x['total'] == 2 and [i['media']['metadata']['title'] for i in x['results']] == ['Second check book'], x)
ok('a shelf by ratings', [i['id'] for i in lists(shelf + '/items?limit=0&minified=1&sort=freeLibrary.book&desc=1')['results']][0] == item)
x = lists(shelf + '/authors?limit=5&page=0&sort=name')['results']
ok('the authors', [(a['name'], a['numBooks']) for a in x] == [('Ann Author', 2)], x)
ok('the page of an author', len(lists(f"/api/authors/{x[0]['id']}?include=items,series")['libraryItems']) == 2)
x = lists(shelf + '/personalized?include=rssfeed,share')
ok('the home page', [len(r['entities']) for r in x if r['id'] == 'recently-added'] == [2] and [r['entities'][0]['numBooks'] for r in x if r['type'] == 'authors'] == [2], [r['id'] for r in x])
ok('search', [r['libraryItem']['id'] for r in lists(shelf + '/search?q=First')['book']] == [item])
x = lists(shelf + '/series?limit=5&page=0&sort=name')['results']
ok('a series inside another one', [(a['name'], len(a['books']), a['subseries']) for a in x] == [('Outer check series', 1, 1)], x)
x = page('my/series', {'library': s['library_id'], 'id': x[0]['id']})['tree']
ok('the page of a series', x['count'] == 1 and [(a['name'], len(a['items'])) for a in x['series']] == [('Inner check series', 1)], x)
ok('nothing to add from outside of the library', page('my/uploaded', {'library': s['library_id'], 'books': [{'folder': '../../etc', 'title': 'x'}]}) == {'done': False, 'items': []})
page('my/main', {'item': item, 'mine': True, 'common': True})
ok('the main recording', page('my/voices?item=' + item)[0]['main'] == [True, True])
page('my/main', {'item': item, 'mine': False, 'common': False})
note = page('my/version')
ok('the version line', note['version'] == page('state')['module']['version'] and note['servers'], note)
ok('what the menu may offer', [page('my/active')[k] for k in ('stops', 'can_download', 'can_remove')] == [True] * 3)
visible = lambda t: len(call('GET', f"/api/libraries/{s['library_id']}/items?limit=0", token=t)['results'])  # noqa: E731
page('my/stop', {'kind': 'book', 'id': 1, 'on': True, 'common': True})
page('my/stop', {'kind': 'genre', 'id': 3, 'on': True, 'common': False})
settled()
ok('the common list hides from listeners, the own one from the owner', (visible(listener), visible(token)) == (1, 1))
ok('the module still sees everything', page('state')['counts']['n'] == 2)
page('my/stop', {'kind': 'book', 'id': 1, 'on': False, 'common': True})
page('my/stop', {'kind': 'genre', 'id': 3, 'on': False, 'common': False})
settled()
page('my/hide', {'items': [item], 'kinds': ['genre:2'], 'common': [False]})
settled()
ok('the form puts a genre on the list', [(x['kind'], x['id']) for x in page('my/stops')['mine']] == [('genre', 2)] and visible(token) == 1, page('my/stops')['mine'])
page('my/stop', {'kind': 'genre', 'id': 2, 'on': False, 'common': False})
settled()
ok('and everything comes back', (visible(listener), visible(token)) == (2, 2))
page('my/stop', {'kind': 'author', 'id': 1, 'on': True, 'common': True})  # left on: removing the module must undo it
settled()
ok('the stop list page opens', 'Stop list' in call('GET', '/account/free-library'))

page('choice', dict(sel, books_off=[1]))
s = job()
ok('an unchecked book leaves the library', set(items()) == {'Second check book'})
t = page('transfers')
ok('sharing works', t['error'] is None and t['settings']['dht'] is False, f"port {t['settings']['port']}")
css = re.findall(r'href="([^"]+\.css[^"]*)"', call('GET', '/settings/free-library'))
ok('styles load', bool(css) and bool(web.open(urllib.parse.urljoin(base, css[0])).read()))
page('choice', sel)
job()

# the phone app has a token instead of cookies
def app(path):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(base + '/internal-api/free-library/' + path, headers={'Authorization': 'Bearer ' + token})) as r:
            return json.load(r)
    except urllib.error.HTTPError as x:
        return {'ok': False, 'status': x.code}


ok('the phone app is answered', app('my/active').get('data', {}).get('library_id') == s['library_id'])
ok('and gets no settings', not app('state')['ok'], app('state'))

# a book of one's own, sent through the usual form
media = call('GET', f"/api/items/{items()['Second check book']['id']}?expanded=1", token=token)
track = web.open(urllib.request.Request(f"{base}/api/items/{media['id']}/file/{media['media']['audioFiles'][0]['ino']}/download", headers={'Authorization': 'Bearer ' + token})).read()
place = call('GET', '/api/libraries/' + s['library_id'], token=token)['folders'][0]['id']
line = 'freelibcheck'
parts = ''.join(f'--{line}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in (('title', 'My own book'), ('author', 'Own Author'), ('library', s['library_id']), ('folder', place)))
body = parts.encode() + f'--{line}\r\nContent-Disposition: form-data; name="0"; filename="1.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n'.encode() + track + f'\r\n--{line}--\r\n'.encode()
web.open(urllib.request.Request(base + '/api/upload', body, {'Authorization': 'Bearer ' + token, 'Content-Type': 'multipart/form-data; boundary=' + line})).read()
mine = page('my/uploaded', {'library': s['library_id'], 'books': [{'folder': 'Own Author/My own book', 'title': 'My own book', 'author': 'Own Author'}]})
own = mine['items'][0]['item'] if mine['items'] else None
info = own and page('my/item?id=' + own)
ok('a book of one\'s own can be rated and hidden, its files are left alone', info and info['state'] == 'own' and info['book'] and info['hide'] and not info['can_download'] and not info['can_remove'], (mine, info))
ok('and its rating is kept', page('my/rate', {'item': own, 'kind': 'book', 'value': 8})['book']['mine'] == 8)
call('DELETE', f'/api/items/{own}?hard=1', token=token)
print('All checks passed')
