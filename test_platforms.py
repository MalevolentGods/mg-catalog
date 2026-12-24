import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import package
import plugins
import publish


class PlatformReleases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.root = Path.cwd()
        Path('docs').mkdir()
        Path('holds.json').write_text('{}')
        Path('host-results.json').write_text('[]')

    def test_game_builds(self):
        mac, win = Path('mac'), Path('win')
        exe = mac/'Example.app/Contents/MacOS/Example'
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'game')
        win.mkdir()
        (win/'Example.exe').write_bytes(b'game')
        with patch.dict(package.GAMES, {'example': {'name': 'Example'}}), \
                patch.object(package, 'sign', side_effect=lambda _, data, *_args: package.encode(data)):
            with self.assertRaises(ValueError):
                package.release('example', 'v1.0.0', None, win, Path('bad'), None)
            for a, b in [(mac, None), (None, win), (mac, win), (None, None)]:
                if b:
                    package.GAMES['example']['exe'] = 'Example.exe'
                out = Path(f'{a}-{b}')
                if not (a or b):
                    with self.assertRaises(ValueError):
                        package.release('example', 'v1.0.0', a, b, out, None)
                    self.assertFalse((out/'mg-release.json').exists())
                    continue
                package.release('example', 'v1.0.0', a, b, out, None)
                data = json.loads((out/'mg-release.json').read_text())
                self.assertEqual([r['target'] for r in data['builds']],
                                 [t for t, folder in zip(publish.TARGETS, (a, b)) if folder])

    def test_detection(self):
        patterns = {'mac': ('*macOS*.zip', '*macOS*.dmg'), 'windows': ('*Windows*x64*.zip',)}
        for name in ('mg-macOS.zip', 'Example-macOS-source.zip'):
            Path(name).touch()
        with self.assertRaises(ValueError):
            package.sources(self.root, patterns)
        for name in ('Example-macOS.dmg', 'Example-Windows-x64.zip'):
            Path(name).touch()
        self.assertEqual(set(package.sources(self.root, patterns)), {'mac', 'windows'})
        Path('Example-macOS.zip').touch()
        with self.assertRaises(ValueError):
            package.sources(self.root, patterns)

    def test_plugin_publication(self):
        for mac, win in [(False, True), (True, False), (True, True), (False, False)]:
            with self.subTest(mac=mac, win=win):
                self.publish_plugins(mac, win)

    def publish_plugins(self, mac, win):
        folder = Path(f'files-{mac}-{win}')
        folder.mkdir()
        out = folder/'out'
        if mac:
            binary = bytearray(56)
            struct.pack_into('<II', binary, 0, 0xfeedfacf, 0x100000c)
            struct.pack_into('<I', binary, 16, 1)
            struct.pack_into('<IIII', binary, 32, 50, 24, 1, 14 << 16)
            with zipfile.ZipFile(folder/'Cumulus-Mac.zip', 'w') as z:
                z.writestr('Cumulus.vst3/Contents/MacOS/Cumulus', binary)
        if win:
            binary = bytearray(128)
            binary[:2] = b'MZ'
            binary[60] = 80
            binary[80:86] = b'PE\0\0\x64\x86'
            with zipfile.ZipFile(folder/'Cumulus-Windows.zip', 'w') as z:
                z.writestr('Cumulus.vst3', binary)
        product = plugins.REGISTRY['cumulus']
        releases = []
        def read(url, *_):
            if '/releases?' in url:
                return package.encode(releases)
            if '/download/' in url:
                return (out/url.split('/')[-1]).read_bytes()
            return package.encode({'id': product['number']})

        with patch.object(plugins, 'REGISTRY', {'cumulus': product}), \
                patch.object(plugins, 'read', side_effect=read), \
                patch.object(plugins, 'verify', side_effect=lambda _, data, kind: data), \
                patch.object(plugins, 'sign', side_effect=lambda _, data, *_args: package.encode(data)):
            if mac or win:
                data = plugins.pack('cumulus', 'v1.0.0', folder, out, None, b'license')
                assets = [dict(name=p.name, size=p.stat().st_size, digest='sha256:'+package.sha(p.read_bytes()))
                          for p in out.iterdir()]
                releases.append(dict(tag_name='v1.0.0', id=1, assets=assets, draft=False, prerelease=False))
                with zipfile.ZipFile(out/'mg-vst3-notices.zip') as z:
                    self.assertEqual(set(z.namelist()), {b['package']['target']+'/LICENSE' for b in data['builds']})
            dest = Path('docs/plugins.json')
            dest.unlink(missing_ok=True)
            plugins.reconcile_plugins(None)
            first = dest.read_bytes()
            plugins.reconcile_plugins(None)
            self.assertEqual(first, dest.read_bytes())
            feed = json.loads(first)
            self.assertEqual(len(feed['plugins']), int(mac and win))
            item, = feed['plugins'] + feed['additionalPlugins']
            self.assertEqual(len(item.get('platformVersions', [])), int(mac != win))
            self.assertEqual(len(publish.prior_releases([item])), int(mac or win))

            if mac or win:
                target = publish.TARGETS[0 if mac else 1]
                evidence = dict(id='cumulus', tag='v1.0.0', target=target, archiveSha256='0' * 64,
                                host='Example', hostVersion='1', os='fixture', scope='smoke',
                                outcome='pass', reference='fixture', reviewer='fixture')
                Path('host-results.json').write_bytes(package.encode([evidence]))
                with self.assertRaises(ValueError):
                    plugins.reconcile_plugins(None)
                self.assertEqual(dest.read_bytes(), first)
                Path('host-results.json').write_text('[]')

    def test_mixed_history_and_invalid_targets(self):
        dual = dict(tag='v1.0.0', builds=[{}, {}])
        single = dict(tag='v2.0.0', builds=[{}])
        row = publish.catalog_versions([single, dual])
        self.assertEqual(row['versions'], [dual])
        self.assertEqual(row['platformVersions'], [single])
        self.assertEqual(len(publish.prior_releases([dict(id='game', **row)])), 2)
        for targets in ([], ['other'], ['darwin-aarch64'] * 2):
            with self.assertRaises(ValueError):
                publish.check_targets(targets)

    def test_corrupt_plugin_does_not_sign(self):
        Path('Example-mac.zip').write_bytes(b'corrupt')
        with patch.object(plugins, 'sign') as sign, self.assertRaises(zipfile.BadZipFile):
            plugins.pack('cumulus', 'v1.0.0', self.root, Path('out'), None, b'license')
        sign.assert_not_called()
