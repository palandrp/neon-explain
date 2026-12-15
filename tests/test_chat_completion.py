"""Completion contract and browser liveness regressions."""
from pathlib import Path
import shutil
import subprocess
import unittest

from neon_explain.agent_policy import chat_instructions


class ChatCompletionTests(unittest.TestCase):
    def test_commands_requires_terminal_text_not_user_facing_prose(self):
        commands = chat_instructions('commands')
        for marker in ('TURN_COMPLETE', 'TOOLS_UNAVAILABLE', 'TURN_FAILED', 'CLARIFICATION_REQUIRED', 'NO_CHANGES'):
            self.assertIn(marker, commands)
        self.assertIn('exactly one final marker', commands)
        self.assertIn('Never leave the final response empty', commands)
        self.assertIn('chat_turn', commands)
        self.assertNotIn('Use short user-facing replies', commands)
        dialogue = chat_instructions('dialogue')
        self.assertIn('Use short user-facing replies', dialogue)
        self.assertNotIn('TURN_COMPLETE', dialogue)

    @unittest.skipUnless(shutil.which('node'), 'Node required for composer test')
    def test_composer_completion_and_deadline(self):
        subprocess.run(['node', str(Path(__file__).with_name('chat_completion.js'))],
                       check=True, timeout=15)
