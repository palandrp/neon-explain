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
                    'START_EXIT': '0', 'RESTORE_EXIT': '0',
                    'APP': 'app-id', 'LIVE_PUBLIC': '', 'SAVED_PUBLIC': '',
                    'LIVE_IMAGE': 'sha256:original', 'SAVED_IMAGE': 'sha256:original',
                    'BINDING': '127.0.0.1:8096', 'APPLY_EXIT': '0',
                    'REMOVE_EXIT': '0'}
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
        self.script('core/scripts/publish.sh', '''#!/bin/bash
echo "core publish $*" >> "$CALL_LOG"
case "$1" in
  off) exit "$REMOVE_EXIT";;
  on|init) exit "$RESTORE_EXIT";;
  *) exit 99;;
esac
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
  'compose ps --status running -q app')
    echo app-inspect >> "$CALL_LOG"
    printf '%s' "$APP";;
  'compose port app 8080')
    echo binding >> "$CALL_LOG"
    echo "$BINDING";;
  'compose exec -T app python -c import os; print('*)
    echo live-public >> "$CALL_LOG"
    printf '%s' "$LIVE_PUBLIC";;
  'compose --profile publication config --format json')
    echo desired-config >> "$CALL_LOG"
    "$PYTHON" -c 'import json,os; print(json.dumps({"services":{"app":{"image":"neon-explain:0.1.34","environment":{"PUBLIC_URL":os.environ["SAVED_PUBLIC"]}}}}))';;
  'inspect --format {{.Image}} app-id')
    echo live-image >> "$CALL_LOG"
    echo "$LIVE_IMAGE";;
  'image inspect --format {{.Id}} neon-explain:0.1.34')
    echo saved-image >> "$CALL_LOG"
    echo "$SAVED_IMAGE";;
  'compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 120 app')
    echo apply >> "$CALL_LOG"
    exit "$APPLY_EXIT";;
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

    def test_settings_only_recreates_app_without_building_or_touching_mcp(self):
        for sidecar, route, public, restore in (
                ('', '{}', '', []),
                ('sidecar-id', '{}', '', ['core publish init']),
                ('sidecar-id', json.dumps(PUBLIC_ROUTE), ORIGIN, ['core publish on'])):
            with self.subTest(restore=restore):
                result, calls = self.update('--settings-only', SIDECAR=sidecar, ROUTE=route,
                                            LIVE_PUBLIC=public, SAVED_PUBLIC=public)
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = ['inspect']
                if sidecar:
                    expected += ['publish origin', 'route', 'verify']
                if public:
                    expected += ['preflight --oauth --origin ' + ORIGIN]
                expected += ['app-inspect', 'preflight ', 'binding', 'live-public', 'desired-config',
                             'live-image', 'saved-image']
                if sidecar:
                    expected += ['core publish off']
                self.assertEqual(calls, expected + ['apply'] + restore)
                self.assertIn('MCP left unchanged', result.stdout)

    def test_settings_only_refuses_deployment_changes_before_teardown(self):
        for overrides in ({'APP': ''}, {'BINDING': '127.0.0.1:9999'},
                          {'SAVED_PUBLIC': ORIGIN}, {'SAVED_IMAGE': 'sha256:other'},
                          {'PREFLIGHT_EXIT': '1'}):
            with self.subTest(overrides=overrides):
                result, calls = self.update('--settings-only', **overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('apply', calls)
                self.assertNotIn('core publish off', calls)

    def test_settings_only_failure_does_not_publish_unhealthy_app(self):
        for fault in ('REMOVE_EXIT', 'APPLY_EXIT', 'RESTORE_EXIT'):
            with self.subTest(fault=fault):
                result, calls = self.update('--settings-only', SIDECAR='sidecar-id',
                                            LIVE_PUBLIC=ORIGIN, SAVED_PUBLIC=ORIGIN, **{fault: '1'})
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('Settings applied without rebuilding', result.stdout)
                if fault != 'RESTORE_EXIT':
                    self.assertNotIn('core publish on', calls)
                if fault == 'REMOVE_EXIT':
                    self.assertNotIn('apply', calls)
                if fault == 'RESTORE_EXIT':
                    self.assertIn('publication restoration failed', result.stderr)
