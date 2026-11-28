"""Ordered drafts, task snapshots, skill dependencies and dispatch precedence."""
import copy
import unittest

from runteams_core.foundation.contracts import (
    ContractError, PIPELINE_FLOW_ORDER, check_route_targets, effective_edges,
    missing_route_targets, normalize_pipeline_definition,
)
from runteams_core.pipelines.pipeline_dependency_contracts import upstream_issues
from runteams_core.pipelines.source_pipeline_control import retain_task_routing
from runteams_core.pipelines.source_pipeline_work import check_manual_entry
from runteams_core.pipelines.source_pipeline_workspace import new_pipeline_graph
from runteams_core.work.work_ledger import WorkLedger
from runteams_core.work.workflow_policy import start_position


class OrderedFlowTests(unittest.TestCase):
    def setUp(self):
        self.graph = new_pipeline_graph('团队', '制作', 'write')
        self.graph['positions'] += [
            {'key': 'check', 'name': '审查', 'kind': 'employee', 'employee_ref': 'employee', 'skill_key': 'write'},
            {'key': 'sign', 'name': '验收', 'kind': 'approval'}]
        self.graph['board_order'] = ['work', 'done', 'check', 'sign']

    def target(self, key, status, route=''):
        edge = WorkLedger._matching_edge(self.graph, key, {'status': status, 'output': {'route': route}})
        return edge['to'] if edge else None

    def test_default_and_per_result_override(self):
        self.assertEqual(self.graph['routing_policy'], PIPELINE_FLOW_ORDER)
        self.graph['edges'].append({'from': 'work', 'to': 'sign', 'when': 'outcome:ready'})
        self.assertEqual(self.target('work', 'completed', 'ready'), 'sign')
        self.assertEqual(self.target('work', 'completed', 'draft'), 'check')
        for status in ('failed', 'blocked', 'needs_human'):
            self.assertIsNone(self.target('work', status, 'ready'))
        self.assertEqual(self.target('sign', 'approved'), 'done')
        self.assertIsNone(self.target('sign', 'rejected'))
        self.graph['states'] = []
        self.assertEqual(self.target('sign', 'approved'), 'complete-here')
        self.graph['edges'].append({'from': 'check', 'to': 'work', 'when': 'always'})
        self.assertEqual(self.target('check', 'completed'), 'work')
        self.assertIsNone(self.target('check', 'failed'))
        self.assertEqual(len(self.graph['edges']), 2)

    def test_shared_order_and_existing_task_rules(self):
        frozen = copy.deepcopy(self.graph)
        self.graph['board_order'] = ['check', 'done', 'work', 'sign']
        self.assertEqual(start_position(self.graph), 'check')
        self.assertEqual(self.target('check', 'completed'), 'work')
        self.assertTrue(retain_task_routing(frozen, self.graph))
        self.assertFalse(retain_task_routing(frozen, copy.deepcopy(frozen)))
        self.assertEqual(start_position(frozen), 'work')
        for policy in (None, 'status-first'):
            graph = new_pipeline_graph('旧团队', '制作', 'write', policy=policy)
            self.assertEqual(effective_edges(graph), [{'from': 'work', 'to': 'done', 'when': 'completed'}])
            self.assertTrue(retain_task_routing(graph, frozen))

    def test_removed_explicit_destination_can_be_saved_and_repaired(self):
        graph = copy.deepcopy(self.graph)
        for p in graph['positions']:
            if p['kind'] == 'employee':
                del p['employee_ref']
                p['employee_id'] = 1
        graph['edges'] = [{'from': 'work', 'to': 'deleted'}]
        normalize_pipeline_definition(graph, allow_empty_positions=True)
        with self.assertRaises(ContractError):
            normalize_pipeline_definition(graph)
        self.assertEqual(missing_route_targets(graph), {'work': '制作'})
        with self.assertRaisesRegex(ContractError, '制作'):
            check_route_targets(graph)
        outgoing = [e for e in effective_edges(graph) if e['from'] == 'work']
        self.assertEqual(outgoing, graph['edges'])
        graph['edges'].clear()
        check_route_targets(graph)
        normalize_pipeline_definition(graph)

    def test_only_a_possible_handoff_can_supply_a_dependent_position(self):
        source_work = {'output_schema': {'type': 'object', 'required': ['route'],
                       'properties': {'route': {'enum': ['ready', 'draft']}}}}
        def work(position):
            return source_work if position['key'] == 'work' else {'requires_upstream': True}
        self.graph['edges'] = [{'from': 'work', 'when': 'outcome:' + outcome, 'to': 'sign'}
                               for outcome in ('ready', 'draft')]
        self.assertEqual(upstream_issues(self.graph, work), {'check': '审查'})
        self.graph['edges'].pop()
        self.assertEqual(upstream_issues(self.graph, work), {})
        with self.assertRaisesRegex(ContractError, '审查'):
            check_manual_entry(self.graph, self.graph['positions'][1], {'requires_upstream': True})
        self.graph['board_order'] = ['check', 'work', 'sign']
        self.assertEqual(upstream_issues(self.graph, work), {'check': '审查'})
