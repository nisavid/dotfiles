import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "lib" / "plugin-sync"))
from archive_compare import compare_archive
from inventory import compare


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
        self.make_archive([("bundle/empty/", b""),
                           *(("bundle/" + name, content) for name, content in files)])
        for name, content in files:
            self.write_local(name, content)
        self.assertEqual(self.compare(), {})

    def test_zip_directory_declaring_content_fails_the_comparison(self):
        self.make_archive([("directory/", b"hidden"), ("payload", b"abc")])
        self.write_local("payload", b"abc")
        with self.assertRaisesRegex(ValueError, "ZIP directory declares file content"):
            self.compare()

    def test_store_root_can_be_supplied_through_a_symlink(self):
        self.make_archive([("payload", b"abc")])
        self.write_local("payload", b"abc")
        shortcut = self.root / "shortcut"
        shortcut.symlink_to(self.store, target_is_directory=True)
        self.assertEqual(compare_archive(shortcut, "example.zip", self.installed), {})

    def test_store_root_rejects_a_symlink_loop_as_invalid_input(self):
        shortcut = self.root / "shortcut"
        shortcut.symlink_to(shortcut.name, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            compare_archive(shortcut, "example.zip", self.installed)

    def test_archive_source_must_be_regular_before_opening(self):
        os.mkfifo(self.bundle)
        real_open = os.open

        def reject_fifo_open(path, flags, mode=0o777, *, dir_fd=None):
            if Path(path).name == self.bundle.name:
                self.fail("attempted to open a FIFO as the archive source")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with patch("os.open", new=reject_fifo_open):
            with self.assertRaisesRegex(ValueError, "expected a regular file"):
                self.compare()

    def test_replaced_file_is_refused_and_its_descriptor_is_closed(self):
        self.make_archive([("payload", b"abc")])
        self.write_local("payload", b"abc")
        real_open = os.open
        replacement_descriptors = []

        def open_with_replacement(path, flags, mode=0o777, *, dir_fd=None):
            if path != "payload":
                return real_open(path, flags, mode, dir_fd=dir_fd)
            file = self.installed / path
            file.unlink()
            file.mkdir()
            descriptor = real_open(path, flags, mode, dir_fd=dir_fd)
            replacement_descriptors.append(descriptor)
            return descriptor

        try:
            with patch("os.open", new=open_with_replacement):
                with self.assertRaises((ValueError, OSError)):
                    self.compare()
            self.assertEqual(len(replacement_descriptors), 1)
            with self.assertRaises(OSError):
                os.fstat(replacement_descriptors[0])
        finally:
            for descriptor in replacement_descriptors:
                with suppress(OSError):
                    os.close(descriptor)

    def test_inventory_archive_checks_require_distinct_opened_installation_roots(self):
        self.make_archive([("payload", b"abc")])
        self.write_local("payload", b"abc")
        other_installation = self.root / "other-installation"
        other_installation.mkdir()
        (other_installation / "payload").write_bytes(b"abc")
        args = SimpleNamespace(pairwise=False, store=self.store, baseline=self.root / "baseline.md",
                               table=self.root / "table.json", read=self.root / "read.json",
                               installations=self.root / "installations.json",
                               output=self.root / "report.json")
        args.baseline.write_text("# Policy\n")
        args.table.write_text(json.dumps({"format": 1, "counts": {"page": [2, 2]}, "rules": [
            dict(name="Paper dial", want="installed", versions="follow-listing",
                 archive=self.bundle.name, cite={"line": 1, "text": "# Policy"}),
        ]}))
        args.read.write_text(json.dumps({"row_count": 2, "plugins": [
            dict(name="Paper dial", source=source, layer="page", state="installed", installed=key)
            for source, key in [("ink", "first"), ("chalk", "second")]
        ]}))
        args.installations.write_text(json.dumps({"first": self.installed.name,
                                                  "second": other_installation.name}))
        compare(args)
        report = json.loads(args.output.read_text())
        self.assertEqual([item["ok"] for item in report["checks"]], [True, True])

        args.output = self.root / "rejected.json"
        real_open = os.open

        def open_with_alias(path, flags, mode=0o777, *, dir_fd=None):
            # Model a second pathname opening the same directory, as with a bind mount.
            if dir_fd is None and Path(path) == other_installation:
                path = self.installed
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with patch("os.open", new=open_with_alias):
            with self.assertRaisesRegex(ValueError, "installed copy reused for distinct rows"):
                compare(args)
        self.assertFalse(args.output.exists())

    def test_only_extra_bytecode_in_a_cache_directory_is_ignored(self):
        self.make_archive([
            ("changed", b"original"), ("gone", b"missing"),
            ("__pycache__/packaged.pyc", b"packaged"),
            ("sub/__pycache__/folder.pyc", b"replaced by a directory"),
        ])
        self.write_local("changed", b"modified")
        self.write_local("new", b"extra")
        self.write_local("loose.pyc", b"outside a cache directory")
        self.write_local("sub/__pycache__/sample.cpython-313.pyc", b"generated")
        self.write_local("sub/__pycache__/note", b"extra")
        self.write_local("sub/__pycache__/folder.pyc/leaf.pyc", b"nested")
        self.write_local("__pycache__/packaged.pyc", b"modified")
        self.assertEqual(self.compare(), {
            "missing": ["gone", "sub/__pycache__/folder.pyc"],
            "extra": ["loose.pyc", "new", "sub/__pycache__/folder.pyc/leaf.pyc", "sub/__pycache__/note"],
            "changed": ["__pycache__/packaged.pyc", "changed"],
        })

    def test_cache_bytecode_needs_read_access_only_when_packaged(self):
        manifest = ".claude-plugin/plugin.json"
        bytecode = "sub/__pycache__/local.pyc"
        self.make_archive([("bundle/" + manifest, b"{}")])
        self.write_local(manifest, b"{}")
        self.write_local(bytecode, b"generated")
        real_open = os.open

        def deny_bytecode_open(path, flags, mode=0o777, *, dir_fd=None):
            if Path(path).name == "local.pyc":
                raise PermissionError("cannot open local bytecode")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with patch("os.open", new=deny_bytecode_open):
            self.assertEqual(self.compare(), {})
            self.make_archive([("bundle/" + manifest, b"{}"), ("bundle/" + bytecode, b"generated")])
            with self.assertRaisesRegex(PermissionError, "cannot open local bytecode"):
                self.compare()

    def test_cache_bytecode_paths_still_reject_links_and_special_files(self):
        self.make_archive([("payload", b"abc")])
        self.write_local("payload", b"abc")
        cache = self.installed / "__pycache__"
        cache.mkdir()
        bytecode = cache / "local.pyc"

        bytecode.symlink_to(self.installed / "payload")
        with self.assertRaisesRegex(ValueError, "unsupported installed entry"):
            self.compare()
        bytecode.unlink()

        os.mkfifo(bytecode)
        with self.assertRaisesRegex(ValueError, "unsupported installed entry"):
            self.compare()

    def test_ambiguous_member_names_and_non_file_objects_fail_the_comparison(self):
        malformed = [
            ["a", "a"], ["a", "a/b"], ["a/b", "a"], ["a", "a/"],
            ["top/.claude-plugin/plugin.json", "other/data"],
            ["a/.claude-plugin/plugin.json", "b/.claude-plugin/plugin.json"],
            ["/absolute"], ["../outside"], ["./file"], ["a//b"], ["a\\b"],
            ["Q:/outside"], [],
        ]
        for kind in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK):
            member = zipfile.ZipInfo("__pycache__/packaged.pyc")
            member.create_system = 3
            member.external_attr = (kind | 0o644) << 16
            malformed.append([member])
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
