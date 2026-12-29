#!/usr/bin/env python3
"""What has to be built now?  Prints lines for GITHUB_OUTPUT.

  publish.py plan OLD_DIR    OLD_DIR holds the manifest of the latest release, if there is one
"""
import json
import os
import pathlib
import re
import sys
import urllib.request

KEEP = 3  # how many Audiobookshelf versions one release serves
FIRST = '3.0.1'

here = pathlib.Path(__file__).resolve().parent.parent
module = (here / 'VERSION').read_text().strip()
key = lambda v: [int(x) for x in v.split('.')]  # noqa: E731


def server_versions():
    """Versions of the deb package, which is what the module is installed over."""
    url = 'https://raw.githubusercontent.com/advplyr/audiobookshelf-ppa/master/Packages'
    text = urllib.request.urlopen(url, timeout=60).read().decode()
    found = {v for v in re.findall(r'^Package: audiobookshelf\nVersion: (\d+\.\d+\.\d+)$', text, re.M)}
    if not found:
        sys.exit('The package list has changed: no versions found')
    return sorted((v for v in found if key(v) >= key(FIRST)), key=key)[-KEEP:]


old_file = pathlib.Path(sys.argv[2]) / 'manifest.json'
old = json.loads(old_file.read_text()) if old_file.exists() else {'module': None, 'clients': {}}
want = [os.environ['ONLY']] if os.environ.get('ONLY') else server_versions()
same = old['module'] == module
new = [v for v in want if not (same and v in old['clients'])]
print('module=' + module)
print('servers=' + ' '.join(want))
print('new=' + json.dumps(new))
print('build=' + ('true' if new else 'false'))
print('reuse=' + ('true' if same else 'false'))
print('tag=' + (f'v{module}' if not same else f'v{module}-abs{want[-1]}'))
