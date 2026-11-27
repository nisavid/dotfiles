"""Publish complete owner-only comparison files without replacing existing names."""
from contextlib import contextmanager
import json
import os
import tempfile


@contextmanager
def staged_file(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent) as stage:
        stage.write(content)
        stage.flush()
        yield stage.name


def save_new(path, content):
    with staged_file(path, content) as stage:
        os.link(stage, path)


def write_report(path, report):
    text = json.dumps(report, sort_keys=True)
    if path is None:
        print(text)
    else:
        save_new(path, (text + "\n").encode())
