# Compare a local build with its ZIP

For each build, supply the local artifact store directory, the relative path of its ZIP, and the installed plugin root. Supply stable input files for the duration of a comparison. The comparison streams regular files on a POSIX host and checks their relative names and SHA-256 digests. It never extracts the ZIP.

A shortcut may link to the store root. The comparison resolves that shortcut before opening the store, then refuses links along the relative ZIP path to keep the lookup within the selected store. Each inventory row checked against an archive needs a separate installed directory. The comparison uses the device and inode of each opened directory to detect paths that reach the same copy.

A unique `.claude-plugin/plugin.json` entry identifies the plugin root inside a wrapped ZIP. Every packaged file must fall under that root. For an archive without that marker, paths begin at the archive root. Empty directories carry no file content. A directory entry with a nonzero declared uncompressed size stops the comparison.

A matching tree yields `{}`. The `missing`, `extra`, and `changed` lists contain installed-root-relative filenames, sorted within each nonempty list. The comparison checks the file type of extra local `.pyc` entries directly inside a `__pycache__` directory and skips the contents of regular files there. Bytecode shipped in the ZIP is checked like any other packaged file.

A missing input, unreadable compared file, ambiguous or unsafe ZIP path, link in the compared tree, or unsupported file type stops the comparison. An empty archive cannot establish a match.
