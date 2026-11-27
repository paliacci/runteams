"""Exercise the exit race without depending on the runner's scheduling or OS."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runteams_core.authoring.workers import creator_worker_process
from runteams_core.authoring.creator_process_memory import process_rss
from runteams_core.authoring.compilation.creator_validation import validate_data
from runteams_core.authoring.creator_contracts import CreatorContractError


class WorkerMemoryTests(unittest.TestCase):
    def check_missing_sample(self, exit_before_sample):
        launch = creator_worker_process.start
        child = None
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        ready = Path(directory.name) / 'continue'

        def start(*args, **kwargs):
            nonlocal child
            child = launch(*args, **kwargs)
            return child

        def sample(_pid):
            if exit_before_sample:
                ready.touch()
                child.wait(timeout=2)
                return 0
            raise PermissionError('unreadable memory sample')

        script = (
            'from pathlib import Path\nimport sys, time\n'
            'while not Path(sys.argv[1]).exists(): time.sleep(.01)\n'
            """print('{"valid":true}')"""
        )
        with patch.object(creator_worker_process, 'command',
                          return_value=[sys.executable, '-Ic', script, str(ready)]), \
             patch.object(creator_worker_process, 'start', side_effect=start), \
             patch('runteams_core.authoring.creator_process_memory.process_rss', side_effect=sample) as measured:
            try:
                validate_data({'type': 'string'}, 'sample')
            finally:
                measured.assert_called()
                self.assertIsNotNone(child.returncode)

    def test_completed_worker_result_survives_missing_sample(self):
        self.check_missing_sample(True)

    def test_live_worker_without_memory_measurement_fails(self):
        with self.assertRaises(CreatorContractError):
            self.check_missing_sample(False)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux procfs')
    def test_resident_pages_of_live_exited_and_reaped_children(self):
        with subprocess.Popen([sys.executable, '-Ic', 'import sys; print("ready", flush=True); sys.stdin.read(1)'],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            self.assertEqual(child.stdout.readline(), b'ready\n')
            self.assertGreater(process_rss(child.pid), 0)
            child.stdin.close()
            os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            self.assertEqual(process_rss(child.pid), 0)
            self.assertEqual(child.wait(), 0)
            self.assertEqual(process_rss(child.pid), 0)
