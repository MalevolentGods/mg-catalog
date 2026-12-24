import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

import catalog_summary as summary
import package
from test_reconcile import ROOT, git


class Reporting(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        git('.', 'init', '-b', 'main')
        git('.', 'config', 'user.name', 'fixture')
        git('.', 'config', 'user.email', 'fixture@example.invalid')
        Path('docs').mkdir()
        self.key = Path('fixture.pem')
        subprocess.run([package.OPENSSL, 'genpkey', '-algorithm', 'Ed25519', '-out', self.key],
                       check=True)
        subprocess.run([package.OPENSSL, 'pkey', '-in', self.key, '-pubout', '-out', 'catalog.pub'],
                       check=True)
        self.build = dict(archiveBytes=12345, archiveSha256='a' * 64, target='darwin-aarch64')
        self.release = dict(tag='v1.0.0', builds=[self.build])
        self.game = dict(id='grove', versions=[], platformVersions=[self.release])
        self.plugin = dict(id='synth', versions=[], platformVersions=[
            dict(tag='v2.0.0', builds=[dict(package=self.build, hold='', results=[])])])
        self.base = self.commit(1)

    def commit(self, sequence):
        for feed, payload in [
            ('games', dict(games=[self.game])),
            ('plugins', dict(plugins=[], additionalPlugins=[self.plugin])),
        ]:
            filename, kind = summary.FEEDS[feed]
            blob = package.sign(kind, dict(payload, sequence=sequence), self.key, 'catalog')
            Path('docs', filename).write_bytes(blob)
        git('.', 'add', 'docs')
        git('.', 'commit', '-qm', 'snapshot')
        return git('.', 'rev-parse', 'HEAD')

    def report(self, **kwargs):
        data = dict(base=self.base, games='verified', plugins='verified', stage='complete')
        data.update(kwargs)
        return '\n'.join(summary.publication(data))

    def test_verified_diff_across_platforms_and_holds(self):
        self.game['connect'] = 'wss://example.org'
        self.game['platformVersions'] = []
        self.game['versions'] = [dict(tag='v1.1.0', builds=[
            self.build, dict(self.build, target='windows-x86_64')])]
        self.plugin['platformVersions'][0]['builds'][0]['hold'] = 'reason'
        sha = self.commit(2)
        self.commit(3)  # unrelated main advance must not enter the publisher diff
        result = self.report(pushed=sha, candidate=sha)
        for expected in ('Published', 'Connect origin added', '1 → 2', 'hold added',
                         '12,345 bytes', 'a' * 64, 'withdrawn', 'windows-x86_64',
                         'darwin-aarch64', 'v1.1.0', 'synth'):
            self.assertIn(expected, result)
        self.assertNotIn('→ 3', result)

    def test_rejected_candidate_retained_and_unknown(self):
        sha = self.commit(2)
        result = self.report(candidate=sha, stage='push')
        self.assertIn('Discovered only', result)
        self.assertIn('Failed at push', result)
        self.assertNotIn('Published', result)
        result = self.report(games='retained')
        self.assertIn('Retained after scan failure', result)
        self.assertIn('Unchanged', result)
        self.assertIn('unavailable', '\n'.join(summary.publication({})))

    def test_hostile_text_and_changed_digest(self):
        self.game['connect'] = 'wss://name:private@host.invalid'
        self.release['tag'] = 'x\n::error::private [link](file:///tmp/secret)'
        self.plugin['platformVersions'][0]['builds'][0].update(
            hold='private | `text`', package=dict(self.build, archiveSha256='b' * 64))
        result = self.report(pushed=self.commit(2))
        for expected in ('invalid label', 'a' * 64, 'b' * 64, 'hold added'):
            self.assertIn(expected, result)
        for forbidden in ('private', '::error::', '/tmp/', '|', 'host.invalid'):
            self.assertNotIn(forbidden, result)

    def test_deployment_results(self):
        env = dict(DEPLOY_SHA=self.base, UPLOAD='success', VISIBILITY='success', DEPLOYMENT='success')
        result = '\n'.join(summary.deployment(env))
        self.assertIn(self.base, result)
        self.assertEqual(result.count('sequence 1 verified'), 2)
        for key, name in [('UPLOAD', 'artifact upload'), ('VISIBILITY', 'artifact visibility'),
                          ('DEPLOYMENT', 'Pages deployment')]:
            result = '\n'.join(summary.deployment(dict(env, **{key: 'failure'})))
            self.assertIn('Failed at ' + name, result)
            self.assertNotIn('**Deployed**', result)

    def test_bad_signature_is_never_reported_as_verified(self):
        path = Path('docs/preview.json')
        envelope = json.loads(path.read_bytes())
        envelope['signature'] = 'AAAA'
        path.write_text(json.dumps(envelope))
        git('.', 'commit', '-qam', 'corrupt fixture')
        with patch('builtins.print') as warning:
            result = self.report(pushed=git('.', 'rev-parse', 'HEAD'))
        warning.assert_called_once()
        self.assertIn('comparison unavailable', result)
        self.assertEqual(result.count('signatures verified'), 1)

    def test_bounded_report_and_generator_failure(self):
        with patch('builtins.print') as warning:
            summary.write_summary(['safe', 'x' * 400], 'report', limit=100)
        warning.assert_called_once()
        self.assertIn('truncated', Path('report').read_text())
        workflow = (ROOT/'.github/workflows/catalog.yml').read_text()
        commands = [line for line in workflow.splitlines()
                    if line.strip().startswith('python3 catalog_summary.py')]
        self.assertEqual(len(commands), 2)
        for line in commands:
            # No helper in this fixture. Actual workflow fallback must warn.
            result = subprocess.run(['bash', '-ec', line], check=True,
                                    capture_output=True, text=True)
            self.assertIn('::warning::', result.stdout)
            self.assertNotIn(str(Path.cwd()), result.stdout)


class Workflow(unittest.TestCase):
    def test_job_boundaries(self):
        text = (ROOT/'.github/workflows/catalog.yml').read_text()
        publisher, deploy = text.split('\n  deploy:\n')
        self.assertIn("steps.reconcile.outputs.failed != 'false'", publisher)
        self.assertIn('contents: write', publisher)
        self.assertNotIn('pages: write', publisher)
        for forbidden in ('MG_KEY', 'secrets.', 'contents: write', 'continue-on-error'):
            self.assertNotIn(forbidden, deploy)
        for required in ('needs: publish', '!cancelled()', "github.ref == 'refs/heads/main'",
                         "needs.publish.result == 'failure'", 'ref: main', 'persist-credentials: false',
                         'runner.temp }}/site', 'include-hidden-files: true', 'steps.pages.outcome'):
            self.assertIn(required, deploy)
        self.assertEqual(deploy.count('github-pages-${{ github.run_attempt }}'), 2)
        self.assertIn('concurrency: preview-catalog', publisher)

    def test_artifact_visibility_requires_the_exact_id(self):
        workflow = (ROOT/'.github/workflows/catalog.yml').read_text()
        probe = workflow.split('id: visibility', 1)[1].split('run: |', 1)[1].split('      - uses:', 1)[0]
        with tempfile.TemporaryDirectory() as temp:
            for name, script in [('gh', 'echo "$VISIBLE_ID"'), ('sleep', 'exit 0')]:
                path = Path(temp)/name
                path.write_text('#!/bin/sh\n' + script + '\n')
                path.chmod(0o755)
            for visible, expected in [('123', 0), ('1234', 1)]:
                env = dict(PATH=temp + os.pathsep + os.environ['PATH'], ARTIFACT_ID='123',
                           VISIBLE_ID=visible, GITHUB_REPOSITORY='test/repo',
                           GITHUB_RUN_ID='8', GITHUB_RUN_ATTEMPT='2')
                result = subprocess.run(['bash', '-euo', 'pipefail', '-c', textwrap.dedent(probe)],
                                        capture_output=True, text=True, env=env)
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected:
                    self.assertIn('did not appear', result.stdout)
