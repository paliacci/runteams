import hashlib
import json
import unittest
from unittest.mock import patch

from runteams_core.storage import device_data
from runteams_core.work import work_reports


class ReportSignatureTests(unittest.TestCase):
    def setUp(self):
        self.scope = {'storage_kind': 'local', 'library_id': 'library-a'}
        self.employee = {**self.scope, 'schema': 'runteams.local-employee-reference/1',
                         'source_id': 'a' * 64, 'employee_source': 'employee.ts'}
        self.session = {'id': 7, 'context': {'source_employee': self.employee}}
        self.identity = self.enterContext(patch.object(device_data, 'identity', return_value=self.scope))
        self.enterContext(patch.object(device_data, 'personal', return_value=True))
        self.catalog = self.enterContext(patch.object(work_reports, 'catalog'))

    def test_chat_employee_and_workflow_keep_catalog_order_in_one_scope(self):
        other = {**self.employee, 'source_id': 'b' * 64}
        bindings = [{'chat_id': 7}, {'employee_reference': other},
                    {'employee_reference': other, 'workflow_id': 8},
                    {'employee_reference': self.employee}]
        self.catalog.return_value = [{'id': i, 'revision': 2, 'updated_at': 'today', 'binding': b}
                                     for i, b in enumerate(bindings)]
        result = work_reports.signature(None, self.session, [{'workflow_id': 8}])
        visible = [(i, 2, 'today') for i in (0, 2, 3)]
        self.assertEqual(result, hashlib.sha256(json.dumps(visible).encode()).hexdigest())
        self.assertEqual(self.identity.call_count, 2)

    def test_chat_only_needs_no_employee_comparison(self):
        self.catalog.return_value = []
        self.assertEqual(work_reports.signature(None, self.session, []), 'none')
        self.catalog.return_value = [{'id': 1, 'revision': 1, 'updated_at': 'today', 'binding': {'chat_id': 7}}]
        self.assertNotEqual(work_reports.signature(None, self.session, []), 'none')
        self.identity.assert_not_called()

    def test_foreign_report_or_scope_change_rejects_result(self):
        binding = {'employee_reference': {**self.employee, 'library_id': 'library-b'}, 'workflow_id': 8}
        self.catalog.return_value = [{'id': 1, 'revision': 1, 'updated_at': '', 'binding': binding}]
        with self.assertRaises(PermissionError):
            work_reports.signature(None, self.session, [{'workflow_id': 8}])
        binding['employee_reference'] = self.employee
        self.identity.side_effect = [self.scope, {**self.scope, 'library_id': 'library-b'}]
        with self.assertRaises(PermissionError):
            work_reports.signature(None, self.session, [])
