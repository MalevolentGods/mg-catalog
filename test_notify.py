import json
import os
import unittest
from unittest.mock import Mock, patch
from notify import notify as n


class Notification(unittest.TestCase):
    def test_gate(self):
        repo = 'MalevolentGods/lattice-vst'
        tag = 'v0.2.1'
        release = dict(tag_name=tag, draft=True, assets=[])
        self.assertFalse(n.ready(repo, tag, release))
        release['draft'] = False
        self.assertFalse(n.ready('oberones/AegeanCities', tag, release, True))
        with self.assertRaises(KeyError):
            n.ready(repo, tag, release)
        def asset(name):
            return dict(id=1, name=name, state='uploaded', digest='sha256:abc', size=2)
        release['assets'] = [asset('mg-plugin.json'), asset('mg-vst3-notices.zip')]
        data = dict(id='lattice', tag=tag, notices='abc', builds=[])
        with patch.object(n.subprocess, 'check_output', return_value=b'{}'), patch.object(n, 'verify', return_value=data):
            for target in n.plugins.TARGETS:
                data['builds'].append(dict(package=dict(target=target, archiveBytes=2,
                    archiveSha256='abc', parts=[dict(assetName=target, bytes=2)])))
                with self.assertRaises(KeyError):
                    n.ready(repo, tag, release)
                release['assets'].append(asset(target))
                self.assertTrue(n.ready(repo, tag, release))
            release['assets'][-1]['digest'] = 'sha256:bad'
            with self.assertRaises(ValueError):
                n.ready(repo, tag, release)

    @patch.dict(os.environ, GH_TOKEN='fixture')
    def test_dispatch(self):
        def send(responses, local=False):
            with patch.object(n.http.client, 'HTTPSConnection') as client, patch.object(n.time, 'sleep') as sleep:
                connection = client.return_value
                connection.getresponse.side_effect = responses
                n.dispatch('oberones/AegeanCities', 'v1.1.2', local)
                return connection.request.call_args.args, sleep
        def response(status, **headers):
            return Mock(status=status, getheader=headers.get)
        args, sleep = send([TimeoutError(), response(503), response(429, **{'Retry-After':'6'}), response(204)])
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4, 6])
        self.assertEqual(args[1], '/repos/MalevolentGods/mg-catalog/actions/workflows/catalog.yml/dispatches')
        self.assertEqual(json.loads(args[2]), {'ref':'main'})
        args, _ = send([response(200)], True)
        self.assertEqual(json.loads(args[2]), {'ref':'main', 'inputs':{'tag':'v1.1.2'}})
        with self.assertRaisesRegex(RuntimeError, '401'):
            send([response(401)])
        with self.assertRaisesRegex(RuntimeError, 'rerun notification'):
            send([TimeoutError()] * 4)

    def test_ref_guard(self):
        with patch.dict(os.environ, MODE='publish', GITHUB_REPOSITORY='oberones/AegeanCities',
                        TAG='v1.1.2', GITHUB_REF='refs/tags/v1.1.2'):
            with self.assertRaises(ValueError):
                n.main('check')
