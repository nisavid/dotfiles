import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "lib" / "plugin-sync"))
from archive_compare import compare_archive


class ArchiveComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = self.root / "store"
        self.bundle = self.store / "example.zip"
        self.installed = self.root / "installed"
        self.store.mkdir()
        self.installed.mkdir()

    def make_archive(self, members):
        with zipfile.ZipFile(self.bundle, "w") as archive:
            for name, content in members:
                archive.writestr(name, content)

    def write_local(self, name, content):
        path = self.installed / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def compare(self):
        return compare_archive(self.store, "example.zip", self.installed)

    def test_compares_files_under_the_packaged_plugin_root(self):
        files = [(".claude-plugin/plugin.json", b"{}"), ("code/sample", b"demo")]
        self.make_archive([("bundle/" + name, content) for name, content in files])
        for name, content in files:
            self.write_local(name, content)
        self.assertEqual(self.compare(), {})

    def test_only_extra_bytecode_in_a_cache_directory_is_ignored(self):
        self.make_archive([
            ("changed", b"original"), ("gone", b"missing"),
            ("__pycache__/packaged.pyc", b"packaged"),
        ])
        self.write_local("changed", b"modified")
        self.write_local("new", b"extra")
        self.write_local("sub/__pycache__/sample.cpython-313.pyc", b"generated")
        self.write_local("sub/__pycache__/note", b"extra")
        self.write_local("__pycache__/packaged.pyc", b"modified")
        self.assertEqual(self.compare(), {
            "missing": ["gone"], "extra": ["new", "sub/__pycache__/note"],
            "changed": ["__pycache__/packaged.pyc", "changed"],
        })

    def test_ambiguous_member_names_and_non_file_objects_fail_the_comparison(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        malformed = [
            ["a", "a"], ["a", "a/b"], ["a/b", "a"], ["a", "a/"],
            ["top/.claude-plugin/plugin.json", "other/data"],
            ["a/.claude-plugin/plugin.json", "b/.claude-plugin/plugin.json"],
            ["/absolute"], ["../outside"], ["./file"], ["a//b"], ["a\\b"],
            ["Q:/outside"], [link], [],
        ]
        import warnings
        for names in malformed:
            with self.subTest(names=names), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.make_archive((name, b"") for name in names)
                with self.assertRaises(ValueError):
                    self.compare()

    def test_store_and_installation_must_supply_readable_plain_files(self):
        self.make_archive([("payload", b"abc")])
        self.write_local("payload", b"abc")
        (self.installed / "alias").symlink_to(self.installed / "payload")
        with self.assertRaises((ValueError, OSError)):
            self.compare()
        (self.installed / "alias").unlink()
        (self.root / "redirect").symlink_to(self.installed, target_is_directory=True)
        (self.store / "indirect.zip").symlink_to(self.bundle)
        (self.store / "link").symlink_to(self.store, target_is_directory=True)
        for name, tree in [
            ("../store/example.zip", self.installed), ("link/example.zip", self.installed),
            ("indirect.zip", self.installed), ("example.zip", self.root / "missing"),
            ("example.zip", self.root / "redirect"),
        ]:
            with self.subTest(name=name, tree=tree), self.assertRaises((ValueError, OSError)):
                compare_archive(self.store, name, tree)
        self.bundle.write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.compare()
