# Compare a local build with its ZIP

For each build, supply the local artifact store directory, the relative path of its ZIP, and the installed plugin root. Supply stable input files for the duration of a comparison. The comparison streams regular files on a POSIX host and checks their relative names and SHA-256 digests. It never extracts the ZIP.

A unique `.claude-plugin/plugin.json` entry identifies the plugin root inside a wrapped ZIP. Every packaged file must fall under that root. For an archive without that marker, paths begin at the archive root. Empty directories carry no file content.

A matching tree yields `{}`. The `missing`, `extra`, and `changed` lists contain installed-root-relative filenames, sorted within each nonempty list. Extra local `.pyc` files directly inside a `__pycache__` directory are ignored. Bytecode shipped in the ZIP is checked like any other packaged file.

A missing input, unreadable file, ambiguous or unsafe ZIP path, link in the compared tree, or unsupported file type stops the comparison. An empty archive cannot establish a match.
