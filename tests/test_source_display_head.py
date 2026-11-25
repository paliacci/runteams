"""Display caches follow the exact revision head and the files a restore can replace."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from runteams_core.authoring.source.creator_source_revisions import Revisions


@unittest.skipUnless(os.name == 'posix', 'POSIX file change times')
class DisplayHeadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = Mock()
        self.store._directory.return_value = self.root
        self.head = self.root / 'head.json'
        self.first, self.second = ('r-' + c * 64 for c in 'ab')
        (self.root / 'source.zip').touch()
        (self.root / 'draft.json').touch()
        for revision in (self.first, self.second):
            edited = self.root / 'revisions' / revision
            edited.mkdir(parents=True)
            (edited / 'source.zip').touch()
            (edited / 'revision.json').touch()
        self.write(self.first)

    def write(self, revision, *, replace=False):
        path = self.head.with_suffix('.tmp') if replace else self.head
        path.write_text(json.dumps({'revision': revision}))
        if replace:
            path.replace(self.head)

    def revision(self):
        return Revisions.display_fingerprint(self.store, 'draft')[0]

    def test_reuse_and_invalidate_on_edit_replace_and_restore(self):
        with patch.object(Revisions, '_read_head', wraps=Revisions._read_head) as read:
            self.assertEqual(self.revision(), self.first)
            self.assertEqual(self.revision(), self.first)
            self.assertEqual(read.call_count, 1)
            stamp = self.head.stat()
            self.write(self.second)
            os.utime(self.head, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(self.revision(), self.second)
            self.write(self.first, replace=True)
            self.assertEqual(self.revision(), self.first)
            self.head.unlink()
            self.assertEqual(self.revision(), 'draft')
            self.write(self.second)
            self.assertEqual(self.revision(), self.second)
            self.assertEqual(read.call_count, 4)

    def test_changed_head_while_reading_is_retried(self):
        read_head = Revisions._read_head
        def replace_after_read(root, identity):
            value = read_head(root, identity)
            self.write(self.second, replace=True)
            return value
        with patch.object(Revisions, '_read_head', side_effect=replace_after_read):
            self.assertEqual(self.revision(), self.second)
        self.assertEqual(self.revision(), self.second)

    def test_cached_head_cannot_hide_invalid_files(self):
        self.assertEqual(self.revision(), self.first)
        other = self.head.with_suffix('.link')
        os.link(self.head, other)
        with self.assertRaises(ValueError):
            self.revision()
        self.head.unlink()
        self.head.symlink_to(other)
        with self.assertRaises(ValueError):
            self.revision()
        self.head.unlink()
        self.head.write_text('{}')
        with self.assertRaises(ValueError):
            self.revision()
