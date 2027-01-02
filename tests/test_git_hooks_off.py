"""Deployment, isolation, and upstream suite runner for the hooks-off git wrapper."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
HOME_SOURCE = ROOT / "home"
IGNORE_TEMPLATE = HOME_SOURCE / ".chezmoiignore"
INSTALL_SUBDIR = Path(".local/share/git-hooks-off")
WRAPPER_DIR_REL = INSTALL_SUBDIR / "path-v1"
WRAPPER_REL = WRAPPER_DIR_REL / "git"
ENV_REL = INSTALL_SUBDIR / "hooks-off-env-v1.sh"

SOURCE_DIR = HOME_SOURCE / "private_dot_local/private_share/private_git-hooks-off"
WRAPPER_SOURCE = SOURCE_DIR / "private_path-v1/private_executable_git"
ENV_TEMPLATE = SOURCE_DIR / "private_hooks-off-env-v1.sh.tmpl"
UPSTREAM_TEST = ROOT / "tests/git-hooks-off/hooks-off-v1.test.py"

ENV_PLACEHOLDER = "/REPLACE/with/the/folder/that/holds/the/hooks-off/git"
MINIMUM_GIT_VERSION = (2, 55)
UPSTREAM_TIMEOUT_SECONDS = 1800
GIT_BINARY = "/usr/bin/git"


def parse_git_version(output: str) -> tuple[int, int] | None:
    """Return (major, minor) from `git --version`, or None if unreadable."""
    line = output.splitlines()[0].strip() if output.splitlines() else ""
    if not line.startswith("git version "):
        return None
    version = line.removeprefix("git version ")
    parts = version.split(".")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    return int(parts[0]), int(parts[1])


def git_version_supported(version: tuple[int, int] | None) -> bool:
    """Return whether a parsed Git version meets the 2.55.0 floor."""
    return version is not None and version >= MINIMUM_GIT_VERSION


def isolated_env(root: Path, *, path: str | None = None) -> dict[str, str]:
    """Return a clean environment isolated from host HOME and Git configuration."""
    home = root / "isolated-home"
    xdg = root / "isolated-xdg"
    tmp = root / "isolated-tmp"
    for directory in (home, xdg, tmp):
        directory.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": path if path is not None else os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(xdg),
        "XDG_CACHE_HOME": str(root / "isolated-cache"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(root / "isolated-state"),
        "TMPDIR": str(tmp),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CEILING_DIRECTORIES": str(root),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def check_system_git(root: Path, git_path: str = GIT_BINARY) -> tuple[bool, str]:
    """Check whether git_path exists and reports Git 2.55.0 or later."""
    if not os.access(git_path, os.X_OK):
        return False, f"{git_path} is not installed or not executable"
    result = subprocess.run(
        [git_path, "--version"],
        env=isolated_env(root, path="/usr/bin:/bin"),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return False, f"{git_path} --version exited {result.returncode}: {detail}"
    raw = result.stdout.strip()
    version = parse_git_version(raw)
    if not git_version_supported(version):
        return (
            False,
            f"hooks-off-v1.test.py requires {git_path} 2.55.0 or later; found {raw!r}",
        )
    return True, raw


def chezmoi_runtime(root: Path, source: Path, destination: Path) -> tuple[Path, dict[str, str], list[str]]:
    """Build isolated chezmoi config, cache, state paths, env, and base CLI args."""
    runtime = root / "runtime"
    runtime.mkdir(exist_ok=True)
    config = runtime / "chezmoi.toml"
    config.touch()
    env = isolated_env(root) | {
        "HOME": str(destination),
        "XDG_CONFIG_HOME": str(destination / ".config"),
        "XDG_DATA_HOME": str(destination / ".local/share"),
        "XDG_CACHE_HOME": str(runtime / "cache"),
        "XDG_STATE_HOME": str(runtime / "state"),
        "CHEZMOI_CONFIG_FILE": str(config),
    }
    args = [
        "chezmoi",
        "-S",
        str(source),
        "-D",
        str(destination),
        "-c",
        str(config),
        "--cache",
        str(runtime / "cache"),
        "--persistent-state",
        str(runtime / "state.boltdb"),
        "--no-tty",
    ]
    return config, env, args


def stage_chezmoi_fixture(root: Path) -> tuple[Path, Path, Path, dict[str, str], list[str]]:
    """Build a minimal chezmoi source fixture containing only .chezmoiignore and git-hooks-off."""
    source = root / "source"
    destination = root / "home"
    source.mkdir()
    destination.mkdir(mode=0o700)

    shutil.copy2(IGNORE_TEMPLATE, source / ".chezmoiignore")
    target_source = source / "private_dot_local/private_share/private_git-hooks-off"
    target_source.parent.mkdir(parents=True)
    shutil.copytree(SOURCE_DIR, target_source)

    config, env, args = chezmoi_runtime(root, source, destination)
    return source, destination, config, env, args


def render_template(template_bytes: bytes, home_dir: str, os_name: str = "linux") -> subprocess.CompletedProcess[bytes]:
    """Render template bytes through chezmoi with overridden homeDir and os."""
    data = json.dumps({"chezmoi": {"homeDir": home_dir, "os": os_name}})
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        destination = root / "home"
        destination.mkdir(mode=0o700)
        _, env, args = chezmoi_runtime(root, HOME_SOURCE, destination)
        return subprocess.run(
            [*args, "execute-template", "--override-data", data],
            env=env,
            input=template_bytes,
            capture_output=True,
            check=False,
            timeout=30,
        )


class GitHooksOffDeploymentTests(unittest.TestCase):
    def test_source_layout_and_modes(self) -> None:
        for path in (WRAPPER_SOURCE, ENV_TEMPLATE, UPSTREAM_TEST):
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(path.is_file() and not path.is_symlink())
                mode = stat.S_IMODE(path.lstat().st_mode)
                self.assertEqual(mode & 0o111, 0)
        # Chezmoi derives the installed wrapper's execute bit from the `executable_`
        # filename prefix; the source files in this repo have no execute bit set.
        self.assertIn("executable_", WRAPPER_SOURCE.name)
        self.assertNotIn("executable_", ENV_TEMPLATE.name)
        self.assertEqual(list(WRAPPER_SOURCE.parent.iterdir()), [WRAPPER_SOURCE])
        syntax = subprocess.run(
            ["/bin/sh", "-n", str(WRAPPER_SOURCE)],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_chezmoi_apply_modes_layout_and_single_line_diff(self) -> None:
        for umask_value in (0o000, 0o002, 0o022):
            with self.subTest(umask=oct(umask_value)), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                _, destination, _, env, args = stage_chezmoi_fixture(root)
                # Pre-create .local and .local/share with wider modes to verify the
                # private_ source attributes apply 0700 in this minimal fixture.
                # A full apply of this repository runs run_before_save-acl.sh and
                # run_after_restore-acl.sh, which restore earlier modes of existing
                # directories.
                share = destination / ".local/share"
                share.mkdir(parents=True)
                os.chmod(destination / ".local", 0o755)
                os.chmod(share, 0o775)

                applied = subprocess.run(
                    [*args, "--override-data", '{"chezmoi":{"os":"linux"}}', "apply"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                    umask=umask_value,
                )
                self.assertEqual(applied.returncode, 0, applied.stderr)

                expected_modes = (
                    (destination / ".local", 0o700, True),
                    (destination / ".local/share", 0o700, True),
                    (destination / INSTALL_SUBDIR, 0o700, True),
                    (destination / WRAPPER_DIR_REL, 0o700, True),
                    (destination / WRAPPER_REL, 0o700, False),
                    (destination / ENV_REL, 0o600, False),
                )
                for path, expected_mode, is_dir in expected_modes:
                    with self.subTest(target=str(path.relative_to(destination))):
                        info = path.lstat()
                        self.assertEqual(stat.S_ISDIR(info.st_mode), is_dir)
                        self.assertFalse(stat.S_ISLNK(info.st_mode))
                        mode = stat.S_IMODE(info.st_mode)
                        self.assertEqual(mode, expected_mode)
                        self.assertEqual(mode & 0o022, 0)

                wrapper_dir = destination / WRAPPER_DIR_REL
                wrapper_file = destination / WRAPPER_REL
                env_file = destination / ENV_REL

                # The wrapper directory holds only the wrapper; the env file sits outside it.
                self.assertEqual(list(wrapper_dir.iterdir()), [wrapper_file])
                self.assertNotEqual(env_file.parent, wrapper_dir)
                self.assertEqual(wrapper_file.read_bytes(), WRAPPER_SOURCE.read_bytes())

                # Rendered env file differs from the template source in only the gitnh_folder line.
                template_lines = ENV_TEMPLATE.read_bytes().splitlines(keepends=True)
                rendered_lines = env_file.read_bytes().splitlines(keepends=True)
                self.assertEqual(len(rendered_lines), len(template_lines))

                diffs = [
                    (index, src, dst)
                    for index, (src, dst) in enumerate(zip(template_lines, rendered_lines))
                    if src != dst
                ]
                self.assertEqual(len(diffs), 1, f"expected 1 differing line, got {len(diffs)}")
                diff_index, src_line, dst_line = diffs[0]
                self.assertTrue(src_line.startswith(b"gitnh_folder="))
                expected_line = f"gitnh_folder={wrapper_dir}\n".encode("utf-8")
                self.assertEqual(dst_line, expected_line)

                # Confirm gitnh_folder is the first code line and has no spaces or trailing slash.
                first_code_index = next(
                    i
                    for i, line in enumerate(rendered_lines)
                    if line.strip() and not line.lstrip().startswith(b"#")
                )
                self.assertEqual(diff_index, first_code_index)
                rendered_folder = dst_line.decode("utf-8").removeprefix("gitnh_folder=").rstrip("\n")
                self.assertTrue(rendered_folder.startswith("/"))
                self.assertFalse(rendered_folder.endswith("/"))
                self.assertIsNone(re.search(r"\s", rendered_folder))

                for shell in ("/bin/sh", "bash"):
                    if shutil.which(shell):
                        check = subprocess.run(
                            [shell, "-n", str(env_file)],
                            capture_output=True,
                            text=True,
                            check=False,
                            timeout=30,
                        )
                        self.assertEqual(check.returncode, 0, f"{shell} -n failed: {check.stderr}")

    def test_env_template_validates_rendered_folder_path(self) -> None:
        template_bytes = ENV_TEMPLATE.read_bytes()

        good = render_template(template_bytes, "/home/test-user")
        self.assertEqual(good.returncode, 0, good.stderr.decode("utf-8", "replace"))
        self.assertIn(
            b"\ngitnh_folder=/home/test-user/.local/share/git-hooks-off/path-v1\n",
            good.stdout,
        )

        # A trailing slash on homeDir is cleaned so the rendered value has no trailing slash.
        normalized = render_template(template_bytes, "/home/test-user/")
        self.assertEqual(normalized.returncode, 0, normalized.stderr.decode("utf-8", "replace"))
        self.assertIn(
            b"\ngitnh_folder=/home/test-user/.local/share/git-hooks-off/path-v1\n",
            normalized.stdout,
        )

        for bad_home in (
            "/home/test user",
            "/home/test\tuser",
            "/home/test\nuser",
            "/home/test:user",
            "/home/test$user",
            "relative/home",
            "",
        ):
            with self.subTest(home=bad_home):
                bad = render_template(template_bytes, bad_home)
                self.assertNotEqual(bad.returncode, 0, f"expected failure for homeDir={bad_home!r}")

        # Verify the trailing-slash guard itself fails if $dir ever ends with "/".
        trailing_slash_probe = template_bytes.replace(
            b'$dir := joinPath .chezmoi.homeDir ".local/share/git-hooks-off/path-v1"',
            b'$dir := printf "%s/.local/share/git-hooks-off/path-v1/" .chezmoi.homeDir',
            1,
        )
        self.assertNotEqual(trailing_slash_probe, template_bytes)
        bad_slash = render_template(trailing_slash_probe, "/home/test-user")
        self.assertNotEqual(bad_slash.returncode, 0)

    def test_not_deployed_on_macos(self) -> None:
        darwin_ignore = render_template(IGNORE_TEMPLATE.read_bytes(), "/Users/test-user", os_name="darwin")
        self.assertEqual(darwin_ignore.returncode, 0, darwin_ignore.stderr.decode("utf-8", "replace"))
        self.assertIn(".local/share/git-hooks-off", darwin_ignore.stdout.decode("utf-8").splitlines())

        linux_ignore = render_template(IGNORE_TEMPLATE.read_bytes(), "/home/test-user", os_name="linux")
        self.assertEqual(linux_ignore.returncode, 0, linux_ignore.stderr.decode("utf-8", "replace"))
        self.assertNotIn(".local/share/git-hooks-off", linux_ignore.stdout.decode("utf-8").splitlines())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _, destination, _, env, args = stage_chezmoi_fixture(root)

            darwin_managed = subprocess.run(
                [*args, "--override-data", '{"chezmoi":{"os":"darwin"}}', "managed"],
                env=env,
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            self.assertNotIn("git-hooks-off", darwin_managed.stdout)

            darwin_applied = subprocess.run(
                [*args, "--override-data", '{"chezmoi":{"os":"darwin"}}', "apply"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(darwin_applied.returncode, 0, darwin_applied.stderr)
            self.assertFalse((destination / INSTALL_SUBDIR).exists())

            linux_managed = subprocess.run(
                [*args, "--override-data", '{"chezmoi":{"os":"linux"}}', "managed"],
                env=env,
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            managed_lines = set(linux_managed.stdout.splitlines())
            self.assertIn(str(WRAPPER_REL), managed_lines)
            self.assertIn(str(ENV_REL), managed_lines)

    def test_switched_on_nowhere_in_managed_home(self) -> None:
        own_files = {WRAPPER_SOURCE.resolve(), ENV_TEMPLATE.resolve()}
        ignore_file = IGNORE_TEMPLATE.resolve()
        for path in sorted(HOME_SOURCE.rglob("*")):
            if not path.is_file() or path.is_symlink() or path.name.endswith(".age"):
                continue
            resolved = path.resolve()
            text = path.read_text(encoding="utf-8", errors="replace")
            rel = str(path.relative_to(ROOT))
            if resolved in own_files:
                # Only comments in the two wrapper files may mention CLAUDE_ENV_FILE.
                for line_no, line in enumerate(text.splitlines(), start=1):
                    if line.lstrip().startswith("#"):
                        continue
                    self.assertNotIn(
                        "CLAUDE_ENV_FILE",
                        line,
                        f"{rel}:{line_no} must not set or read CLAUDE_ENV_FILE",
                    )
                continue
            if resolved == ignore_file:
                self.assertNotIn("CLAUDE_ENV_FILE", text, f"{rel} mentions CLAUDE_ENV_FILE")
                self.assertNotIn("PATH", text, f"{rel} mentions PATH")
                continue
            for forbidden in ("CLAUDE_ENV_FILE", "git-hooks-off", "hooks-off-env-v1", "path-v1"):
                self.assertNotIn(
                    forbidden,
                    text,
                    f"managed source {rel} must not reference {forbidden}",
                )

    def test_git_version_gate_logic(self) -> None:
        for output, expected in (
            ("git version 2.43.0\n", (2, 43)),
            ("git version 2.54.9\n", (2, 54)),
            ("git version 2.55.0\n", (2, 55)),
            ("git version 2.56.1.windows.1\n", (2, 56)),
            ("git version 3.0.0\n", (3, 0)),
            ("git version odd\n", None),
            ("", None),
        ):
            parsed = parse_git_version(output)
            self.assertEqual(parsed, expected)
            self.assertEqual(
                git_version_supported(parsed),
                expected is not None and expected >= MINIMUM_GIT_VERSION,
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fake_git = root / "fake-git"
            fake_git.write_text("#!/bin/sh\necho 'git version 2.43.0'\n", encoding="utf-8")
            fake_git.chmod(0o755)
            ok, reason = check_system_git(root, str(fake_git))
            self.assertFalse(ok)
            self.assertIn("2.55.0", reason)
            self.assertIn("2.43.0", reason)

    def test_upstream_hooks_off_suite(self) -> None:
        if sys.platform != "linux":
            reason = f"hooks-off-v1.test.py is Linux-only (current platform: {sys.platform})"
            print(f"SKIP: {reason}", file=sys.stderr, flush=True)
            self.skipTest(reason)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            supported, detail = check_system_git(root)
            if not supported:
                print(f"SKIP: {detail}", file=sys.stderr, flush=True)
                self.skipTest(detail)

            _, destination, _, chezmoi_env, args = stage_chezmoi_fixture(root)
            applied = subprocess.run(
                [*args, "--override-data", '{"chezmoi":{"os":"linux"}}', "apply"],
                env=chezmoi_env,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
                umask=0o002,
            )
            self.assertEqual(applied.returncode, 0, applied.stderr)

            installed_dir = destination / WRAPPER_DIR_REL
            installed_git = destination / WRAPPER_REL
            installed_env = destination / ENV_REL

            # Exercise the deployed rendered env file directly before staging for the upstream suite.
            clean_env = isolated_env(root, path="/usr/bin:/bin")
            shells = ["sh", "bash"]
            if shutil.which("zsh", path="/usr/bin:/bin"):
                shells.append("zsh")
            for shell in shells:
                with self.subTest(shell=shell):
                    probe = subprocess.run(
                        [
                            shell,
                            "-c",
                            '. "$1"\nprintf "%s\\n%s\\n%s\\n" "$PATH" "$GIT_CONFIG_COUNT" "$(command -v git)"',
                            shell,
                            str(installed_env),
                        ],
                        cwd=root,
                        env=clean_env,
                        capture_output=True,
                        text=True,
                        stdin=subprocess.DEVNULL,
                        check=False,
                        timeout=30,
                    )
                    self.assertEqual(probe.returncode, 0, probe.stderr)
                    self.assertEqual(probe.stderr, "")
                    self.assertEqual(
                        probe.stdout.splitlines(),
                        [f"{installed_dir}:/usr/bin:/bin", "31", str(installed_git)],
                    )

            # Stage the deployed wrapper, the rendered env file (with the folder path swapped back
            # to the placeholder expected by hooks-off-v1.test.py), and the upstream test script.
            stage = root / "stage"
            stage_wrapper_dir = stage / "path-v1"
            stage_wrapper_dir.mkdir(parents=True)
            shutil.copy2(installed_git, stage_wrapper_dir / "git")
            shutil.copy2(UPSTREAM_TEST, stage / "hooks-off-v1.test.py")

            rendered_bytes = installed_env.read_bytes()
            deployed_line = f"gitnh_folder={installed_dir}\n".encode("utf-8")
            placeholder_line = f"gitnh_folder={ENV_PLACEHOLDER}\n".encode("utf-8")
            self.assertEqual(rendered_bytes.count(deployed_line), 1)
            (stage / "hooks-off-env-v1.sh").write_bytes(
                rendered_bytes.replace(deployed_line, placeholder_line, 1)
            )

            run_env = isolated_env(root, path="/usr/bin:/bin")
            completed = subprocess.run(
                [sys.executable, "-B", str(stage / "hooks-off-v1.test.py")],
                cwd=stage,
                env=run_env,
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                check=False,
                timeout=UPSTREAM_TIMEOUT_SECONDS,
            )
            self.assertEqual(
                completed.returncode,
                0,
                f"hooks-off-v1.test.py failed (exit {completed.returncode}):\n"
                f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}",
            )
            stdout_lines = [line for line in completed.stdout.splitlines() if line.strip()]
            for index, line in enumerate(stdout_lines):
                if line.startswith("skip:") or index == len(stdout_lines) - 1:
                    print(line, file=sys.stderr, flush=True)


if __name__ == "__main__":
    unittest.main()
