"""Authentication-mode switching, using a stateful stand-in for Compose."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PublicationModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for directory in ('scripts', 'core/scripts', 'private', 'bin'):
            (self.root / directory).mkdir(parents=True)
        shutil.copy2(ROOT / 'scripts/publish.sh', self.root / 'scripts/publish.sh')
        self.settings = self.root / 'private/settings.env'
        self.settings.write_text('LOCAL_URL=http://127.0.0.1:8123\nPUBLIC_URL=https://explain.example.ts.net\nGOOGLE_CLIENT_ID=test\nGOOGLE_CLIENT_SECRET=test-secret\n')
        self.original = self.settings.read_bytes()
        self.marker = self.root / 'private/local-mode.env'
        self.live = self.root / 'live-mode'
        self.live.write_text('public')
        self.route = self.root / 'route'
        self.route.touch()
        self.log = self.root / 'calls'
        self.env = {**os.environ, 'PATH': str(self.root / 'bin') + ':' + os.environ['PATH'],
                    'FAIL_OFF': '0', 'FAIL_ON': '0', 'FAIL_PREFLIGHT': '0',
                    'FAIL_LOCAL_PROBE': '0'}
        self.write('scripts/bootstrap.sh', '#!/bin/bash\nexit 0\n')
        self.write('core/scripts/common.sh', '''export NEON_PORT=8123
validate_compose() {
  echo "validate $*" >> calls
  [[ $FAIL_PREFLIGHT == 0 || $* != --oauth ]] || return 1
  [[ $* != --oauth || ! -e private/local-mode.env ]]
}
''')
        self.write('core/scripts/publish.sh', '''#!/bin/bash
echo "core $*" >> calls
case "$1" in
  off) [[ $FAIL_OFF == 0 ]] || exit 1; rm -f route;;
  on) [[ $FAIL_ON == 0 && $(cat live-mode) == public ]] || exit 1; touch route;;
  init) [[ $(cat live-mode) == local ]] || exit 1;;
  *) exit 2;;
esac
''')
        self.write('bin/docker', '''#!/bin/bash
case "$*" in
  'compose ps --status running -q app')
    [[ $(cat live-mode) != stopped ]] && echo app-id
    exit 0;;
  'compose exec -T app python -c '*)
    echo probe >> calls
    [[ $(cat live-mode) == local && $FAIL_LOCAL_PROBE == 0 ]] || exit 1
    echo http://127.0.0.1:8123;;
  'compose port app 8080') echo 127.0.0.1:8123;;
  'compose up -d --no-build --no-deps --wait --wait-timeout 120 app')
    [[ ! -e route ]] || exit 9
    if [[ -e private/local-mode.env ]]; then
      [[ $(cat private/local-mode.env) == PUBLIC_URL= ]] || exit 8
      echo local > live-mode
    else
      echo public > live-mode
    fi
    echo "up $(cat live-mode)" >> calls;;
  *) echo "Unexpected Docker command" >&2; exit 99;;
esac
''')

    def write(self, name, content):
        path = self.root / name
        path.write_text(content)
        path.chmod(0o755)

    def invoke(self, *args, **env):
        self.log.unlink(missing_ok=True)
        result = subprocess.run(['bash', str(self.root / 'scripts/publish.sh'), *args],
                                cwd=self.root, env={**self.env, **env},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(self.settings.read_bytes(), self.original)
        return result, self.log.read_text().splitlines()

    def test_off_withdraws_route_before_switch_and_prints_actual_url(self):
        result, calls = self.invoke('off')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ['core off', 'validate ', 'probe', 'up local', 'probe'])
        self.assertEqual(self.marker.read_text(), 'PUBLIC_URL=\n')
        self.assertEqual(self.marker.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.route.exists())
        self.assertIn('Local mode ready. Open http://127.0.0.1:8123', result.stdout)
        result, calls = self.invoke('off')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('up local', calls)

    def test_on_restores_oauth_then_enables_funnel(self):
        self.assertEqual(self.invoke('off')[0].returncode, 0)
        result, calls = self.invoke('on')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ['core off', 'validate --oauth', 'up public', 'core on'])
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.route.exists())

    def test_failed_sidecar_removal_does_not_enable_local_mode(self):
        result, calls = self.invoke('off', FAIL_OFF='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ['core off'])
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.live.read_text(), 'public')

    def test_failed_publication_rolls_back_to_local(self):
        for failure in ('FAIL_ON', 'FAIL_PREFLIGHT'):
            with self.subTest(failure=failure):
                self.assertEqual(self.invoke('off')[0].returncode, 0)
                result, calls = self.invoke('on', **{failure: '1'})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.live.read_text().strip(), 'local')
                self.assertTrue(self.marker.exists())
                self.assertFalse(self.route.exists())

    def test_prepare_does_not_restart_app_during_update(self):
        result, calls = self.invoke('off', '--prepare')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ['core off'])
        self.assertTrue(self.marker.exists())
        self.assertEqual(self.live.read_text(), 'public')

    def test_init_enrolls_without_public_authentication(self):
        result, calls = self.invoke('init')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1], 'core init')
        self.assertEqual(self.live.read_text().strip(), 'local')
        self.assertFalse(self.route.exists())

    def test_cannot_claim_ready_if_local_listener_probe_fails(self):
        result, calls = self.invoke('off', FAIL_LOCAL_PROBE='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Local mode ready', result.stdout)
        self.assertFalse(self.route.exists())

    def test_stopped_app_is_not_started_by_off(self):
        self.live.write_text('stopped')
        result, calls = self.invoke('off')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ['core off'])
        self.assertIn('Application is stopped', result.stdout)
        self.assertTrue(self.marker.exists())
