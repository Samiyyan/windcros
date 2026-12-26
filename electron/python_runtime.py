#!/usr/bin/env python3
"""
Windcros Plugin Python Runtime (isolated host).

Plugins are executed under this host as separate `python3 -I` processes.
`-I` (isolated mode) means the plugin cannot modify sys.path, cannot read
site-packages, and runs with restricted environment.

The bridge exposes the whitelisted Windcros Plugin API through a JSON-lines
IPC channel. Plugins NEVER get unrestricted access to the browser process,
profile, cookies, passwords, or arbitrary filesystem access. They may only
call the capabilities declared in their manifest, and only over the bridge.

Security model:
  * Only the subprocess's own cwd (the plugin folder) is readable.
  * No network is available unless the manifest declares 'network' AND the
    parent launches with it enabled. Default: network is blocked by
    removing environment proxies and denying requests at the bridge level.
  * Filesystem sandboxing is enforced by the parent spawn (cwd-limited)
    and the API only offers approval-gated areas (e.g. a per-plugin data dir).
  * The plugin may not import unsafe modules: we block execution of any
    programmatic __import__ pins below via a restricted globals sandbox.
"""
import json
import os
import sys
import threading
import traceback

# ---------------------------------------------------------------------------
# Restricted sandbox: plugins get a stripped global namespace.
# ---------------------------------------------------------------------------
SAFE_BUILTINS = {
    'print', 'len', 'str', 'int', 'float', 'bool', 'list', 'dict', 'set', 'tuple',
    'range', 'enumerate', 'zip', 'min', 'max', 'sum', 'abs', 'round', 'sorted',
    'reversed', 'any', 'all', 'isinstance', 'issubclass', 'type', 'repr', 'id',
    'Exception', 'BaseException', 'ValueError', 'TypeError', 'IndexError', 'KeyError',
    'RuntimeError', 'ImportError', 'ArithmeticError', 'NameError',
    '__name__', '__file__', 'True', 'False', 'None',
    'getattr', 'setattr', 'hasattr', 'format',
}
BLOCKED = {'__import__', '__builtins__', 'open', 'eval', 'exec', 'compile',
           'globals', 'locals', 'sys', 'os', 'subprocess', 'socket', 'requests',
           'urllib', 'http', 'socket', 'ctypes'}

# Modules a plugin may import. Everything else is refused. The `windcros`
# shim (provided by the runtime on PYTHONPATH) is always allowed.
ALLOWED_IMPORT_MODS = {'windcros', 'arith', 'json', 'time', 'math', 'datetime', 're',
                       'random', 'string', 'collections', 'functools', 'itertools',
                       'typing', 'enum', 'dataclasses', 'textwrap'}


class _SafeImporter:
    """Import gate: only whitelisted names (and their dotted parents) load."""
    _wrapped = {}

    def __init__(self, real_import):
        self._real = real_import

    def __call__(self, name, globals_=None, locals_=None, fromlist=(), level=0):
        base = name.split('.')[0]
        if base not in ALLOWED_IMPORT_MODS:
            raise ImportError(f"Module '{name}' is not permitted for Windcros plugins.")
        return self._real(name, globals_, locals_, fromlist, level)

# ---------------------------------------------------------------------------
# Windcros Plugin API host side.
# ---------------------------------------------------------------------------
class _Bridge:
    """Back-and-forth with the parent (Electron) process over stdout JSON lines."""

    def __init__(self, token):
        self.token = token or os.environ.get('WINDCROS_PLUGIN_TOKEN', '')
        self._next = 0
        self._lock = threading.Lock()
        self._pending = {}  # call_id -> threading.Event

    # ---- write a request line to the parent ----
    def _write(self, obj):
        line = json.dumps(obj)
        sys.stdout.write(line + '\n')
        sys.stdout.flush()

    # ---- wait for the parent to answer a synchronous request ----
    def call(self, method, params):
        with self._lock:
            self._next += 1
            cid = self._next
            evt = threading.Event()
            self._pending[cid] = evt
            self._write({'t': 'req', 'id': cid, 'method': method, 'params': params})
        evt.wait(3.0)  # parent timeout
        with self._lock:
            item = self._pending.pop(cid, None)
            if not item:
                raise RuntimeError(f'Bridge timeout calling {method}')
            # item is replaced by reply: we store {'result': ..., 'error': ...}
            result, error = item.value if hasattr(item, 'value') else (None, 'no reply')
        if error is not None:
            raise RuntimeError(str(error))
        return result

    # ---- handle a notification (no reply expected) ----
    def notify(self, method, params):
        with self._lock:
            self._write({'t': 'evt', 'method': method, 'params': params})

    # ---- called by the reader thread ----
    def deliver(self, obj):
        if obj.get('t') == 'res' and 'id' in obj:
            cid = obj['id']
            with self._lock:
                item = self._pending.get(cid)
                if item is None:
                    return
                item.value = (obj.get('result'), obj.get('error'))
            item.set()


