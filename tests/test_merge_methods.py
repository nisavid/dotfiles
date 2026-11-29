"""Exercise the shared Merge Methods rule on small, real Git histories."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class MergeMethodsTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name) / "repo"
        self.repo.mkdir()
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": scratch.name,
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
        self.git("init", "-b", "main", "--template=")
        self.add_file("base")

    def git(self, *args):
        result = subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, 0, f"git {' '.join(args)}\n{result.stdout}{result.stderr}")
        return result.stdout.strip()

    def add_file(self, name):
        (self.repo / name).write_text(name + "\n", encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-m", f"Add {name}")
        return self.git("rev-parse", "HEAD")

    def remove_file(self, name):
        self.git("rm", "--", name)
        self.git("commit", "-m", f"Remove {name}")

    def squash(self, source):
        self.git("merge", "--squash", source)
        self.git("commit", "-m", f"Squash {source}")

    def hop(self, source):
        self.git("merge", "--no-ff", "-m", "Merge hop", source)

    def tree(self, ref):
        return self.git("rev-parse", f"{ref}^{{tree}}")

    def files(self, ref="HEAD"):
        return set(self.git("ls-tree", "--name-only", ref).splitlines())

    def repair(self, target, through, allow_no_op=False):
        # Each trial starts from the same target. Only the exhaustive trial
        # allows a no-op through a commit the target already contains.
        self.git("checkout", "-B", "trial", target)
        self.git("checkout", "-B", "repair", "trial")
        self.git("merge", "-s", "ours", "-m", "Record source ancestry", through)
        self.assertEqual(self.tree("repair"), self.tree(target))
        self.git("merge-base", "--is-ancestor", through, "repair")
        self.git("checkout", "trial")
        self.hop("repair")
        self.assertEqual(self.tree("trial"), self.tree(target))
        target_tip = self.git("rev-parse", target)
        repair_tip = self.git("rev-parse", "repair")
        if not allow_no_op:
            self.assertNotEqual(repair_tip, target_tip)
        if repair_tip != target_tip:
            self.assertEqual(self.git("show", "-s", "--format=%P", "repair"), f"{target_tip} {through}")
            self.assertEqual(self.git("show", "-s", "--format=%P", "trial"), f"{target_tip} {repair_tip}")

    def two_squashed_hops(self):
        self.git("checkout", "-b", "source")
        first = self.add_file("keep")
        last_taken = self.add_file("retired")
        self.git("checkout", "main")
        self.squash(first)
        self.squash(last_taken)
        self.remove_file("retired")
        self.git("checkout", "source")
        first_unseen = self.add_file("new")
        self.add_file("latest")
        return first, last_taken, first_unseen

    def test_repair_through_last_squash_preserves_the_target_deletion(self):
        _, last_taken, _ = self.two_squashed_hops()
        # Give the target's files one parent, the last source state it took.
        # A normal merge now computes the three-way result with that base.
        expected_target = self.git(
            "commit-tree", self.tree("main"), "-p", last_taken, "-m", "Target files on the last squash base",
        )
        self.git("checkout", "--detach", expected_target)
        self.assertEqual(self.git("merge-base", "HEAD", "source"), last_taken)
        self.hop("source")
        expected_tree = self.tree("HEAD")
        self.assertEqual(self.files(), {"base", "keep", "new", "latest"})

        self.repair("main", last_taken)
        self.hop("source")
        self.assertEqual(self.tree("HEAD"), expected_tree)

    def test_wrong_repairs_restore_deleted_work_or_skip_new_work(self):
        first, _, first_unseen = self.two_squashed_hops()
        with self.subTest(repair="too early"):
            self.repair("main", first)
            self.hop("source")
            self.assertEqual(self.files(), {"base", "keep", "retired", "new", "latest"})
            self.assertEqual(self.git("show", "HEAD:retired"), "retired")

        with self.subTest(repair="too late"):
            self.repair("main", first_unseen)
            self.hop("source")
            self.git("merge-base", "--is-ancestor", first_unseen, "HEAD")
            self.assertEqual(self.files(), {"base", "keep", "latest"})

    def test_no_repair_commit_preserves_both_the_hotfix_and_the_deletion(self):
        self.git("checkout", "-b", "develop")
        self.add_file("retired")
        self.git("checkout", "main")
        hotfix = self.add_file("hotfix")
        self.squash("develop")
        self.git("checkout", "develop")
        self.remove_file("retired")
        self.git("checkout", "main")
        self.add_file("latest")
        self.assertNotIn("retired", self.files("develop"))
        self.assertIn("hotfix", self.files("main"))

        # Freeze the entire history before any trial adds its own commits.
        candidates = self.git("rev-list", "--all").splitlines()
        self.assertIn(self.git("rev-parse", "develop"), candidates)
        self.assertIn(self.git("rev-parse", "main"), candidates)
        for commit in candidates:
            with self.subTest(through=commit):
                self.repair("develop", commit, allow_no_op=True)
                self.hop("main")
                self.git("merge-base", "--is-ancestor", hotfix, "HEAD")
                files = self.files()
                self.assertTrue("retired" in files or "hotfix" not in files, files)

    def test_plain_hop_restores_a_file_from_a_squashed_local_pull_request(self):
        self.git("branch", "source")
        self.git("checkout", "-b", "feature")
        feature = self.add_file("feature-file")
        self.git("checkout", "main")
        self.squash("feature")
        self.git("checkout", "source")
        self.hop("feature")
        self.git("checkout", "main")
        self.remove_file("feature-file")
        self.assertNotIn("feature-file", self.files())
        self.git("merge-base", "--is-ancestor", feature, "source")
        self.hop("source")
        self.assertEqual(self.git("ls-tree", "HEAD", "feature-file"), self.git("ls-tree", "feature", "feature-file"))

    def test_plain_reverse_hop_restores_a_file_first_added_on_main(self):
        self.git("branch", "release")
        original = self.add_file("retired")
        self.git("checkout", "release")
        self.squash("main")
        self.git("checkout", "main")
        self.remove_file("retired")
        self.assertNotIn("retired", self.files())
        self.hop("release")
        self.assertEqual(self.git("ls-tree", "HEAD", "retired"), self.git("ls-tree", original, "retired"))
