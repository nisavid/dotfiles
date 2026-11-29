"""Deploy the command into a disposable home and run the synthetic test suite."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run():
    tests = Path(__file__).resolve().parent
    payload = tests.parents[1] / "home" / "private_dot_local"
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        home = root / "home"
        source = root / "source"
        local = source / "private_dot_local"
        home.mkdir()
        (local / "bin").mkdir(parents=True)
        shutil.copy2(payload / "bin" / "executable_plugin-sync", local / "bin")
        shutil.copytree(payload / "lib" / "plugin-sync", local / "lib" / "plugin-sync")
        config = root / "chezmoi.toml"
        config.touch()
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PLUGIN_SYNC_TEST_PREFIX": str(home / ".local"),
        }
        # This source contains only the command and its library.
        subprocess.run(["chezmoi", "--source", source, "--destination", home,
                        "--config", config, "apply"], env=env, cwd=root, check=True)
        return subprocess.run([sys.executable, "-B", "-m", "unittest", "discover",
                               "-s", tests], env=env, cwd=root).returncode


if __name__ == "__main__":
    sys.exit(run())
