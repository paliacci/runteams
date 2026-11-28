"""Local pipelines resolve only their own sources and declared source pins."""
import unittest
from unittest.mock import patch

from runteams_core.pipelines import pipeline_employee_dependencies as dependencies
from runteams_core.pipelines.pipeline_context import current
from runteams_core.pipelines.pipeline_references import REFERENCE
from runteams_core.storage.local_library import LocalLibrary
from runteams_core.storage.storage_context import using
from runteams_core.authoring.creator_contracts import CreatorContractError


class LocalMemberTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(using(LocalLibrary()))
        self.pipeline = {'schema': REFERENCE, 'source_id': 'a' * 64}

    def test_inline_and_pinned_source_revisions(self):
        module = 'runteams_core.employees.source_employee_runtime'
        ref = self.enterContext(patch(module + '.reference', return_value='employee'))
        describe = self.enterContext(patch(module + '.describe', return_value={'asset': {}, 'reference': 'employee', 'revision': 'saved'}))
        self.enterContext(patch(module + '.units', return_value=[{'key': 'review'}]))
        prepare = self.enterContext(patch(module + '.prepare'))
        self.assertEqual(current().allowed_modes(self.pipeline), ['creator'])
        self.assertEqual(current().additional_pipelines(), [])
        dependencies.describe(self.pipeline, {'source': 'employee.json'}, 'head')
        ref.assert_called_with('a' * 64, 'employee.json')
        describe.assert_called_with('employee', revision='head')
        pin = {'kind': 'source', 'source_id': 'b' * 64, 'employee_source': 'pinned.json',
               'revision': 'c' * 64, 'skills': ['review']}
        dependencies.prepare(self.pipeline, {'dependency': pin}, 'operation', 'head', runtime_selection={'model': 'selected'})
        ref.assert_called_with('b' * 64, 'pinned.json')
        describe.assert_called_with('employee', revision=pin['revision'])
        prepare.assert_called_once_with('employee', 'operation', revision='saved', runtime_selection={'model': 'selected'})
        pin['skills'] = ['different']
        with self.assertRaises(CreatorContractError):
            dependencies.prepare(self.pipeline, {'dependency': pin}, 'operation', 'head')
        self.assertEqual(prepare.call_count, 1)

    def test_foreign_assets_rejected(self):
        host = current()
        foreign = {**self.pipeline, 'schema': 'foreign'}
        with self.assertRaises(PermissionError):
            host.allowed_modes(foreign)
        with self.assertRaises(PermissionError):
            dependencies.member_reference(foreign, {'source': 'x'})
        with self.assertRaises(PermissionError):
            host.member_assets(self.pipeline, {}, {'kind': 'download'})


class UpstreamRequirementTests(unittest.TestCase):
    def setUp(self):
        self.worker = {'key': 'review', 'name': '审查员', 'kind': 'employee',
                       'employee_ref': 'worker', 'skill_key': 'review'}
        self.graph = {'positions': [self.worker, {'kind': 'approval', 'key': 'accept'}],
                      'edges': [{'from': 'review', 'to': 'accept'}]}

    def test_required_handoff_depends_on_the_selected_work_and_a_real_incoming_edge(self):
        from runteams_core.pipelines.pipeline_dependency_contracts import upstream_issues
        def issues(work):
            return upstream_issues(self.graph, lambda _: work)
        self.assertEqual(issues({'requires_upstream': True}), {'review': '审查员'})
        self.assertEqual(issues({'input_schema': {'required': ['file']}}), {})
        self.graph['edges'].extend([{'from': 'missing', 'to': 'review'}, {'from': 'review', 'to': 'review'}])
        self.assertEqual(issues({'requires_upstream': True}), {'review': '审查员'})
        self.graph['edges'].append({'from': 'accept', 'to': 'review'})
        self.assertEqual(issues({'requires_upstream': True}), {})

    def test_older_work_can_require_an_employee_handoff_without_a_new_flag(self):
        from runteams_core.pipelines.pipeline_dependency_contracts import upstream_issues
        field = {'key': 'report', 'source': 'employee', 'visible_to': ['review'], 'writers': ['accept']}
        self.graph['parameters'] = [field]
        self.assertEqual(upstream_issues(self.graph, lambda _: {}), {})
        self.assertEqual(upstream_issues(self.graph, lambda _: {'input_schema': {'required': ['report']}}), {'review': '审查员'})
        field.update(required=True, source='user')
        self.assertEqual(upstream_issues(self.graph, lambda _: {}), {})
