import threading
import unittest
from unittest.mock import patch
from contextlib import ExitStack

from runteams_core.agents import runtime_capabilities as rt


class DeferredMcpTests(unittest.TestCase):
    def test_first_tab_then_full_inventory_keeps_profile_ttl_and_refresh_semantics(self):
        channel = {'enabled': True, 'provider': 'codex'}
        profile = ('codex', 'test', 0, 'profile', '')
        with ExitStack() as stack:
            def mock(obj, name, result):
                return stack.enter_context(patch.object(obj, name, return_value=result))
            stack.enter_context(patch.object(rt, '_CACHE', {}))
            mock(rt, '_cache_key', profile)
            mock(rt.model_channels, 'resolve_channel_executable', 'test')
            mock(rt.model_channels, 'probe', {'installed': True, 'authenticated': True, 'status': 'ready'})
            connected = mock(rt.model_channels, 'is_connected', True)
            mock(rt.model_channels, '_probe_env', {})
            plugins = mock(rt, '_read_tools_plugin_json', ({'installed': [], 'available': []}, None))
            mock(rt, '_skills', [])
            entered, finish = threading.Event(), threading.Event()
            def pending(*args):
                entered.set()
                if not finish.wait(5):
                    raise AssertionError('plugin list waited for MCP')
                return None
            mcp = mock(rt, '_inventory_mcp', None)
            mcp.side_effect = pending
            self.addCleanup(finish.set)
            partial = rt.inventory(channel, installed_only=True, defer_mcp=True)
            self.assertEqual(partial['read_states']['mcp_servers'], 'deferred')
            self.assertTrue(entered.wait(1))
            self.assertEqual(mcp.call_count, 1)
            connected.return_value = False
            self.assertEqual(rt.inventory(channel, installed_only=True)['read_states']['mcp_servers'], 'skipped')
            self.assertTrue(entered.wait(1))
            self.assertEqual(mcp.call_count, 1)
            connected.return_value = True
            finish.set()
            mcp.side_effect = None
            self.assertEqual(rt.inventory(channel, installed_only=True)['read_states']['mcp_servers'], 'error')
            mcp.return_value = [{'name': 'one'}]
            full = rt.inventory(channel, installed_only=True)
            self.assertEqual(full['mcp_servers'][0]['name'], 'one')
            self.assertEqual(rt._CACHE[profile+('installed',)][0], rt._CACHE[profile+('installed-assets',)][0])
            self.assertEqual(rt.inventory(channel, installed_only=True, defer_mcp=True)['mcp_servers'], full['mcp_servers'])
            self.assertEqual(plugins.call_count, 1)
            self.assertEqual(mcp.call_count, 2)
            rt.inventory(channel, refresh=True, installed_only=True, defer_mcp=True)
            self.assertEqual(plugins.call_count, 2)
            self.assertEqual(mcp.call_count, 3)