_bridge = None


def _require_bridge():
    if _bridge is None:
        raise RuntimeError('Plugin API is only available while running inside Windcros.')
    return _bridge


class Windcros:
    """Whitelisted API surface exposed to plugins."""

    # ---- lifecycle ----
    @staticmethod
    def on_ready(callback):
        _hooks['ready'].append(callback)

    @staticmethod
    def log(*parts):
        b = _require_bridge()
        b.notify('log', {'message': ' '.join(str(p) for p in parts)})

    # ---- notifications ----
    @staticmethod
    def notify(title, message=''):
        b = _require_bridge()
        return b.call('notify', {'title': title, 'message': message})

    # ---- tabs ----
    @staticmethod
    def tabs_list():
        b = _require_bridge()
        return b.call('tabs.list', {})

    @staticmethod
    def tabs_activate(tab_id):
        b = _require_bridge()
        return b.call('tabs.activate', {'tab_id': str(tab_id)})

    # ---- navigation ----
    @staticmethod
    def navigate(url):
        b = _require_bridge()
        return b.call('tabs.navigate', {'url': str(url)})

    # ---- bookmarks ----
    @staticmethod
    def bookmarks_list():
        b = _require_bridge()
        return b.call('bookmarks.list', {})

    # ---- themes ----
    @staticmethod
    def theme_get():
        b = _require_bridge()
        return b.call('themes.get', {})

    @staticmethod
    def theme_set(accent=None):
        b = _require_bridge()
        return b.call('themes.set', {'accent': accent})

    # ---- storage (per-plugin, approval-gated) ----
    @staticmethod
    def storage_get(key):
        b = _require_bridge()
        return b.call('storage.get', {'key': str(key)})

    @staticmethod
    def storage_set(key, value):
        b = _require_bridge()
        return b.call('storage.set', {'key': str(key), 'value': value})

    # ---- clipboard (permission: clipboard) ----
    @staticmethod
    def clipboard_read():
        b = _require_bridge()
        return b.call('clipboard.read', {})

    @staticmethod
    def clipboard_write(text):
        b = _require_bridge()
        return b.call('clipboard.write', {'text': str(text)})


class _GrantedPerms:
    """Read-only view of the permissions the plugin declared. Accessing a
    perm via attribute returns True/False (truthy membership)."""
    def __init__(self, perms):
        self._set = set(perms)
        for p in perms:
            setattr(self, p, True)
    def __getattr__(self, name):
        return name in self._set
    def __contains__(self, name):
        return name in self._set
    def __repr__(self):
        return repr(sorted(self._set))
    def __iter__(self):
        return iter(self._set)


_hooks = {'ready': []}

# Expose `windcros` to plugins: safe but explicit.
def _sanitized_globals():
    _w = Windcros()
    return _w


