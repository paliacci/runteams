"""Atomic device source revisions. Original imports remain immutable.

Only the head is mutable. Unpublished snapshots left by a killed writer are
invisible; retries use the original operation identity and exact input.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

from runteams_core.foundation import file_locks
from runteams_core.authoring.creator_contracts import canonical, digest, source_files, strict_json, tree
from runteams_core.authoring.source.creator_local_source import _read
from runteams_core.foundation import durable_files
from runteams_core.authoring.source.creator_source_archive import display_files, inspect, pack

REV = re.compile(r'r-[a-f0-9]{64}')


class SourceConflict(ValueError):
    pass


class SourceRevisionChanged(SourceConflict):
    """A new operation was based on an older source revision."""


def _operation_revision(operation_key):
    if not isinstance(operation_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', operation_key):
        raise ValueError('源码保存标识无效。')
    return 'r-' + hashlib.sha256(operation_key.encode()).hexdigest()


class Revisions:
    def __init__(self, store, identity, *, display_only=False):
        self.store, self.identity = store, identity
        self.original = store.describe(identity, verify=not display_only)
        self.root = store._directory(identity)

    @contextmanager
    def locked(self):
        self.store.check_scope()
        fd = file_locks.acquire(self.root / '.edit-lock')
        try:
            self.store.check_scope()
            yield
            self.store.check_scope()
        finally:
            os.close(fd)

    def _head(self):
        return self._read_head(self.root, self.identity)

    @staticmethod
    def _read_head(root, identity):
        try:
            head = strict_json(_read(root / 'head.json', 1024))
        except FileNotFoundError:
            return identity
        if not isinstance(head, dict) or set(head) != {'revision'} or not REV.fullmatch(str(head['revision'])):
            raise ValueError('源码修订记录无效。')
        return head['revision']

    @staticmethod
    def _head_stamp(path):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024:
            raise ValueError('源码修订记录无效。')
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    @classmethod
    @lru_cache(maxsize=256)
    def _display_head(cls, root, identity, stamp):
        revision = cls._read_head(root, identity)
        # Only memoize a revision read from a stable head. A concurrent save
        # is handled by the normal reader and leaves no entry under this stamp.
        if stamp != cls._head_stamp(root / 'head.json'):
            raise SourceConflict('源码修订记录已变化。')
        return revision

    @classmethod
    def display_fingerprint(cls, store, identity):
        """Detect a different head or replaced display inputs, including a library restore."""
        root = store._directory(identity)
        if os.name == 'posix':
            try:
                stamp = cls._head_stamp(root / 'head.json')
            except FileNotFoundError:
                head = identity
            else:
                try:
                    head = cls._display_head(root, identity, stamp)
                except (FileNotFoundError, SourceConflict):
                    head = cls._read_head(root, identity)
        else:
            # Windows ctime does not track in-place metadata changes.
            head = cls._read_head(root, identity)
        paths = [root / 'draft.json']
        directory = root
        if head != identity:
            directory = root / 'revisions' / head
            if directory.parent.is_symlink() or directory.is_symlink():
                raise ValueError('源码修订目录无效。')
            # Opening an edited project also verifies its original archive.
            paths.extend((root / 'source.zip', directory / 'revision.json'))
        paths.append(directory / 'source.zip')
        stamps = []
        for path in paths:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('本机源码文件无效。')
            stamps.append((info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns, info.st_mtime_ns))
        return head, tuple(stamps)

    def _revision_metadata(self, revision):
        if not isinstance(revision, str) or not REV.fullmatch(revision):
            raise ValueError('源码修订无效。')
        directory = self.root / 'revisions' / revision
        if directory.parent.is_symlink() or directory.is_symlink():
            raise ValueError('源码修订目录无效。')
        meta = strict_json(_read(directory / 'revision.json', 1024 * 1024))
        if (not isinstance(meta, dict) or set(meta) != {'revision','parent','request_sha256','source','archive_sha256','created_at'} or
                meta.get('revision') != revision or not isinstance(meta.get('source'), dict) or
                not isinstance(meta.get('parent'), str) or
                meta['parent'] != self.identity and not REV.fullmatch(meta['parent']) or
                any(not isinstance(meta.get(k), str) or not re.fullmatch('[a-f0-9]{64}',meta[k])
                    for k in ('request_sha256','archive_sha256')) or not isinstance(meta.get('created_at'),str)):
            raise ValueError('源码修订记录无效。')
        datetime.fromisoformat(meta['created_at'])
        return directory, meta

    def _revision(self, revision):
        directory, meta = self._revision_metadata(revision)
        raw = _read(directory / 'source.zip', 33 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != meta.get('archive_sha256'):
            raise ValueError('源码修订校验失败，原版本已保留。')
        files = inspect(raw)
        if tree(files) != meta['source']:
            raise ValueError('源码修订内容已变化。')
        return meta, files

    def _files(self, revision):
        return self.store.files(self.identity) if revision == self.identity else self._revision(revision)[1]

    def current(self):
        with self.locked():
            revision = self._head()
            files = self._files(revision)
            return {'revision': revision, 'source': tree(files), 'original_revision': self.identity}

    def files(self):
        with self.locked():
            return self._files(self._head())

    @contextmanager
    def current_snapshot(self, *, display_only=False):
        if not display_only:
            with self.locked():
                head = self._head()
                files = self._files(head)
            yield head, files
            return
        # A writer publishes the immutable revision before atomically replacing
        # the head. The roster can read the captured head while a save runs.
        self.store.check_scope()
        head = self._head()
        directory, meta = (self.root, self.original) if head == self.identity else self._revision_metadata(head)
        with display_files(directory / 'source.zip', meta['source']) as files:
            yield head, files
        self.store.check_scope()

    def files_at(self, revision):
        with self.locked():
            if revision != self.identity and revision not in [m['revision'] for m in self._history()]:
                raise SourceConflict('源码基线已变化，请核对最新源码。')
            return self._files(revision)

    def export(self, expected):
        """Capture only the selected saved head; work and journals are siblings."""
        with self.locked():
            if expected != self._head():
                raise SourceConflict('源码已有更新，请刷新后再导出。')
            files = self._files(expected)
            raw = pack(files)
            inspect(raw)
            self.store.check_scope()
            return raw

    def _history(self):
        revision, result, seen = self._head(), [], set()
        while revision != self.identity:
            if revision in seen:
                raise ValueError('源码修订链无效。')
            seen.add(revision)
            meta, _ = self._revision(revision)
            result.append(meta)
            revision = meta['parent']
        return result

    def history(self):
        with self.locked():
            return {'items': [{k: m[k] for k in ('revision', 'parent', 'created_at', 'source')} for m in self._history()],
                    'original_revision': self.identity, 'revision': self._head()}

    def receipt(self, operation_key):
        revision = _operation_revision(operation_key)
        with self.locked():
            previous = next((m for m in self._history() if m['revision'] == revision), None)
            return {'state': 'confirmed', 'result': {'revision': revision, 'source': previous['source'],
                    'original_revision': self.identity}} if previous else {'state': 'unknown'}

    def operation_files(self, operation_key):
        """Read an operation's exact bytes, including a staged write awaiting its head."""
        revision = _operation_revision(operation_key)
        with self.locked():
            directory = self.root / 'revisions' / revision
            if directory.exists() or directory.is_symlink():
                return self._revision(revision)[1]
            return None

    def commit(self, files, base, operation_key, *, knowledge_stage=None, restoring=False):
        files = source_files(files)
        revision = _operation_revision(operation_key)
        source = tree(files)
        request_hash = digest({'base': base, 'source': source})
        with self.locked():
            for previous in self._history():
                if previous['revision'] == revision:
                    if previous['request_sha256'] != request_hash:
                        raise SourceConflict('这次保存的内容已变化，请保留编辑后重新核对。')
                    return {'revision': revision, 'source': previous['source'], 'original_revision': self.identity}
            if base != self._head():
                raise SourceRevisionChanged('源码已在其他位置更新。当前编辑已保留，请先核对最新源码。')
            if not restoring:
                from runteams_core.authoring.source.employee_starters import validate_edit
                validate_edit(self._files(base), files)
            from runteams_core.employees.employee_avatars import validate_sources
            validate_sources(files)
            from runteams_core.assets import workspace_background
            workspace_background.validate_sources(files)
            from runteams_core.authoring.source.knowledge_packages import require, location, install_tree
            if knowledge_stage:
                from runteams_core.assets.knowledge_archive import index
                install_tree(knowledge_stage, location(self.root, index(files)))
            require(self.root, files)
            revisions = self.root / 'revisions'
            if revisions.is_symlink():
                raise ValueError('源码修订目录无效。')
            revisions.mkdir(mode=0o700, exist_ok=True)
            destination = revisions / revision
            if destination.exists() or destination.is_symlink():
                previous, _ = self._revision(revision)
                if previous.get('request_sha256') != request_hash:
                    raise SourceConflict('这次保存的内容已变化，请重新核对。')
            else:
                raw = pack(files)
                inspect(raw)  # Include file/directory collision checks before publication.
                meta = {'revision': revision, 'parent': base, 'request_sha256': request_hash,
                        'source': source, 'archive_sha256': hashlib.sha256(raw).hexdigest(),
                        'created_at': datetime.now(timezone.utc).isoformat()}
                stage = Path(tempfile.mkdtemp(prefix='.revision-', dir=self.root))
                try:
                    for name, body in [('source.zip', raw), ('revision.json', canonical(meta))]:
                        with (stage / name).open('xb') as stream:
                            os.chmod(stream.name, 0o600)
                            stream.write(body); stream.flush(); os.fsync(stream.fileno())
                    durable_files.sync_directory(stage)
                    self.store.check_scope()
                    durable_files.move(stage, destination)
                finally:
                    if stage.exists():
                        shutil.rmtree(stage)
            fd, name = tempfile.mkstemp(prefix='.head-', dir=self.root)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(canonical({'revision': revision})); stream.flush(); os.fsync(stream.fileno())
                self.store.check_scope()
                durable_files.move(name, self.root / 'head.json', replace=True)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        self.store.index_saved_project(self.identity)
        return {'revision': revision, 'source': source, 'original_revision': self.identity}

    def snapshot(self, destination):
        """Copy only committed reachable revisions, under the same writer lock."""
        with self.locked():
            from runteams_core.authoring.source.knowledge_packages import backup_knowledge
            backup_knowledge(self.root, Path(destination), self.store.files(self.identity))
            history = self._history()
            for meta in history:
                revision = meta['revision']
                _, files = self._revision(revision)
                backup_knowledge(self.root, Path(destination), files)
                target = Path(destination) / 'revisions' / revision
                target.mkdir(mode=0o700, parents=True)
                for name in ('revision.json', 'source.zip'):
                    raw = _read(self.root / 'revisions' / revision / name, 33 * 1024 * 1024)
                    with (target / name).open('xb') as stream:
                        os.chmod(stream.name, 0o600)
                        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            if history:
                target = Path(destination) / 'head.json'
                target.write_bytes(canonical({'revision': self._head()})); target.chmod(0o600)
            from runteams_core.assets.source_links import LINK
            from runteams_core.assets.source_links import links
            if (self.root/LINK).exists():
                value={'schema':'runteams.employee-links/v1','source_id':self.identity,'employees':links(self.store,self.identity)}
                with (Path(destination)/LINK).open('xb') as stream:
                    os.chmod(stream.name,0o600);stream.write(canonical(value));stream.flush();os.fsync(stream.fileno())
            from runteams_core.authoring.creator_local_authoring import snapshot_work
            snapshot_work(self, destination)
