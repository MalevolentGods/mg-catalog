"""Catalog-only checks. All release bytes and signing keys are disposable."""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import package
import plugins
import publish


class Origins(unittest.TestCase):
    def test_launcher_authority_rules(self):
        for host in ['connect.example.org', 'a-b.example', 'a' * 63 + '.org',
                     '.'.join(['a' * 63] * 3 + ['a' * 61])]:
            self.assertTrue(publish.valid_origin('wss://' + host))
        for value in [False, 0, [], {}, None, '', 'WSS://example.org', 'ws://example.org',
                      'https://example.org', 'wss://example.org\n']:
            self.assertFalse(publish.valid_origin(value))
        for host in ['localhost', 'User.example', 'ä.example', 'user:pass@a.com', 'a.com:443',
                     'a.com/', 'a.com/path', 'a.com?', 'a.com#', 'a.com.', 'a..com', '.com',
                     '127.0.0.1', '127.1', '0x7f.1', '[::1]', 'a.0x0', 'a_b.com', 'a-.com',
                     '-a.com', 'xn--a.com', 'a' * 64 + '.org', '.'.join(['a' * 63] * 4)]:
            with self.subTest(host=host):
                self.assertFalse(publish.valid_origin('wss://' + host))


class GamePublication(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        Path('docs').mkdir()
        self.dest = Path('docs/preview.json')
        self.key = Path('fixture.pem')
        subprocess.run([package.OPENSSL, 'genpkey', '-algorithm', 'Ed25519', '-out', self.key],
                       check=True)
        subprocess.run([package.OPENSSL, 'pkey', '-in', self.key, '-pubout', '-out', 'catalog.pub'],
                       check=True)
        Path('grove.pub').write_bytes(Path('catalog.pub').read_bytes())
        self.game = dict(name='Grove', repo='test/grove', number=1, exe='Game.exe')
        self.games = {'grove': self.game, 'other': dict(repo='test/other', number=2)}
        self.identity = 1
        self.releases = []
        self.files = {}
        for mock in (patch.object(publish, 'GAMES', self.games),
                     patch.object(publish, 'read', side_effect=self.read),
                     patch('urllib.request.urlopen', side_effect=AssertionError('unexpected request')),
                     patch.object(publish, 'time', time=lambda: 100)):
            mock.start()
            self.addCleanup(mock.stop)

    def read(self, url, *_):
        if url == 'https://api.github.com/repos/test/grove':
            return package.encode(dict(id=self.identity))
        if url == 'https://api.github.com/repos/test/other':
            return package.encode(dict(id=2))
        for name in self.games:
            if url == f'https://api.github.com/repos/test/{name}/releases?per_page=100&page=1':
                return package.encode(self.releases if name == 'grove' else [])
        prefix = 'https://github.com/test/grove/releases/download/v1.0.0/'
        self.assertTrue(url.startswith(prefix), 'unexpected service request')
        return self.files[url[len(prefix):]]

    def scan(self):
        publish.reconcile(self.key)
        return publish.verify('catalog', json.loads(self.dest.read_bytes()), 'mg.preview.catalog.v1')

    def release(self):
        Path('win').mkdir()
        Path('win/Game.exe').write_bytes(b'fixture')
        name = 'mg-grove-v1.0.0-windows.zip'
        self.build = package.package(Path('win'), Path(name), self.game, False)
        self.files[name] = Path(name).read_bytes()
        self.releases.append(dict(id=42, tag_name='v1.0.0', draft=False, prerelease=False, assets=[
            dict(id=63, name=name, size=self.build['archiveBytes'], digest='sha256:' + self.build['archiveSha256']),
            dict(name='mg-release.json')]))
        self.sign_release()

    def sign_release(self):
        descriptor = dict(id='grove', tag='v1.0.0', builds=[self.build], connect='wss://wrong.example')
        self.files['mg-release.json'] = package.sign('mg.preview.release.v1', descriptor,
                                                    self.key, 'grove')

    def test_origin_lifecycle_does_not_affect_other_products(self):
        original = self.scan()
        self.assertNotIn('connect', original['games'][0])
        for seq, value in [(101, 'wss://mg.distributed-authoring-nexus.com'),
                           (102, 'wss://changed.example')]:
            self.game['connect'] = value
            data = self.scan()
            self.assertEqual(data['sequence'], seq)
            self.assertEqual(data['games'][0]['connect'], value)
            self.assertEqual(data['games'][1], original['games'][1])
        del self.game['connect']
        removed = self.scan()
        self.assertEqual(removed['sequence'], 103)
        self.assertEqual(removed['games'], original['games'])
        before = self.dest.read_bytes()
        self.game['connect'] = 'wss://user:private@example.org/'
        with patch('builtins.print') as warning:
            self.assertEqual(self.scan(), removed)
        warning.assert_called_once_with('::warning::Omitted invalid Connect origin for grove')
        self.assertEqual(self.dest.read_bytes(), before)
        self.assertIn('connect', self.game)
        # The plugin scan also needs no access to the optional service.
        Path('holds.json').write_text('{}')
        Path('host-results.json').write_text('[]')
        with patch.object(plugins, 'REGISTRY', {}):
            plugins.reconcile_plugins(self.key)
        self.assertTrue(Path('docs/plugins.json').is_file())

    def test_descriptor_cannot_supply_an_origin_or_replace_a_release(self):
        self.release()
        self.game['connect'] = 'wss://approved.example'
        feed = self.scan()
        self.assertEqual(feed['games'][0]['connect'], 'wss://approved.example')
        self.assertNotIn('wrong.example', json.dumps(feed))
        before = self.dest.read_bytes()
        self.build['minOS'] = '12.0'
        self.sign_release()
        with self.assertRaises(ValueError):
            self.scan()
        self.assertEqual(self.dest.read_bytes(), before)

    def test_rejected_identity_signature_and_archive_preserve_feed(self):
        self.scan()
        before = self.dest.read_bytes()
        self.release()
        self.identity = 9
        with self.assertRaises(ValueError):
            self.scan()
        self.identity = 1
        descriptor = json.loads(self.files['mg-release.json'])
        descriptor['signature'] = base64.b64encode(bytes(64)).decode()
        self.files['mg-release.json'] = package.encode(descriptor)
        with self.assertRaises(subprocess.CalledProcessError):
            self.scan()
        self.sign_release()
        self.files[self.build['parts'][0]['assetName']] = b'tampered'
        with self.assertRaises(ValueError):
            self.scan()
        self.assertEqual(self.dest.read_bytes(), before)


class HeavyOrdnanceRegistration(unittest.TestCase):
    def test_uses_shared_origin(self):
        games = package.GAMES
        self.assertEqual(games["heavy-ordnance"]["connect"], games["dans-grove"]["connect"])
