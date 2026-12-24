"""Only run the real publisher against disposable, local Git remotes."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
SCAN = """
import os
from pathlib import Path
import subprocess

feed = 'preview' if Path(__file__).name == 'publish.py' else 'plugins'
dest = Path('docs', feed + '.json')
if feed == 'preview':
    other = Path('../other')
    notice = other/'docs/launcher-v2.json'
    if int(notice.read_text()) < int(os.environ['RACES']):
        notice.write_text(str(int(notice.read_text()) + 1))
        subprocess.run(['git', '-C', other, 'commit', '-qam', 'new launcher'], check=True)
        subprocess.run(['git', '-C', other, 'push', 'origin', 'main'], check=True)
dest.write_text('new-' + feed)
if feed in os.environ['FAIL']:
    dest.write_text('invalid')
    raise SystemExit(1)
"""


def git(directory, *args):
    return subprocess.check_output(['git', *args], cwd=directory, text=True,
                                   stderr=subprocess.STDOUT).strip()


class Reconciliation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.origin = self.root/'origin.git'
        self.publisher = self.root/'publisher'
        git(self.root, 'init', '--bare', '-b', 'main', 'origin.git')
        self.clone('publisher')
        (self.publisher/'docs').mkdir()
        for name in ('preview', 'plugins'):
            (self.publisher/f'docs/{name}.json').write_bytes(b'old\n')
        (self.publisher/'docs/launcher-v2.json').write_text('0')
        for script in ('publish.py', 'plugins.py'):
            (self.publisher/script).write_text(SCAN)
        git(self.publisher, 'add', '.')
        git(self.publisher, 'commit', '-qm', 'initial')
        git(self.publisher, 'push', 'origin', 'main')
        self.clone('other')
        self.initial = self.head()

    def clone(self, name):
        git(self.root, 'clone', '--no-local', str(self.origin), name)
        git(self.root/name, 'config', 'user.name', 'fixture')
        git(self.root/name, 'config', 'user.email', 'fixture@example.invalid')
        return self.root/name

    def head(self):
        return git(self.origin, 'rev-parse', 'main')

    def remote(self, name):
        return subprocess.check_output(['git', 'show', 'main:docs/' + name + '.json'], cwd=self.origin)

    def reconcile(self, fail='', races=0, fatal=False):
        output = self.root/'output'
        output.write_text('')
        env = dict(PATH=os.environ['PATH'], GITHUB_OUTPUT=str(output), FAIL=fail, RACES=str(races))
        result = subprocess.run(['bash', ROOT/'reconcile.sh'], cwd=self.publisher, env=env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode != 0, fatal, result.stderr)
        return dict(line.split('=', 1) for line in output.read_text().splitlines())

    def test_rejected_push_does_not_deploy_local_commit(self):
        hook = self.origin/'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nexit 1\n')
        hook.chmod(0o755)
        out = self.reconcile(fatal=True)
        self.assertEqual(self.head(), self.initial)
        self.assertNotEqual(git(self.publisher, 'rev-parse', 'HEAD'), self.initial)
        self.assertEqual(self.remote('preview'), b'old\n')
        self.assertEqual(self.remote('plugins'), b'old\n')
        self.assertEqual(self.remote('launcher-v2'), b'0')
        self.assertEqual(out['stage'], 'push')
        self.assertFalse(out['pushed'])
        self.assertEqual(out['attempt'], '1')
        self.stage('rejected')

    def stage(self, name):
        checkout = self.clone(name)
        (checkout/'docs/preview.json').write_text('dirty')
        (checkout/'docs/rejected.tmp').write_text('untracked')
        dest = self.root/(name + '-site')
        output = self.root/(name + '-output')
        subprocess.run(['bash', ROOT/'stage_pages.sh', dest], cwd=checkout, check=True,
                       env=dict(PATH=os.environ['PATH'], GITHUB_OUTPUT=str(output)))
        self.assertEqual(output.read_text().strip(), 'sha=' + self.head())
        self.assertEqual(sorted(p.name for p in dest.iterdir()),
                         ['launcher-v2.json', 'plugins.json', 'preview.json'])
        for file in dest.iterdir():
            self.assertEqual(file.read_bytes(), self.remote(file.stem))

    def test_fatal_fetch_failure_still_records_the_stage(self):
        git(self.publisher, 'remote', 'set-url', 'origin', str(self.root/'missing.git'))
        out = self.reconcile(fatal=True)
        self.assertEqual(out['stage'], 'fetch')
        self.assertEqual(out['failed'], 'true')
        self.assertFalse(out['base'])
        self.assertFalse(out['pushed'])
        self.stage('after-fetch-failure')

    def test_staging_rejects_tracked_symlinks(self):
        (self.publisher/'docs/link').symlink_to('../publish.py')
        git(self.publisher, 'add', 'docs/link')
        git(self.publisher, 'commit', '-qm', 'unsafe site link')
        result = subprocess.run(['bash', ROOT/'stage_pages.sh', self.root/'invalid'],
                                cwd=self.publisher, capture_output=True, text=True,
                                env=dict(PATH=os.environ['PATH'], GITHUB_OUTPUT=str(self.root/'output')))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symlink', result.stdout)
        self.assertFalse((self.root/'output').exists())

    def test_both_change_then_no_op(self):
        first = self.reconcile()
        self.assertEqual(first['base'], self.initial)
        self.assertEqual(first['pushed'], self.head())
        self.assertEqual(first['failed'], 'false')
        for feed in ('preview', 'plugins'):
            self.assertEqual(self.remote(feed), ('new-' + feed).encode())
        self.assertFalse(self.reconcile()['pushed'])
        self.assertEqual(self.head(), first['pushed'])
        self.assertEqual(git(self.origin, 'rev-list', '--count', 'main'), '2')
        self.assertEqual(git(self.origin, 'branch', '--format=%(refname:short)'), 'main')

    def check_recovery(self, failed, healthy):
        out = self.reconcile(failed)
        self.assertEqual(out['failed'], 'true')
        self.assertEqual(self.remote(failed), b'old\n')
        self.assertEqual(self.remote(healthy), ('new-' + healthy).encode())
        self.assertEqual(self.reconcile()['failed'], 'false')
        self.assertEqual(self.remote(failed), ('new-' + failed).encode())

    def test_game_failure_and_recovery(self):
        self.check_recovery('preview', 'plugins')

    def test_plugin_failure_and_recovery(self):
        self.check_recovery('plugins', 'preview')

    def test_both_fail_and_launcher_still_deploys(self):
        self.assertEqual(self.reconcile('preview plugins')['failed'], 'true')
        self.assertEqual(self.head(), self.initial)
        self.stage('both')

    def test_competitor_then_partial_failure_and_late_rerun(self):
        out = self.reconcile('preview', races=1)
        self.assertEqual(out['attempt'], '2')
        self.assertEqual(out['base'], git(self.origin, 'rev-parse', 'main^'))
        self.assertEqual(out['failed'], 'true')
        self.assertEqual(self.remote('launcher-v2'), b'1')
        self.assertEqual(self.remote('preview'), b'old\n')
        self.assertEqual(self.remote('plugins'), b'new-plugins')
        self.stage('first')
        git(self.root/'other', 'pull', '--ff-only', 'origin', 'main')
        self.assertEqual(self.reconcile(races=2)['failed'], 'false')
        self.stage('rerun')
        self.assertEqual(self.remote('launcher-v2'), b'2')

    def test_retry_exhaustion(self):
        out = self.reconcile(races=3, fatal=True)
        self.assertEqual(out['attempt'], '3')
        self.assertFalse(out['pushed'])
        self.assertEqual(self.remote('launcher-v2'), b'3')
        self.assertEqual(self.remote('preview'), b'old\n')
        self.assertEqual(self.remote('plugins'), b'old\n')
        self.stage('exhausted')
