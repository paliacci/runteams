import unittest
from unittest.mock import Mock

from runteams_core.work.source_work_service import SourceWorkService


class EmployeeOverviewLinksTests(unittest.TestCase):
    def test_empty_overview_selects_no_resources(self):
        core = Mock()
        SourceWorkService.overview_page_ids(core, [])
        core.page_ids.assert_called_once_with(workflow_ids=set(), artifact_ids=set())

    def test_work_and_deliveries_include_their_original_document(self):
        core = Mock()
        rows = [{'workflow_id': 7, 'report_document': {'id': 9},
                 'delivery_document': {'id': 10}, 'contributions': [
                     {'artifacts': [{'id': 15, 'meta_json': {'revision_of': 8}}, {'id': 10}]}]},
                {'workflow_id': None, 'report_document': {'id': 20}, 'contributions': []}]
        SourceWorkService.overview_page_ids(core, rows)
        core.page_ids.assert_called_once_with(workflow_ids={7}, artifact_ids={8, 9, 10, 15, 20})
