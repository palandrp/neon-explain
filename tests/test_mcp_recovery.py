"""Listener liveness is independent of the catalog and the agent."""
import threading
import unittest
from unittest.mock import Mock, patch

from neon_explain import mcp_server as mcp


class RecoveryTests(unittest.TestCase):
    def test_probe_does_not_invoke_tools_or_restart_on_policy_errors(self):
        token = 'x' * 48
        tools = Mock()
        with mcp.Server(('127.0.0.1', 0), tools, token, []) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.assertTrue(mcp.listener_responds(server))  # Host rejected.
                server.allowed_hosts = {f'127.0.0.1:{server.server_port}'}
                with patch.object(mcp, 'rpc', wraps=mcp.rpc) as rpc:
                    self.assertTrue(mcp.listener_responds(server))
                    self.assertEqual(rpc.call_args.args[0]['method'], 'ping')
                tools.call.assert_not_called()
            finally:
                server.shutdown()
                worker.join()
        self.assertFalse(mcp.listener_responds(server))

    def test_only_consecutive_transport_failures_trigger_exit(self):
        sequence = [False] * 3 + [True] + [False] * 4
        with (patch.object(mcp, 'listener_responds', side_effect=sequence) as probe,
              patch.object(threading, 'Thread') as thread,
              self.assertLogs(mcp.LOG, 'INFO') as logs,
              self.assertRaisesRegex(SystemExit, 'stalled')):
            mcp.serve_monitored(Mock())
        self.assertEqual(probe.call_count, 8)
        self.assertEqual(thread.return_value.join.call_count, 8)
        self.assertIn('recovered after 3', logs.output[3])

    def test_dead_listener_exits_without_waiting_for_probe_budget(self):
        server = Mock()
        with self.assertRaisesRegex(SystemExit, 'stopped unexpectedly'):
            mcp.serve_monitored(server, interval=0.05)
