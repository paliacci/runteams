"""Publish complete JSON records atomically on the destination filesystem."""
from functools import lru_cache
import json
import os
import stat
from pathlib import Path
import uuid

from runteams_core.foundation.regular_files import storage_path


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class _MarkerChanged(ValueError):
    pass


def _read_marker(path, stamp, limit):
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or _stamp(info) != stamp:
            raise _MarkerChanged('本机身份文件已改变。')
        data = stream.read(limit + 1)
        if len(data) != info.st_size or _stamp(os.fstat(stream.fileno())) != stamp:
            raise _MarkerChanged('本机身份文件已改变。')
        return data


_cached_marker = lru_cache(maxsize=64)(_read_marker)


def read_identity_bytes(path, limit):
    """Read a small identity record, observing replacements and in-place changes."""
    for attempt in range(2):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError('本机身份文件无效。')
        # Windows ctime can be creation time. Bypass reuse on coarse timestamps too.
        reusable = os.name == 'posix' and info.st_ctime_ns % 1_000_000_000 != 0
        reader = _cached_marker if reusable else _read_marker
        try:
            return reader(path, _stamp(info), limit)
        except _MarkerChanged:
            if attempt:
                raise


def move(temporary, destination, *, replace=False):
    """Publish a staged file or directory by same-volume rename."""
    if os.name == 'nt':
        import ctypes
        import time
        from ctypes import wintypes

        rename = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
        rename.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        rename.restype = wintypes.BOOL
        # Same-directory rename. Without REPLACE_EXISTING a competing first
        # writer wins, and WRITE_THROUGH requests the on-disk move before return.
        flags = 0x8 | (0x1 if replace else 0)
        # A reader or scanner can briefly hold the existing record without
        # delete sharing. Only retry the same staged rename, never its producer.
        for delay in (0, .025, .05, .1, .2, .4):
            if delay:
                time.sleep(delay)
            if rename(str(temporary), str(destination), flags):
                return
            error = ctypes.get_last_error()
            if not replace or error not in (5, 32, 33):
                break
        raise ctypes.WinError(error)
    else:
        if replace:
            os.replace(temporary, destination)
        else:
            os.rename(temporary, destination)
        sync_directory(destination.parent)


def sync_directory(path):
    """Flush POSIX directory entries. Windows publication uses write-through moves."""
    if os.name != 'nt':
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _publish(temporary, destination, replace):
    if replace or os.name == 'nt':
        move(temporary, destination, replace=replace)
    else:
        # POSIX rename could overwrite a competing writer's immutable record.
        os.link(temporary, destination)
        sync_directory(destination.parent)


def publish_json(path, value, *, replace=False):
    destination = storage_path(path)
    temporary = destination.with_name('.pending-' + uuid.uuid4().hex)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        _publish(temporary, destination, replace)
    finally:
        temporary.unlink(missing_ok=True)
