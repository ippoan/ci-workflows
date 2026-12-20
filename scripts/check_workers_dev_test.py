#!/usr/bin/env python3
"""check_workers_dev.py のテスト: python3 scripts/check_workers_dev_test.py"""

import os
import subprocess
import sys
import tempfile
import unittest

import check_workers_dev as c


def names(path, text):
    return [v[0] for v in c.violations(c.parse(path, text))]


class Violations(unittest.TestCase):
    def test_explicit_false_is_inherited(self):
        self.assertEqual(names("wrangler.toml", 'name="a"\nworkers_dev=false\n[env.staging]\n'), [])

    def test_missing_is_violation_even_with_routes(self):
        self.assertEqual(names("wrangler.toml", 'name="a"\nroutes=["x/*"]\n'), ["a"])

    def test_env_true_overrides_top_false(self):
        self.assertEqual(names("wrangler.toml", 'name="a"\nworkers_dev=false\n[env.dev]\nworkers_dev=true\n'), ["a-dev"])

    def test_env_custom_name_and_allowed(self):
        t = 'name="alc-vein"\nworkers_dev=false\n[env.staging]\nworkers_dev=true\n[env.x]\nname="y"\nworkers_dev=true\n'
        self.assertEqual(names("wrangler.toml", t), ["y"])

    def test_jsonc(self):
        t = '{ // c\n "name": "a", /* "workers_dev": false */ "main": "https://x//y,}",\n "workers_dev": false,\n}'
        self.assertEqual(names("wrangler.jsonc", t), [])
        self.assertEqual(names("wrangler.jsonc", t.replace('"workers_dev": false,\n}', "}")), ["a"])

    def test_string_false_is_violation(self):
        self.assertEqual(names("wrangler.toml", 'name="a"\nworkers_dev="false"\n'), ["a"])

    def test_pages_is_skipped(self):
        self.assertEqual(names("wrangler.toml", 'name="a"\npages_build_output_dir="dist"\n'), [])


class ChangedFiles(unittest.TestCase):
    def test_only_changed_files_fail(self):
        with tempfile.TemporaryDirectory() as d:
            def git(*a):
                return subprocess.run(
                    ["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                    check=True, capture_output=True, text=True).stdout.strip()

            def commit(path, text):
                os.makedirs(os.path.dirname(os.path.join(d, path)) or d, exist_ok=True)
                with open(os.path.join(d, path), "w") as f:
                    f.write(text)
                git("add", "-A")
                git("commit", "-qm", "x", "--no-verify")
                return git("rev-parse", "HEAD")

            def run(base):
                return subprocess.run([sys.executable, c.__file__, base, d], capture_output=True, text=True)

            git("init", "-q")
            base = commit("old/wrangler.toml", 'name="old"\n')
            commit("README.md", "x")
            r = run(base)
            self.assertEqual((r.returncode, "::warning file=old/" in r.stdout), (0, True), r.stdout + r.stderr)
            self.assertEqual(run("--all").returncode, 1)
            commit("new/wrangler.toml", 'name="new"\n')
            r = run(base)
            self.assertEqual((r.returncode, "::error file=new/" in r.stdout), (1, True), r.stdout)
            commit("new/wrangler.toml", 'name="new"\nworkers_dev=false\n')
            self.assertEqual(run(base).returncode, 0)
            commit("new/wrangler.toml", "name=\n")
            self.assertEqual(run(base).returncode, 1)


if __name__ == "__main__":
    unittest.main()
