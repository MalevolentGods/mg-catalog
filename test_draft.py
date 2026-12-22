import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import product
import publish


class DraftPackaging(unittest.TestCase):
    def run_action(self, draft, mode=None, signed=False):
        env = dict(GITHUB_REPOSITORY="MalevolentGods/dans-grove-releases",
                   GITHUB_REF_NAME="v1.0.0", GITHUB_REF_TYPE="tag", MG_KEY="test")
        if mode is not None:
            env["MG_DRAFT_ONLY"] = mode
        info = dict(isDraft=draft, assets=[dict(name="mg-release.json")] if signed else [])
        calls = []

        def run(args, check):
            calls.append(args)
            if args[2] == "download":
                folder = Path(args[args.index("-D") + 1])
                (folder / "Dans-Grove-v1.0.0-Windows-x64.zip").touch()
            elif args[0] == "ditto":
                (args[-1] / "Dan's Grove.exe").write_bytes(b"test")

        with patch.dict(os.environ, env, clear=True), \
                patch.object(product.subprocess, "check_output", return_value=json.dumps(info)), \
                patch.object(product.subprocess, "run", side_effect=run), \
                patch("package.sign", return_value=b"test"):
            product.main()
        return [args[-1].name for args in calls if args[2] == "upload"]

    def test_draft_is_opt_in_and_descriptor_is_last(self):
        expected = ["mg-dans-grove-v1.0.0-windows.zip", "mg-release.json"]
        self.assertEqual(self.run_action(True, "true"), expected)
        self.assertEqual(self.run_action(False), expected)
        self.assertEqual(self.run_action(True), [])
        self.assertEqual(self.run_action(True, "true", signed=True), [])

    def test_draft_only_refuses_published_release(self):
        with self.assertRaises(ValueError):
            self.run_action(False, "true")

    def test_draft_is_not_listed(self):
        release = dict(tag_name="v1.0.0", draft=True, assets=[dict(name="mg-release.json")])
        self.assertIsNone(publish.listing("dans-grove", {}, release, None))
