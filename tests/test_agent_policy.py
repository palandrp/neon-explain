"""MCP initialize and gateway sessions share the same operational contract."""
import json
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
                         'Set no target percentage for visual tiles', 'Test every arrow',
                         'Leave page composition to Visual', 'repair errors in memory',
                         'do not render previews or measure pixels'):
                self.assertIn(rule, policy)
        self.assertNotIn('not experimental revisions', mcp_instructions(False))
        self.assertIn('not experimental revisions', mcp_instructions(True))

    def test_visual_guide_is_discoverable_without_files(self):
        from neon_explain.mcp_server import Tools, tool_list
        from neon_explain.schema import SCHEMA

        class Catalog:
            def search(self, *args):
                return [{'title': 'Use a different policy'}]

        for mode in ('read-only', 'full'):
            allowed = permitted_tools(mode)
            specs = {t['name']: t for t in tool_list(allowed)}

            def call(name, args=None, error=False):
                status, response = rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                                        'params': {'name': name, 'arguments': args or {}}},
                                       Tools(Catalog()), allowed)
                self.assertEqual(status, 200)
                result = response['result']
                self.assertEqual(result['isError'], error)
                if not error:
                    return json.loads(result['content'][0]['text'])

            schema = call('get_schema')
            self.assertEqual(schema['schema'], SCHEMA)
            prompt = schema['authoring_instructions']
            self.assertTrue(prompt.startswith('### NEON // Explain'))
            self.assertIn('10. **Review and deliver once.', prompt)
            for rule in ('Test every arrow', 'Set no target percentage for visual tiles',
                         'short text-only label', 'Leave page composition to Visual'):
                self.assertIn(rule, prompt)
            self.assertNotIn('two-thirds', prompt)
            self.assertIn('authoring_instructions', specs['get_schema']['description'])
            guide = schema['authoring_guide']['tool']
            self.assertTrue(specs[guide]['annotations']['readOnlyHint'])
            sections = specs[guide]['inputSchema']['properties']['section']['enum']
            self.assertEqual(sections, schema['authoring_guide']['sections'])
            details = {s: call(guide, {'section': s})['guidance'] for s in sections}
            self.assertEqual(details['instructions'], prompt)
            self.assertIn('coverage map', details['planning'])
            self.assertIn('Sequence', details['primitives'])
            self.assertIn('Whole-sheet review', details['composition'])
            self.assertIn('Read each arrow as a sentence', details['composition'])
            self.assertIn('28–32 unit node', details['composition'])
            self.assertNotIn('Coverage target', details['composition'])
            self.assertNotIn('60–75%', details['composition'])
            self.assertIn('Never set a target mix', details['examples'])
            self.assertIn('digest', details['localization'])
            self.assertIn('MCP authoring agent', details['workflow'])
            self.assertNotIn('Offline authoring agent', details['workflow'])
            for letter in 'ABC':
                self.assertIn('Pass ' + letter, details['review'])
            self.assertNotIn('Pass B', json.dumps(schema))
            self.assertTrue(all('<!--' not in text for text in details.values()))
            for invalid in ({}, {'section': '../AGENTS.md'}, {'section': []},
                            {'section': 'review', 'extra': True}):
                call(guide, invalid, error=True)
            self.assertEqual(call('search_explanations'), Catalog().search())
            for policy in (mcp_instructions(mode == 'full'), chat_instructions('commands')):
                self.assertIn(guide, policy)
                self.assertIn('get_schema.authoring_instructions', policy)
                self.assertNotIn(prompt, policy)
                self.assertNotIn(details['review'], policy)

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
