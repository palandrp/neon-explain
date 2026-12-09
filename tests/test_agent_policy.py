"""MCP initialize and gateway sessions share the same operational contract."""
import unittest
from neon_explain.agent_policy import chat_instructions, mcp_instructions
from neon_explain.mcp_server import rpc, permitted_tools


class AgentPolicyTests(unittest.TestCase):
    def test_initialize_respects_access_mode(self):
        request = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-11-25', 'capabilities': {},
            'clientInfo': {'name': 'test', 'version': '1'}}}
        for mode in ('full', 'read-only'):
            with self.subTest(mode=mode):
                status, response = rpc(request, None, permitted_tools(mode))
                self.assertEqual(status, 200)
                info = response['result']
                self.assertEqual(info['serverInfo']['name'], 'neon-explain')
                self.assertEqual(info['instructions'], mcp_instructions(mode == 'full'))
                if mode == 'full':
                    for tool in ('save_explanation', 'show_explanation', 'restore_revision', 'clear_display'):
                        self.assertIn(tool, info['instructions'])
                else:
                    self.assertIn('Read-only mode', info['instructions'])
                    self.assertNotIn('save_explanation', info['instructions'])
                    self.assertNotIn('show_explanation', info['instructions'])

    def test_authoring_policy_is_shared_without_mutation_in_read_only(self):
        from neon_explain.agent_policy import AUTHORING
        for full in (True, False):
            policy = mcp_instructions(full)
            self.assertEqual(policy.count(AUTHORING), 1)
            for rule in ('sequence for ordered exchanges', 'segmented-range for numeric intervals',
                         'alternative compact row partition', 'repair errors in memory',
                         'do not render previews or measure pixels'):
                self.assertIn(rule, policy)
        self.assertNotIn('not experimental revisions', mcp_instructions(False))
        self.assertIn('not experimental revisions', mcp_instructions(True))

    def test_gateway_instructions_name_server_and_reuse_workflow(self):
        for mode in ('dialogue', 'commands'):
            text = chat_instructions(mode)
            self.assertIn(mcp_instructions(True), text)
            self.assertIn('neon_explain', text)
            self.assertIn('not a general-purpose assistant session', text)
            self.assertIn('Never bypass the tools', text)
            self.assertIn('Do not expose credentials', text)
            self.assertIn('Put the substantive explanation on the shared display', text)
        self.assertNotIn('Command mode:', chat_instructions('dialogue'))
        self.assertIn('Command mode:', chat_instructions('commands'))
