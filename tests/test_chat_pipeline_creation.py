import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import uuid

from runteams_core.agents.tools import agent_tool_registry
from runteams_core.application.local_application import LocalApplication
from runteams_core.pipelines import source_pipeline_workspace, source_pipeline_settings
from runteams_core.foundation.contracts import ContractError, normalize_pipeline_definition
from runteams_core.pipelines.pipeline_avatars import image_src, preset_items, prepare_picture
from runteams_core.storage import device_data, product_store


class ChatPipelineCreationTests(unittest.TestCase):
    def test_empty_team_is_visible_and_retry_keeps_the_same_discussion(self):
        with TemporaryDirectory() as directory:
            subprocess.run([sys.executable, '-B', '-c',
                'import runpy,sys;runpy.run_path(sys.argv[1])["check_creation"](sys.argv[2])',
                __file__, directory], check=True, timeout=40,
                env={**os.environ, 'RUNTEAMS_DATA': directory, 'RUNTEAMS_AUTOMATION_DISPATCH': '0'})


def check_creation(directory):
    self = unittest.TestCase()
    app = LocalApplication(Path(directory))
    try:
        with app.runtime.scope():
            chat_id = product_store.create_chat()
            library = device_data.identity()['library_id']
            context = {'chat_id': chat_id, 'actor_id': library, 'library_id': library}
            request = {'action': 'create_pipeline', 'name': '项目组'}
            def create(payload):
                return agent_tool_registry.dispatch('runteams_creator_source', payload, context).data
            receipt = create(request)
            self.assertEqual(create(request), receipt)
            with self.assertRaises(ValueError):
                create({**request, 'name': '其他团队'})
            reference = receipt['reference']
            core = app.runtime.work_core()
            self.assertEqual([item['reference'] for item in source_pipeline_workspace.catalog(core)['items']], [reference])
            workspace = source_pipeline_workspace.workspace(core, reference)
            self.assertEqual(workspace['name'], '项目组')
            self.assertEqual(workspace['pipeline']['positions'], [])
            settings = source_pipeline_settings.read(core, reference)
            asset = settings['asset']
            graph = asset['pipeline']
            graph['states'] = [{'key': 'queued', 'name': '待定', 'kind': 'pool'}]
            def edit(revision):
                return source_pipeline_settings.edit(core, {'reference': reference,
                    'base_revision': revision, 'operation_id': str(uuid.uuid4()), 'asset': asset})
            updated = edit(settings['source_revision'])
            self.assertEqual(source_pipeline_workspace.workspace(core, reference)['pipeline']['states'], graph['states'])
            with self.assertRaises(ContractError):
                normalize_pipeline_definition(graph)
            graph['states'].append(dict(graph['states'][0]))
            with self.assertRaises(ContractError):
                edit(updated['revision'])
            graph['states'].pop()
            graph['positions'] = [{'key': 'review', 'kind': 'approval', 'name': '人工审批', 'prompt': '核对结果'}]
            graph['edges'] = [{'from': 'review', 'to': 'queued', 'when': 'approved'}]
            last = edit(updated['revision'])
            self.assertEqual(last['pipeline']['positions'], graph['positions'])
            presets = preset_items()
            self.assertEqual([item['id'] for item in presets], ['flow', 'loop', 'hub', 'layers'])
            self.assertTrue(all(item['avatar'].startswith('preset:pipeline:') for item in presets))
            self.assertEqual(len({item['asset_avatar'] for item in presets}), len(presets))
            self.assertEqual(image_src({'avatar': 'preset:pipeline:branch'}), '/worker-avatars/pipeline/branch.svg')
            flow = presets[0]
            icon = source_pipeline_settings.edit(core, {'reference': reference, 'base_revision': last['revision'],
                'operation_id': str(uuid.uuid4()), 'avatar': flow['avatar']})
            self.assertEqual(icon['avatar'], flow['asset_avatar'])
            self.assertEqual(icon['avatar_src'], source_pipeline_workspace.workspace(core, reference)['avatar_src'])
            self.assertTrue(icon['avatar_src'].startswith('data:image/svg+xml;base64,'))
            with self.assertRaises(ValueError):
                prepare_picture('preset:pipeline:unknown')
            session = product_store.get_chat(chat_id)
            self.assertEqual(session['context']['source_pipeline_workspace'], reference)
    finally:
        app.close()
