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

    def git(self, *args, status=0):
        result = subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, status, f"git {' '.join(args)}\n{result.stdout}{result.stderr}")
        return result.stdout.strip()

    def commit_file(self, name, text, message):
        (self.repo / name).write_text(text + "\n", encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD")

    def add_file(self, name):
        return self.commit_file(name, name, f"Add {name}")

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

    def contents(self, ref="HEAD"):
        return {name: self.git("show", f"{ref}:{name}") for name in self.files(ref)}

    def plain_hop(self):
        self.git("checkout", "-B", "trial", "main")
        self.hop("source")

    def hop_after_repair(self, through, allow_no_op=False):
        self.repair("main", through, allow_no_op=allow_no_op)
        self.hop("source")

    def assert_source_hop(self, settled, conflicts=()):
        # Hop the source onto the current branch. "settled" is every file that
        # the merge leaves without a conflict, with its text.
        self.git("merge", "--no-ff", "-m", "Merge hop", "source", status=1 if conflicts else 0)
        unmerged = set(self.git("diff", "--name-only", "--diff-filter=U").splitlines())
        names = set(self.git("ls-files").splitlines()) - unmerged
        found = {name: self.git("show", f":{name}") for name in names}
        if unmerged:
            self.git("merge", "--abort")
        self.assertEqual(unmerged, set(conflicts))
        self.assertEqual(found, settled)

    def assert_repair_through_source_tip_skips_new_work(self):
        # The hop finds nothing left to merge: the source counts as merged,
        # and the target's files stay as they were, without "new".
        self.hop_after_repair(self.git("rev-parse", "source"))
        self.git("merge-base", "--is-ancestor", "source", "HEAD")
        self.assertIn("new", self.files("source"))
        self.assertNotIn("new", self.files())
        self.assertEqual(self.tree("HEAD"), self.tree("main"))

    def repair(self, target, through, allow_no_op=False):
        # Each trial starts from the same target. A caller allows
        # a no-op only where the target may already contain the commit.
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

    def retire_then_advance(self):
        # The target drops a file it took, then the source adds new work.
        self.git("checkout", "main")
        self.remove_file("retired")
        self.git("checkout", "source")
        self.add_file("new")

    def linear_source_with_merged_hops(self):
        self.git("checkout", "-b", "source")
        self.add_file("keep")
        self.git("checkout", "main")
        self.hop("source")
        self.git("checkout", "source")
        last_taken = self.add_file("retired")
        self.git("checkout", "main")
        self.hop("source")
        self.retire_then_advance()
        return last_taken

    def squashed_hop_with_resolved_conflict(self):
        self.git("checkout", "-b", "source")
        self.commit_file("base", "source", "Edit base on the source")
        self.add_file("keep")
        taken = self.add_file("retired")
        self.git("checkout", "main")
        self.commit_file("base", "target", "Edit base on the target")
        self.git("checkout", "-b", "hop-branch", taken)
        self.git("merge", "main", status=1)
        head = self.commit_file("base", "resolved", "Merge main into hop-branch")
        self.git("checkout", "main")
        self.squash("hop-branch")
        self.retire_then_advance()
        return head, taken

    def squashed_sync_branch(self):
        self.git("checkout", "-b", "source")
        self.add_file("keep")
        taken = self.add_file("retired")
        self.git("checkout", "main")
        self.add_file("own")
        self.git("checkout", "-b", "sync-branch")
        self.hop("source")
        head = self.git("rev-parse", "HEAD")
        self.git("checkout", "main")
        self.squash("sync-branch")
        self.retire_then_advance()
        return head, taken

    def rebase_merged_hop(self):
        self.git("checkout", "-b", "source")
        first = self.add_file("keep")
        last = self.add_file("retired")
        self.git("checkout", "main")
        # The target's own commit gives each copy a different parent, and so a new ID.
        self.add_file("own")
        self.git("cherry-pick", first, last)
        self.retire_then_advance()
        return first, last

    def source_rewritten_after_hop(self, take, keep="keep", retired="retired"):
        # "take" is how the target took the hop: self.hop or self.squash.
        # "keep" and "retired" are the texts that the rewrite gives those files.
        root = self.git("rev-parse", "main")
        self.git("checkout", "-B", "source")
        self.add_file("keep")
        old = self.add_file("retired")
        self.git("checkout", "main")
        take("source")
        self.git("checkout", "-B", "source", root)
        self.commit_file("keep", keep, "Add keep (rewritten)")
        twin = self.commit_file("retired", retired, "Add retired (rewritten)")
        self.retire_then_advance()
        return old, twin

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

        self.hop_after_repair(last_taken)
        self.assertEqual(self.tree("HEAD"), expected_tree)

    def test_wrong_repairs_restore_deleted_work_or_skip_new_work(self):
        first, _, first_unseen = self.two_squashed_hops()
        with self.subTest(repair="too early"):
            self.hop_after_repair(first)
            self.assertEqual(self.files(), {"base", "keep", "retired", "new", "latest"})
            self.assertEqual(self.git("show", "HEAD:retired"), "retired")

        with self.subTest(repair="too late"):
            self.hop_after_repair(first_unseen)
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

    def test_plain_hop_is_right_when_earlier_hops_were_merge_commits(self):
        last_taken = self.linear_source_with_merged_hops()
        self.assertEqual(self.git("merge-base", "main", "source"), last_taken)
        right = {"base": "base", "keep": "keep", "new": "new"}
        self.plain_hop()
        self.assertEqual(self.contents(), right)

        with self.subTest(repair="through the last source commit a hop brought"):
            self.hop_after_repair(last_taken, allow_no_op=True)
            self.assertEqual(self.git("rev-parse", "repair"), self.git("rev-parse", "main"))
            self.assertEqual(self.contents(), right)

        with self.subTest(repair="through the source tip"):
            self.assert_repair_through_source_tip_skips_new_work()

    def test_repair_after_a_squashed_hop_with_a_resolved_conflict(self):
        head, taken = self.squashed_hop_with_resolved_conflict()
        self.assertEqual(self.git("rev-parse", f"{head}^1"), taken)
        self.git("merge-base", "--is-ancestor", f"{head}^2", "main")

        with self.subTest(repair="none"):
            self.git("checkout", "-B", "trial", "main")
            self.git("merge", "--no-ff", "-m", "Merge hop", "source", status=1)
            self.assertEqual(self.git("diff", "--name-only", "--diff-filter=U"), "base")
            # Resolve the same conflict the same way again.
            self.commit_file("base", "resolved", "Merge hop")
            self.assertEqual(
                self.contents(), {"base": "resolved", "keep": "keep", "retired": "retired", "new": "new"},
            )

        for name, through in (("the merge head", head), ("the source commit it merged", taken)):
            with self.subTest(repair=f"through {name}"):
                self.hop_after_repair(through)
                self.assertEqual(self.contents(), {"base": "resolved", "keep": "keep", "new": "new"})

        with self.subTest(repair="through the source tip"):
            self.assert_repair_through_source_tip_skips_new_work()

    def test_repair_after_a_squashed_sync_branch(self):
        head, taken = self.squashed_sync_branch()
        self.git("merge-base", "--is-ancestor", f"{head}^1", "main")
        self.assertEqual(self.git("rev-parse", f"{head}^2"), taken)
        right = {"base": "base", "own": "own", "keep": "keep", "new": "new"}

        with self.subTest(repair="none"):
            self.plain_hop()
            self.assertEqual(self.contents(), {**right, "retired": "retired"})

        for name, through in (("the merge head", head), ("the source commit it merged", taken)):
            with self.subTest(repair=f"through {name}"):
                self.hop_after_repair(through)
                self.assertEqual(self.contents(), right)

        with self.subTest(repair="through the source tip"):
            self.assert_repair_through_source_tip_skips_new_work()

    def test_repair_after_a_rebase_merged_hop(self):
        first, last = self.rebase_merged_hop()
        tip = self.git("rev-parse", "source")
        self.assertEqual(
            self.git("cherry", "main", "source").splitlines(), [f"- {first}", f"- {last}", f"+ {tip}"],
        )
        right = {"base": "base", "own": "own", "keep": "keep", "new": "new"}

        with self.subTest(repair="none"):
            self.plain_hop()
            self.assertEqual(self.contents(), {**right, "retired": "retired"})

        with self.subTest(repair="through the first copied commit"):
            self.hop_after_repair(first)
            self.assertEqual(self.contents(), {**right, "retired": "retired"})

        with self.subTest(repair="through the last copied commit"):
            self.hop_after_repair(last)
            self.assertEqual(self.contents(), right)

        with self.subTest(repair="through the source tip"):
            self.assert_repair_through_source_tip_skips_new_work()

    def test_outcomes_when_the_source_was_rewritten_after_a_hop(self):
        # This records what each candidate does. It names none as the right one.
        # "plain" is what a plain hop settles, and "conflicts" is what it does not.
        root = self.git("rev-parse", "main")
        variants = {
            "same content after a merged hop": {
                "take": self.hop,
                "rewrite": {"keep": "keep", "retired": "retired"},
                "old_is_in_target": True,
                "plain": {"base": "base", "keep": "keep", "retired": "retired", "new": "new"},
                "conflicts": (),
            },
            "changed text in the deleted file after a squashed hop": {
                "take": self.squash,
                "rewrite": {"keep": "keep", "retired": "retired, reworded"},
                "old_is_in_target": False,
                "plain": {"base": "base", "keep": "keep", "retired": "retired, reworded", "new": "new"},
                "conflicts": (),
            },
            "changed text in a kept file after a squashed hop": {
                "take": self.squash,
                "rewrite": {"keep": "keep, reworded", "retired": "retired"},
                "old_is_in_target": False,
                "plain": {"base": "base", "retired": "retired", "new": "new"},
                "conflicts": ("keep",),
            },
        }
        for name, variant in variants.items():
            with self.subTest(variant=name):
                old_is_in_target = variant["old_is_in_target"]
                # Force, so that a merge a failed variant left open does not stop this one.
                self.git("checkout", "--force", "-B", "main", root)
                old, twin = self.source_rewritten_after_hop(variant["take"], **variant["rewrite"])
                self.git("merge-base", "--is-ancestor", old, "source", status=1)
                self.git("merge-base", "--is-ancestor", old, "main", status=0 if old_is_in_target else 1)
                self.assertEqual(self.contents(old), {"base": "base", "keep": "keep", "retired": "retired"})
                self.assertEqual(self.contents(twin), {"base": "base", **variant["rewrite"]})

                self.git("checkout", "-B", "trial", "main")
                self.assert_source_hop(variant["plain"], variant["conflicts"])

                # A repair through the old commit leaves the hop's outcome as it was.
                self.repair("main", old, allow_no_op=old_is_in_target)
                if old_is_in_target:
                    self.assertEqual(self.git("rev-parse", "repair"), self.git("rev-parse", "main"))
                self.assert_source_hop(variant["plain"], variant["conflicts"])

                # A repair through the rewritten twin keeps the deletion, and the
                # target's own text of "keep" even where the rewrite changed it.
                self.repair("main", twin)
                self.assert_source_hop({"base": "base", "keep": "keep", "new": "new"})
                self.git("merge-base", "--is-ancestor", "source", "HEAD")

                self.assert_repair_through_source_tip_skips_new_work()
