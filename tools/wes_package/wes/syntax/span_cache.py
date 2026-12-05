"""Cache successful Neovim highlight responses without starting Neovim on hits."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class SpanCache:
    def __init__(self, env):
        self.directory = Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "wes" / "highlight-v1"
        self.context = [
            os.getcwd(),
            {key: value for key, value in env.items()
             if key.startswith(("XDG_", "VIM")) or key in ("HOME", "NVIM_APPNAME", "WES_DOTFILES")},
        ]
        self.executable = shutil.which("nvim", path=env.get("PATH", os.defpath))
        self._stamps = {}
        self._config_paths = {}
        self._fingerprints = {}

    def entry(self, request):
        if not self.executable:
            return None
        # An explicit language takes precedence over the filename in the Lua bridge.
        inputs = {key: value for key, value in request.items()
                  if key != "filename" or "language" not in request}
        return self.directory / f"{_digest([self.context, inputs])}.json"

    def _stamp(self, filename):
        if filename not in self._stamps:
            try:
                stat = os.stat(filename)
                stamp = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            except FileNotFoundError:
                stamp = None
            self._stamps[filename] = stamp
        return self._stamps[filename]

    def _config_files(self, config):
        if config not in self._config_paths:
            root = Path(config)
            paths = [str(root / name) for name in ("init.lua", "init.vim", "lazy-lock.json")]
            for name in ("lua", "plugin", "after/plugin"):
                directory = root / name
                paths.append(str(directory))
                for base, dirs, files in os.walk(directory):
                    paths.extend(os.path.join(base, name) for name in dirs)
                    paths.extend(os.path.join(base, name) for name in files if name.endswith((".lua", ".vim")))
            self._config_paths[config] = paths
        return self._config_paths[config]

    def _fingerprint(self, dependencies):
        key = _digest(dependencies)
        if key not in self._fingerprints:
            self._fingerprints[key] = self._dependency_fingerprint(dependencies)
        return self._fingerprints[key]

    def _dependency_fingerprint(self, dependencies):
        paths = {self.executable, str(Path(__file__).with_name("neovim_highlight.lua"))}
        paths.update(dependencies["files"])
        languages = set(dependencies["languages"])
        for file in dependencies["files"]:
            query_dir = Path(file).parent
            if query_dir.parent.name == "queries":
                languages.add(query_dir.name)
        for config in dependencies["config"]:
            paths.update(self._config_files(config))
        for runtime in dependencies["runtime"]:
            paths.update((runtime, os.path.join(runtime, "parser"), os.path.join(runtime, "queries")))
            paths.update(os.path.join(runtime, "queries", lang) for lang in languages)
        return _digest([(path, self._stamp(path)) for path in sorted(paths)])

    def read(self, entry):
        try:
            record = json.loads(entry.read_bytes())
            if record["fingerprint"] == self._fingerprint(record["dependencies"]):
                response = record["response"]
                if isinstance(response["spans"], list):
                    return response
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def write(self, entry, response, dependencies):
        temporary = None
        try:
            record = {"fingerprint": self._fingerprint(dependencies), "dependencies": dependencies, "response": response}
            entry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=entry.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(record, stream, separators=(",", ":"))
            temporary.replace(entry)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
