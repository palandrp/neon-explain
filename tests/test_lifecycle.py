"""Lifecycle ordering with a stub Docker CLI; no real containers or Core checkout."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        project = Path(__file__).resolve().parents[1]
        shutil.copytree(project/'scripts', self.root/'scripts')
        shutil.copytree(project/'neon_explain', self.root/'neon_explain', ignore=shutil.ignore_patterns('__pycache__'))
        (self.root/'core/scripts').mkdir(parents=True)
        (self.root/'bin').mkdir()
        self.log = self.root/'calls'
        self.env = {**os.environ, 'PATH':str(self.root/'bin')+':'+os.environ['PATH'],
                    'CALL_LOG':str(self.log), 'APP_ID':'app123', 'APP_STATE':'healthy sha256:expected'}
        self.write('scripts/fetch-core.sh', '#!/bin/bash\nexit 0\n')
        self.write('core/scripts/common.sh', 'validate_compose() { echo preflight >> "$CALL_LOG"; }\n')
        self.write('core/scripts/restore.sh', 'read -r answer; [[ "$answer" == RESTORE ]] || exit 1; printf "restore %s\\n" "$1" >> "$CALL_LOG"\n')
        self.write('bin/docker', '''#!/bin/bash
printf 'docker %s\\n' "$*" >> "$CALL_LOG"
case "$*" in
  'compose ps -q --status running app') printf '%s\\n' "$APP_ID" ;;
  'image inspect --format '* ) echo sha256:expected ;;
  'inspect --format '* ) echo "$APP_STATE" ;;
esac
''')

    def write(self, path, text):
        p=self.root/path
        p.write_text(text)
        p.chmod(0o755)

    def run_script(self, script, *args, input='', cwd=None, **env):
        return subprocess.run([str(self.root/'scripts'/script), *args], cwd=cwd or self.root,
                              env={**self.env, **env}, input=input, text=True, capture_output=True)

    def calls(self):
        return self.log.read_text() if self.log.exists() else ''

    def test_agent_only_starts_mcp(self):
        r=self.run_script('agent.sh','up')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('up -d --no-deps --no-build --wait mcp',self.calls())
        self.assertNotIn('up -d app',self.calls())

    def test_agent_rejects_missing_unhealthy_or_stale_app(self):
        for env in ({'APP_ID':''}, {'APP_STATE':'unhealthy sha256:expected'}, {'APP_STATE':'healthy sha256:stale'}):
            with self.subTest(env=env):
                r=self.run_script('agent.sh','up',**env)
                self.assertNotEqual(r.returncode,0)
                self.assertNotIn('up -d',self.calls())

    def test_restore_decline_and_missing_file_leave_mcp_running(self):
        backup=self.root/'backup.sqlite3';backup.touch()
        self.assertNotEqual(self.run_script('restore.sh',str(backup),input='no\n').returncode,0)
        self.assertNotEqual(self.run_script('restore.sh','missing',input='RESTORE\n').returncode,0)
        self.assertEqual(self.calls(),'')

    def test_restore_resolves_relative_path_and_stops_mcp_first(self):
        outside=self.root/'outside';outside.mkdir();(outside/'backup.sqlite3').touch()
        r=self.run_script('restore.sh','backup.sqlite3',input='RESTORE\n',cwd=outside)
        self.assertEqual(r.returncode,0,r.stderr)
        calls=self.calls().splitlines()
        self.assertEqual(calls,['docker compose --profile agent stop mcp',f'restore {outside}/backup.sqlite3'])
