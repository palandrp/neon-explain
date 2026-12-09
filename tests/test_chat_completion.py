"""Completion contract and browser liveness regressions."""
from pathlib import Path
import shutil
import subprocess
import unittest

from neon_explain.agent_policy import chat_instructions


class ChatCompletionTests(unittest.TestCase):
    def test_commands_requires_terminal_text_not_user_facing_prose(self):
        commands = chat_instructions('commands')
        self.assertIn('exactly TURN_COMPLETE', commands)
        self.assertIn('Never leave the final response empty', commands)
        self.assertIn('if no action can be taken', commands)
        self.assertIn('does not claim that an action succeeded', commands)
        self.assertNotIn('Use short user-facing replies', commands)
        dialogue = chat_instructions('dialogue')
        self.assertIn('Use short user-facing replies', dialogue)
        self.assertNotIn('TURN_COMPLETE', dialogue)

    @unittest.skipUnless(shutil.which('node'), 'Node required for composer test')
    def test_composer_completion_and_deadline(self):
        subprocess.run(['node', str(Path(__file__).with_name('chat_completion.js'))],
                       check=True, timeout=15)
