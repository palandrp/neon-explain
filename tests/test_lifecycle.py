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
        shutil.copy2(project/'compose.yaml', self.root/'compose.yaml')
        shutil.copytree(project/'scripts', self.root/'scripts')
        shutil.copytree(project/'neon_explain', self.root/'neon_explain', ignore=shutil.ignore_patterns('__pycache__'))
        (self.root/'core/scripts').mkdir(parents=True)
        (self.root/'core/deploy').mkdir()
        (self.root/'Dockerfile').touch()
        (self.root/'bin').mkdir()
        self.log = self.root/'calls'
        self.env = {**os.environ, 'PATH':str(self.root/'bin')+':'+os.environ['PATH'],
                    'CALL_LOG':str(self.log), 'APP_ID':'app123', 'APP_STATE':'healthy sha256:expected', 'MCP_ID':'', 'FAIL_BUILD':'0', 'FAIL_DOCKER':'0', 'FAIL_CONFIG':'0', 'BAD_CONTEXT':'0', 'BAD_IMAGE':'',
                    'MCP_EXIT':'0', 'PROBE_EXIT':'0'}
        self.write('scripts/fetch-core.sh', '#!/bin/bash\nexit 0\n')
        self.write('core/scripts/common.sh', 'NEON_RUNTIME_MODULE=neon_core\nvalidate_compose() { echo preflight >> "$CALL_LOG"; }\n')
        self.write('scripts/bootstrap.sh', '#!/bin/bash\necho bootstrap >> "$CALL_LOG"\n')
        self.write('scripts/publish.sh', '#!/bin/bash\necho publish "$*" >> "$CALL_LOG"\n')
        self.write('core/scripts/restore.sh', 'read -r answer; [[ "$answer" == RESTORE ]] || exit 1; printf "restore %s\\n" "$1" >> "$CALL_LOG"\n')
        self.write('bin/docker', '''#!/bin/bash
printf 'docker %s\\n' "$*" >> "$CALL_LOG"
case "$*" in
  'info --format '* ) [[ $FAIL_DOCKER == 0 ]] ;;
  'compose --profile agent config --format json')
    [[ $FAIL_CONFIG == 0 ]] || exit 1
    context=$PWD
    if [[ $BAD_CONTEXT == 1 ]]; then context=$PWD/core/deploy; fi
    python3 -c 'import json,os,re,sys; from pathlib import Path; app,mcp=re.findall(r"^    image: (neon-explain:[^\\s]+)$",Path("compose.yaml").read_text(),re.M); services={"app":{"image":app,"build":{"context":sys.argv[1],"dockerfile":"Dockerfile"}},"mcp":{"image":mcp}}; bad=os.environ["BAD_IMAGE"]; bad and services[bad].update(image="neon-explain:stale"); print(json.dumps({"services":services}))' "$context"
    ;;
  'compose build app') [[ $FAIL_BUILD == 0 ]] ;;
  'compose --profile agent ps -q --status running mcp') printf '%s\\n' "$MCP_ID" ;;
  'compose ps -q --status running app') printf '%s\\n' "$APP_ID" ;;
  'image inspect --format '* ) echo sha256:expected ;;
  'inspect --format '* ) echo "$APP_STATE" ;;
  'compose --profile agent up -d --no-deps --no-build --wait --wait-timeout 120 mcp') exit "$MCP_EXIT" ;;
  'compose exec -T app python -m neon_explain.chat_readiness') exit "$PROBE_EXIT" ;;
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

    def test_agent_dispatcher_only_runs_connection_adapters(self):
        for command in ('up','off','status','logs','chatgpt-codex-connect','../hermes-connect'):
            self.assertNotEqual(self.run_script('agent.sh',command).returncode,0)
        self.assertEqual(self.calls(),'')
        self.write('scripts/agent_adapters/sample.py', 'import sys; print(" ".join(sys.argv[1:]))\n')
        result=self.run_script('agent.sh','sample-connect','target')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),'target')
        self.assertEqual(self.calls(),'')

    def test_mcp_only_starts_mcp(self):
        r=self.run_script('mcp.sh','up')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('up -d --no-deps --no-build --wait --wait-timeout 120 mcp',self.calls())
        self.assertNotIn('up -d app',self.calls())
        self.assertNotIn('chat_readiness',self.calls())

    def test_mcp_rejects_missing_unhealthy_or_stale_app(self):
        for env in ({'APP_ID':''}, {'APP_STATE':'unhealthy sha256:expected'}, {'APP_STATE':'healthy sha256:stale'}):
            with self.subTest(env=env):
                r=self.run_script('mcp.sh','up',**env)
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

    def test_start_builds_before_stopping_and_waits(self):
        r=self.run_script('start.sh',MCP_ID='mcp123')
        self.assertEqual(r.returncode,0,r.stderr)
        calls=self.calls().splitlines()
        expected=['bootstrap','preflight','docker compose --profile agent config --format json',
                  'docker compose build app','publish off --prepare','docker compose --profile agent stop mcp',
                  'docker compose up -d --no-build --wait --wait-timeout 120 app',
                  'docker compose --profile agent up -d --no-deps --no-build --wait --wait-timeout 120 mcp',
                  'docker compose exec -T app python -m neon_explain.chat_readiness']
        self.assertEqual(calls.count('bootstrap'),1)
        self.assertEqual(sorted(expected,key=calls.index),expected)

    def test_start_failure_leaves_running_services_untouched(self):
        for failure in ('FAIL_DOCKER','FAIL_CONFIG','BAD_CONTEXT','FAIL_BUILD'):
            with self.subTest(failure=failure):
                self.log.unlink(missing_ok=True)
                r=self.run_script('start.sh','--agent',MCP_ID='mcp123',**{failure:'1'})
                self.assertNotEqual(r.returncode,0)
                self.assertNotIn('publish off',self.calls())
                self.assertNotIn('stop mcp',self.calls())
                self.assertNotIn('up -d',self.calls())
                self.assertNotIn('chat_readiness',self.calls())

    def test_start_rejects_wrong_resolved_build_path(self):
        r=self.run_script('start.sh','--agent',BAD_CONTEXT='1')
        self.assertNotEqual(r.returncode,0)
        self.assertIn('Compose build preflight failed',r.stderr)
        self.assertNotIn('docker compose build app',self.calls())

    def test_start_rejects_stale_image_tags_before_build(self):
        for service in ('app', 'mcp'):
            with self.subTest(service=service):
                self.log.unlink(missing_ok=True)
                r=self.run_script('start.sh','--agent',MCP_ID='mcp123',BAD_IMAGE=service)
                self.assertNotEqual(r.returncode,0)
                self.assertIn(f'{service} image must match the product version',r.stderr)
                self.assertNotIn('docker compose build app',self.calls())
                self.assertNotIn('publish off',self.calls())
                self.assertNotIn('stop mcp',self.calls())

    def test_start_enables_mcp_by_default(self):
        r=self.run_script('start.sh')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('docker compose up -d --no-build --wait --wait-timeout 120 app',self.calls())
        self.assertNotIn('stop mcp',self.calls())
        self.assertIn(' --wait --wait-timeout 120 mcp',self.calls())
        self.assertIn('docker compose exec -T app python -m neon_explain.chat_readiness',self.calls())

    def test_start_and_update_without_mcp(self):
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').touch()
        for script in ('start.sh','update.sh'):
            for mcp_id in ('','mcp123'):
                with self.subTest(script=script,mcp_id=mcp_id):
                    self.log.unlink(missing_ok=True)
                    result=self.run_script(script,'--no-mcp',MCP_ID=mcp_id)
                    self.assertEqual(result.returncode,0,result.stderr)
                    calls=self.calls()
                    self.assertIn('docker compose up -d --no-build --wait --wait-timeout 120 app',calls)
                    self.assertEqual('stop mcp' in calls,bool(mcp_id))
                    self.assertNotIn(' --wait --wait-timeout 120 mcp',calls)
                    self.assertIn('docker compose exec -T app python -m neon_explain.chat_readiness',calls)

    def test_update_requires_initialized_settings(self):
        result=self.run_script('update.sh')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Deployment is not initialized',result.stderr)
        self.assertEqual(self.calls(),'')

    def test_update_starts_mcp_by_default(self):
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').write_text('LOCAL_URL=http://localhost:8096\n')
        for mcp_id in ('','mcp123'):
            with self.subTest(mcp_id=mcp_id):
                self.log.unlink(missing_ok=True)
                result=self.run_script('update.sh',MCP_ID=mcp_id)
                self.assertEqual(result.returncode,0,result.stderr)
                calls=self.calls()
                self.assertIn('docker compose build app',calls)
                self.assertIn('docker compose up -d --no-build --wait --wait-timeout 120 app',calls)
                self.assertIn(' --wait --wait-timeout 120 mcp',calls)
                self.assertLess(calls.index(' --wait --wait-timeout 120 mcp'),
                                calls.index('docker compose exec -T app python -m neon_explain.chat_readiness'))
                self.assertEqual('stop mcp' in calls,bool(mcp_id))
                self.assertNotIn('git pull',calls)
        self.assertEqual((self.root/'private/settings.env').read_text(),'LOCAL_URL=http://localhost:8096\n')

    def test_update_accepts_legacy_agent_flag(self):
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').touch()
        result=self.run_script('update.sh','--agent')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn(' --wait --wait-timeout 120 mcp',self.calls())

    def test_gateway_failure_warns_and_leaves_app_available(self):
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').touch()
        for script in ('start.sh','update.sh'):
            for code in ('1','124'):
                with self.subTest(script=script,code=code):
                    self.log.unlink(missing_ok=True)
                    result=self.run_script(script,PROBE_EXIT=code)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn('WARNING: Chat Gateway readiness failed',result.stderr)
                    self.assertIn('Ready.',result.stdout)
                    self.assertEqual(self.calls().count('python -m neon_explain.chat_readiness'),1)

    def test_mcp_start_failure_is_fatal(self):
        result=self.run_script('start.sh',MCP_EXIT='1')
        self.assertNotEqual(result.returncode,0)
        self.assertNotIn('chat_readiness',self.calls())
        self.assertNotIn('Ready.',result.stdout)

    def test_start_rejects_unknown_option(self):
        result=self.run_script('start.sh','--unknown')
        self.assertEqual(result.returncode,2)
        self.assertEqual(self.calls(),'')
