"""Exercise the publisher against a disposable origin, including a competing push."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


class Reconciliation(unittest.TestCase):
    def test_concurrent_push_and_partial_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True,
                                               stderr=subprocess.STDOUT).strip()
            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 'fixture')
            git('config', 'user.email', 'fixture@example.invalid')
            (root/'docs').mkdir()
            for name in ('preview', 'plugins'):
                (root/f'docs/{name}.json').write_text('old')
            (root/'publish.py').write_text("""from pathlib import Path
import subprocess
if not Path('concurrent').exists():
    subprocess.run(['git','-C','other','commit','--allow-empty','-m','other release'],check=True)
    subprocess.run(['git','-C','other','push','origin','main'],check=True)
    Path('concurrent').touch()
Path('docs/preview.json').write_text('invalid')
raise SystemExit(1)
""")
            (root/'plugins.py').write_text("from pathlib import Path\nPath('docs/plugins.json').write_text('new')")
            git('add', 'docs', 'publish.py', 'plugins.py')
            git('commit', '-qm', 'initial')
            git('clone', '--bare', '--no-local', '.', 'origin.git')
            git('remote', 'add', 'origin', str(root/'origin.git'))
            git('clone', '--no-local', 'origin.git', 'other')
            git('-C', 'other', 'config', 'user.name', 'fixture')
            git('-C', 'other', 'config', 'user.email', 'fixture@example.invalid')
            for _ in range(2):
                subprocess.run(['bash', str(Path(__file__).with_name('reconcile.sh').resolve())],
                               cwd=root, env=dict(os.environ, GITHUB_OUTPUT=str(root/'output')),
                               check=True, capture_output=True)
            self.assertEqual(git('log', '-2', '--format=%s'), 'Refresh verified releases\nother release')
            self.assertEqual(git('show', 'HEAD:docs/preview.json'), 'old')
            self.assertEqual(git('show', 'HEAD:docs/plugins.json'), 'new')
            self.assertEqual((root/'output').read_text().splitlines(), ['failed=true'] * 2)
            (root/'docs/plugins.json').write_text('prior')
            git('commit', '-am', 'prior')
            git('push', 'origin', 'HEAD:main')
            base = git('rev-parse', 'HEAD')
            for _ in range(2):
                subprocess.run(['bash', str(Path(__file__).with_name('reconcile.sh').resolve())],
                               cwd=root, env=dict(os.environ, GITHUB_OUTPUT=str(root/'output'), REVIEW_FEEDS='1'),
                               check=True, capture_output=True)
                self.assertEqual(git('rev-parse','HEAD'), base)
                self.assertEqual((root/'docs/plugins.json').read_text(), 'prior')
                self.assertEqual(git('show', f'origin/feeds/verified-{base}:docs/plugins.json'), 'new')
