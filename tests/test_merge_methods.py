"""Show, on small real Git histories, what the shared Merge Methods rule guards against."""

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

    def write(self, name, lines, message):
        (self.repo / name).write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-m", message)

    def lines(self, name):
        return self.git("show", f"HEAD:{name}").splitlines()

    def merge(self, source):
        self.git("merge", "--no-ff", "-m", f"Merge {source}", source)

    def added_by(self, before, after):
        """Paths the merge result has that the target did not."""
        return set(self.git("diff", "--no-renames", "--name-only", "--diff-filter=A", before, after).splitlines())

    def files(self):
        return set(self.git("ls-tree", "--name-only", "HEAD").splitlines())

    def squashed_sync_then_target_deletion(self):
        self.git("checkout", "-b", "source")
        self.add_file("keep")
        self.add_file("retired")
        self.git("checkout", "main")
        self.squash("source")
        self.remove_file("retired")
        self.git("checkout", "source")
        self.add_file("new")
        self.git("checkout", "main")

    def test_plain_hop_is_right_when_earlier_hops_were_merge_commits(self):
        self.git("checkout", "-b", "source")
        self.add_file("keep")
        self.git("checkout", "main")
        self.merge("source")
        self.git("checkout", "source")
        last_taken = self.add_file("retired")
        self.git("checkout", "main")
        self.merge("source")
        self.remove_file("retired")
        self.git("checkout", "source")
        self.add_file("new")
        self.git("checkout", "main")
        self.assertEqual(self.git("merge-base", "main", "source"), last_taken)
        self.merge("source")
        self.assertEqual(self.files(), {"base", "keep", "new"})

    def test_putting_a_removal_back_in_the_hop_holds_through_the_next_hop(self):
        self.squashed_sync_then_target_deletion()
        target = self.git("rev-parse", "main")
        self.merge("source")
        # Comparing the merge result with the target shows what came back.
        self.assertEqual(self.added_by(target, "HEAD"), {"new", "retired"})
        self.remove_file("retired")
        self.assertEqual(self.files(), {"base", "keep", "new"})

        self.git("checkout", "source")
        self.add_file("later")
        self.git("checkout", "main")
        target = self.git("rev-parse", "main")
        self.merge("source")
        self.assertEqual(self.added_by(target, "HEAD"), {"later"})
        self.assertEqual(self.files(), {"base", "keep", "new", "later"})

    def test_a_removal_that_lands_after_the_comparison_returns(self):
        self.git("checkout", "-b", "source")
        self.add_file("keep")
        self.add_file("retired")
        self.git("checkout", "main")
        self.squash("source")
        self.git("checkout", "source")
        self.add_file("new")
        self.git("checkout", "main")

        def merge_result(target):
            self.git("checkout", "-B", "trial", target)
            self.merge("source")
            return self.added_by(target, "HEAD")

        compared = self.git("rev-parse", "main")
        self.assertEqual(merge_result(compared), {"new"})
        self.git("checkout", "main")
        self.remove_file("retired")
        # The first comparison is stale: only a second one shows the return.
        self.assertEqual(merge_result(self.git("rev-parse", "main")), {"new", "retired"})

    def test_a_removed_line_returns_when_the_source_moves_it(self):
        # No squash anywhere: every earlier hop was a merge commit.
        self.write("a", ["alpha", "setting = 1", "omega"], "Add a")
        self.write("b", ["one", "two"], "Add b")
        self.git("branch", "source")
        self.write("a", ["alpha", "omega"], "Target removes the setting")
        self.git("checkout", "source")
        self.add_file("upstream-work")
        self.git("checkout", "main")
        self.merge("source")
        self.assertNotIn("setting = 1", self.lines("a") + self.lines("b"))

        self.git("checkout", "source")
        self.write("a", ["alpha", "omega"], "Source moves the setting out of a")
        self.write("b", ["one", "two", "setting = 1"], "Source moves the setting into b")
        self.git("checkout", "main")
        target = self.git("rev-parse", "main")
        self.merge("source")
        # The merge is clean, and the setting the target removed is back.
        self.assertIn("setting = 1", self.lines("b"))
        self.assertIn("+setting = 1", self.git("diff", target, "HEAD").splitlines())
        self.write("b", ["one", "two"], "Put the removal back")

        self.git("checkout", "source")
        self.add_file("more-upstream-work")
        self.git("checkout", "main")
        self.merge("source")
        self.assertNotIn("setting = 1", self.lines("a") + self.lines("b"))
        self.assertIn("more-upstream-work", self.files())

    def test_plain_merge_restores_a_file_from_a_squashed_local_pull_request(self):
        self.git("branch", "source")
        self.git("checkout", "-b", "feature")
        feature = self.add_file("feature-file")
        self.git("checkout", "main")
        self.squash("feature")
        self.git("checkout", "source")
        self.merge("feature")
        self.git("checkout", "main")
        self.remove_file("feature-file")
        self.assertNotIn("feature-file", self.files())
        self.git("merge-base", "--is-ancestor", feature, "source")
        self.merge("source")
        self.assertEqual(self.git("ls-tree", "HEAD", "feature-file"), self.git("ls-tree", "feature", "feature-file"))

    def test_plain_merge_restores_a_file_first_added_on_main(self):
        self.git("branch", "release")
        original = self.add_file("retired")
        self.git("checkout", "release")
        self.squash("main")
        self.git("checkout", "main")
        self.remove_file("retired")
        self.assertNotIn("retired", self.files())
        self.merge("release")
        self.assertEqual(self.git("ls-tree", "HEAD", "retired"), self.git("ls-tree", original, "retired"))
