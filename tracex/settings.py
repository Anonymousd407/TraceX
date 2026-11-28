"""Private per-user configuration. Environment overrides never enter the file."""
import contextlib
import fcntl
import json
import os
import stat
import tempfile
from contextvars import ContextVar
from pathlib import Path


overrides = ContextVar("provider_settings", default={})


def store_path():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tracex" / "access.json"


def private(info, check):
    if not check(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("TraceX credential store must be owned by this user with directory mode 0700 and file mode 0600.")


def load():
    path = store_path()
    try:
        private(path.parent.lstat(), stat.S_ISDIR)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(fd)
        private(info, stat.S_ISREG)
        if info.st_size > 131072:
            raise ValueError("Credential store exceeds the file size limit.")
        try:
            values = json.load(stream)
        except (UnicodeError, ValueError):
            raise ValueError("Invalid credential store.") from None
    if not isinstance(values, dict) or not all(isinstance(v, str) for v in values.values()):
        raise ValueError("Invalid credential store.")
    return values


def setting(key, default=None):
    if key in overrides.get():
        return overrides.get()[key]
    if os.environ.get(key):
        return os.environ[key]
    try:
        return load().get(key, default)
    except (ValueError, OSError):
        return default  # An unreadable store must not prevent independent public operations.


def store(values):
    path = store_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(path.parent.lstat(), stat.S_ISDIR)
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path.with_suffix(".lock"), flags, 0o600), "r+") as lock:
        private(os.fstat(lock.fileno()), stat.S_ISREG)
        fcntl.flock(lock, fcntl.LOCK_EX)
        merged = {**load(), **values}
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as stream:
            tmp = Path(stream.name)
            try:
                json.dump(merged, stream)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def use_settings(values):
    marker = overrides.set(values)
    try:
        yield
    finally:
        overrides.reset(marker)
