"""Add-ons: a folder with an addon.py in it, kept apart from the module. The module knows nothing about what they do.

An add-on is a class Addon(module, data_folder) with title, icon and view() -> what to show, command(name, data).
Its page is described, not written: the settings page draws sections of forms, notes, buttons and lists from the description.
It may also have keeper = True (the folders of this server are the pattern for the catalog, links do not change them) and
text(number, text, folder) -> path of a text for which there is no magnet link. Remove the folder and restart
the service, and nothing of it is left. Only administrators see add-ons.
"""
import importlib.util
import logging
import os
import sys

log = logging.getLogger('addons')


class Addons:
    def addons_start(self):
        self.addons, self.addons_broken = {}, {}
        root = self.cfg.addons
        for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            path = os.path.join(root, name, 'addon.py')
            if not name.isidentifier() or not os.path.isfile(path):
                continue
            try:
                self.addon_safe(os.path.join(root, name), path)
                data = self.file(os.path.join('addons', name))
                os.makedirs(data, mode=0o700, exist_ok=True)
                spec = importlib.util.spec_from_file_location(f'addon_{name}', path, submodule_search_locations=[os.path.dirname(path)])
                code = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(code)
                self.addons[name] = code.Addon(self, data)
                log.info('add-on %s', name)
            except Exception as x:  # an add-on must never stop the module
                log.exception('add-on %s', name)
                self.addons_broken[name] = str(x)

    @staticmethod
    def addon_safe(*paths):
        """It runs with the rights of the module, so only root or the module's own user may have put it there."""
        for p in paths:
            s = os.stat(p)
            if s.st_uid not in (0, os.getuid()) or s.st_mode & 0o022:
                raise PermissionError(f'{p} can be changed by others')

    def keeper(self):
        return any(getattr(a, 'keeper', False) for a in self.addons.values())

    def addons_text(self):
        """Those that can bring a text"""
        return [a for a in self.addons.values() if hasattr(a, 'text')]

    def addons_view(self):
        out = [dict(id=n, title=n, icon='extension_off', error=e) for n, e in self.addons_broken.items()]
        for name, a in self.addons.items():
            try:
                out.append(dict(id=name, title=a.title, icon=a.icon, **a.view()))
            except Exception as x:
                log.exception('add-on %s', name)
                out.append(dict(id=name, title=a.title, icon=a.icon, error=str(x)))
        return out

    def addon_command(self, x):
        a = self.addons.get(x.get('addon'))
        if not a:
            raise self.Fail('internal')
        a.command(str(x.get('do')), x.get('data') or {})
        return self.addons_view()