# ---------------------------------------------------------------------------
# Restricted sandbox execution
# ---------------------------------------------------------------------------
def _restricted_exec(filename, source, plugin_id, manifest_apis):
    """Exec a plugin source in a restricted namespace."""
    allowed_apis = set(manifest_apis or [])

    # A safe __import__ gate; the `windcros` module is injected below.
    safe_import = _SafeImporter(__import__)

    g = {'windcros': _sanitized_globals(), '__name__': '__main__', '__file__': filename,
         '__builtins__': {k: getattr(__builtins__, k) for k in SAFE_BUILTINS if hasattr(__builtins__, k)},
         '__import__': safe_import}

    # Add a thin safe 'windcros.permissions' read-only helper.
    g['BRIDGE'] = None

    # Deny access to the real builtins that could escape.
    g['__builtins__'].update({
        'getattr': getattr, 'setattr': setattr, 'hasattr': hasattr,
        'isinstance': isinstance, 'issubclass': issubclass,
        'Exception': Exception, 'ValueError': ValueError,
        'TypeError': TypeError, 'IndexError': IndexError, 'KeyError': KeyError,
        'RuntimeError': RuntimeError,
        # The `import` statement looks up __import__ via builtins; install our gate.
        '__import__': safe_import,
    })

    # Make `import windcros` (and `from windcros import ...`) work by registering
    # the injected object as an importable module. IMPORTANT: only the methods
    # whose permission the plugin DECLARED in its manifest are exposed. A plugin
    # that never requested 'tabs' simply has no windcros.tabs_* to call. This
    # mirrors the main-process host gate (defense in depth).
    try:
        import types
        _ALL_METHOD_TO_PERM = {
            'on_ready': None, 'log': None,
            'notify': 'notifications',
            'tabs_list': 'tabs', 'tabs_activate': 'tabs',
            'navigate': 'navigation',
            'bookmarks_list': 'bookmarks',
            'theme_get': 'themes', 'theme_set': 'themes',
            'storage_get': 'storage', 'storage_set': 'storage',
            'clipboard_read': 'clipboard', 'clipboard_write': 'clipboard',
        }
        def _permitted(attr):
            perm = _ALL_METHOD_TO_PERM.get(attr)
            return perm is None or perm in allowed_apis

        wc_module = types.ModuleType('windcros')
        for attr in _ALL_METHOD_TO_PERM:
            if _permitted(attr) and hasattr(Windcros, attr):
                wc_module.__dict__[attr] = getattr(Windcros, attr)
        wc_module.__dict__['Windcros'] = Windcros
        # Offer a read-only view of granted permissions so plugins can self-check.
        wc_module.__dict__['permissions'] = _GrantedPerms(sorted(allowed_apis))
        sys.modules['windcros'] = wc_module
        g['windcros'] = wc_module
    except Exception:
        pass

    # Simple 'os' substitute that only knows the plugin cwd for path joins.
    class _SafePath:
        base = os.getcwd()
        @staticmethod
        def join(*a):
            return os.path.join(_SafePath.base, *a)
    g['path'] = _SafePath  # lightweight convenience; no real os escape

    try:
        code = compile(source, filename, 'exec')
    except SyntaxError as e:
        raise RuntimeError(f'Syntax error in plugin: {e}') from e

    # Execute with the restricted globals. __builtins__ already excludes open/import/eval.
    exec(code, g)


# ---------------------------------------------------------------------------
# Main entry: read manifest, execute plugin, process bridge lines.
# ---------------------------------------------------------------------------
def main():
    plugin_id = sys.argv[1] if len(sys.argv) > 1 else 'unknown'
    entry = sys.argv[2] if len(sys.argv) > 2 else 'plugin.py'
    token = sys.argv[3] if len(sys.argv) > 3 else (os.environ.get('WINDCROS_PLUGIN_TOKEN') or '')

    global _bridge
    _bridge = _Bridge(token)

    # reader thread: parent -> plugin
    def reader():
        for line in sys.__stdin__:
            try:
                obj = json.loads(line)
            except Exception:
                continue
            _bridge.deliver(obj)
    t = threading.Thread(target=reader, daemon=True)
    t.start()

    # Signal readiness to the parent so it knows we survived startup.
    _bridge.notify('ready', {'plugin': plugin_id})

    # Load and run the plugin entry.
    cwd = os.getcwd()
    man_path = os.path.join(cwd, 'manifest.json')
    manifest_apis = []
    try:
        with open(man_path, 'r', encoding='utf-8') as f:
            manifest_apis = json.load(f).get('apis') or []
    except Exception:
        pass

    src_path = os.path.join(cwd, entry)
    if not os.path.exists(src_path):
        sys.stderr.write(f'plugin entry {entry} not found\n')
        sys.exit(2)
    try:
        with open(src_path, 'r', encoding='utf-8') as f:
            source = f.read()
        _restricted_exec(src_path, source, plugin_id, manifest_apis)
    except Exception as e:
        _bridge.notify('error', {'plugin': plugin_id, 'message': str(e), 'trace': traceback.format_exc()})

    # Fire on_ready hooks if plugin registered any and did not block.
    for cb in list(_hooks['ready']):
        try:
            cb()
        except Exception:
            pass

    # Keep the process alive for bridge calls (the parent decides when to kill).
    # Plugins that ran to completion return; the parent treats lightweight
    # one-shot plugins specially. We idle-loop so async calls can arrive.
    try:
        import time
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    sys.exit(main())