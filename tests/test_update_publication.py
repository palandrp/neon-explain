"""Preserve the live publication state across Explain updates."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE_PUBLICATION = ROOT / 'core/neon_core/publication.py'
ORIGIN = 'https://neon-explain.example.ts.net'
ENDPOINT = ORIGIN.removeprefix('https://') + ':443'
PUBLIC_ROUTE = {
    'TCP': {'443': {'HTTPS': True}},
    'Web': {ENDPOINT: {'Handlers': {'/': {'Proxy': 'http://127.0.0.1:8081'}}}},
    'AllowFunnel': {ENDPOINT: True},
}


@unittest.skipUnless(CORE_PUBLICATION.is_file(), 'Pinned Core checkout required; run make core-test')
class UpdatePublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path in ('scripts', 'core/scripts', 'core/neon_core', 'private', 'bin'):
            (self.root / path).mkdir(parents=True)
        shutil.copy2(ROOT / 'scripts/update.sh', self.root / 'scripts/update.sh')
        shutil.copy2(CORE_PUBLICATION, self.root / 'core/neon_core/publication.py')
        (self.root / 'core/neon_core/__init__.py').touch()
        (self.root / 'private/settings.env').write_text('PUBLIC_URL=' + ORIGIN + '\n')
        self.log = self.root / 'calls'
        self.env = {**os.environ, 'PATH': str(self.root / 'bin') + ':' + os.environ['PATH'],
                    'CALL_LOG': str(self.log), 'PYTHON': sys.executable, 'SIDECAR': '',
                    'ROUTE': json.dumps(PUBLIC_ROUTE), 'ORIGIN': ORIGIN, 'PS_EXIT': '0',
                    'ROUTE_EXIT': '0', 'ORIGIN_EXIT': '0', 'PREFLIGHT_EXIT': '0',
                    'START_EXIT': '0', 'RESTORE_EXIT': '0'}
        self.script('core/scripts/common.sh', '''validate_compose() {
  echo "preflight $*" >> "$CALL_LOG"
  return "$PREFLIGHT_EXIT"
}
''')
        self.script('scripts/start.sh', '''#!/bin/bash
echo "start $*" >> "$CALL_LOG"
exit "$START_EXIT"
''')
        self.script('scripts/publish.sh', '''#!/bin/bash
echo "publish $*" >> "$CALL_LOG"
if [[ $1 == origin ]]; then
  printf '%s\\n' "$ORIGIN"
  exit "$ORIGIN_EXIT"
fi
exit "$RESTORE_EXIT"
''')
        self.script('bin/docker', '''#!/bin/bash
case "$*" in
  'compose --profile publication ps --status running -q tailscale')
    echo inspect >> "$CALL_LOG"
    printf '%s' "$SIDECAR"
    exit "$PS_EXIT" ;;
  'compose --profile publication exec -T tailscale tailscale serve status --json')
    echo route >> "$CALL_LOG"
    printf '%s' "$ROUTE"
    exit "$ROUTE_EXIT" ;;
  'compose exec -T app python -c '*)
    echo verify >> "$CALL_LOG"
    shift 6
    PYTHONPATH="$PWD/core" exec "$PYTHON" -c "$@" ;;
  *) exit 99 ;;
esac
''')

    def script(self, path, content):
        target = self.root / path
        target.write_text(content)
        target.chmod(0o755)

    def update(self, *args, **overrides):
        self.log.unlink(missing_ok=True)
        result = subprocess.run(['bash', str(self.root / 'scripts/update.sh'), *args],
                                cwd=self.root, env={**self.env, **overrides},
                                capture_output=True, text=True, timeout=10)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def test_local_stays_local_even_with_public_url_configured(self):
        result, calls = self.update('--no-mcp')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ['inspect', 'start --no-mcp'])

    def test_public_is_restored_after_successful_start(self):
        for args in ((), ('--agent',), ('--no-mcp',)):
            with self.subTest(args=args):
                result, calls = self.update(*args, SIDECAR='sidecar-id')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ['inspect', 'publish origin', 'route', 'verify',
                                         'preflight --oauth --origin ' + ORIGIN,
                                         'start ' + ' '.join(args), 'publish on'])
                self.assertIn('Previous publication mode: public.', result.stdout)

    def test_enrollment_without_funnel_is_preserved(self):
        for route in ('{}', 'null', '{"TCP":null,"Web":{},"AllowFunnel":{}}'):
            with self.subTest(route=route):
                result, calls = self.update(SIDECAR='sidecar-id', ROUTE=route)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ['inspect', 'publish origin', 'route', 'verify',
                                         'start ', 'publish init'])

    def test_unexpected_or_unreadable_routes_abort_before_start(self):
        serve = {**PUBLIC_ROUTE, 'AllowFunnel': {}}
        extra = {**PUBLIC_ROUTE, 'Services': {'other': True}}
        for route in (json.dumps(serve), json.dumps(extra), '[]', 'false', 'broken'):
            with self.subTest(route=route):
                result, calls = self.update(SIDECAR='sidecar-id', ROUTE=route)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Cannot verify existing Tailscale routes', result.stderr)
                self.assertFalse(any(c.startswith('start ') for c in calls))

    def test_inspection_and_preflight_failures_abort_before_start(self):
        for name in ('PS_EXIT', 'ORIGIN_EXIT', 'ROUTE_EXIT', 'PREFLIGHT_EXIT'):
            with self.subTest(name=name):
                result, calls = self.update(SIDECAR='sidecar-id', **{name: '1'})
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(c.startswith('start ') for c in calls))
                self.assertNotIn('publish on', calls)
                self.assertNotIn('publish init', calls)

    def test_start_failure_never_restores_publication(self):
        for route in (json.dumps(PUBLIC_ROUTE), '{}'):
            with self.subTest(route=route):
                result, calls = self.update(SIDECAR='sidecar-id', ROUTE=route, START_EXIT='1')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls[-1], 'start ')
                self.assertNotIn('Update complete', result.stdout)

    def test_restore_failure_is_reported_as_update_failure(self):
        for route, action in ((json.dumps(PUBLIC_ROUTE), 'on'), ('{}', 'init')):
            with self.subTest(action=action):
                result, calls = self.update(SIDECAR='sidecar-id', ROUTE=route, RESTORE_EXIT='1')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls[-1], 'publish ' + action)
                self.assertNotIn('Update complete', result.stdout)

    def test_invalid_argument_does_not_inspect_or_change_services(self):
        result, calls = self.update('--unknown')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(calls, [])
