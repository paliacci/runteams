"""Employee records identify their existing pipeline task without a second task."""
from unittest import TestCase
from unittest.mock import patch

from runteams_core.employees import employee_chat_work


class EmployeePipelineRecordTests(TestCase):
    def project(self, snapshot):
        work = {'created_at': '2026-11-10T00:00:00Z', 'updated_at': '2026-11-10T01:00:00Z',
                'employee_runs': [], 'snapshot_json': snapshot}
        job = {'id': 42, 'workflow_id': 42, 'title': 'Original task', 'state': 'needs_human', 'chat_id': 7}
        with patch.object(employee_chat_work, 'detail', return_value=work):
            return employee_chat_work.delivery(None, job, [])

    def test_pipeline_record_points_at_original_task_and_reference(self):
        reference = {'source_id': 'fixture', 'pipeline_source': 'pipelines/example.json'}
        result = self.project({'pipeline_work': {'reference': reference}})
        self.assertEqual(result['workflow_id'], 42)
        self.assertEqual(result['pipeline_reference'], reference)
        self.assertEqual(result['state'], 'needs_human')

    def test_independent_employee_work_has_no_pipeline_task_route(self):
        result = self.project({})
        self.assertNotIn('pipeline_reference', result)
        self.assertEqual(result['task_kind'], 'employee')

    def test_batch_documents_keep_work_owner_and_latest_visible_revision(self):
        import json
        import sqlite3
        from contextlib import nullcontext
        from types import SimpleNamespace

        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE artifacts (id INTEGER, employee_run_id INTEGER, meta_json TEXT, trashed_at TEXT);
            CREATE TABLE employee_runs (id INTEGER, employee_release_id INTEGER, workflow_run_id INTEGER);
            CREATE TABLE employee_releases (id INTEGER, employee_id INTEGER, source_ref_json TEXT);
            INSERT INTO employee_runs VALUES (1, 20, 100), (2, 20, 200);
        """)
        author = {'id': 'author'}
        other = {'id': 'other'}
        alias = {'id': 'published'}
        db.execute('INSERT INTO employee_releases VALUES (20, 42, ?)',
                   (json.dumps({'native_asset': {'employee_reference': alias}}),))
        for identifier, attempt, meta, trashed in [
            (1, 1, {}, None),
            (2, 1, {'revision_of': 1}, None),
            (3, 1, {'revision_of': 1, 'employee_reference': other}, None),
            (4, 1, {'workflow_id': 200, 'employee_reference': author}, None),
            (5, 2, {'workflow_run_id': 300, 'employee_reference': other}, None),
            (6, None, {'source': 'employee_run', 'employee_id': 42, 'workflow_id': 100}, None),
            (7, 1, {}, 'deleted'),
        ]:
            db.execute('INSERT INTO artifacts VALUES (?, ?, ?, ?)', (identifier, attempt, json.dumps(meta), trashed))
        core = SimpleNamespace(repository=SimpleNamespace(connect=lambda: nullcontext(db)))
        trace = []
        db.set_trace_callback(trace.append)
        with patch.object(employee_chat_work, 'checked_reference', side_effect=lambda value: value), \
                patch('runteams_core.employees.employee_binding.related_references',
                      side_effect=lambda value: [author, alias] if value == author else [value]), \
                patch('runteams_core.employees.employee_references.matching_references',
                      side_effect=lambda owners: nullcontext(owners.__contains__)):
            read = employee_chat_work._document_reader(core, [100, 200])
            self.assertEqual([row['id'] for row in read(author, 100)], [6, 2])
            self.assertEqual([row['id'] for row in read(other, 100)], [3])
            self.assertEqual([row['id'] for row in read(author, 200)], [4])
            self.assertEqual(read(other, 200), [])
            self.assertEqual(len(trace), 2)
            self.assertEqual([row['id'] for row in employee_chat_work.documents(core, author)], [6, 4, 2])
