"""Append a supplied account section and retain its evidence."""

from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from string import punctuation
from tempfile import mkstemp

from inventory import (CROSS_LAYER_DUPLICATE_LAYERS, fields, label, overlap, read_json, require,
                       row_context, row_location, sha256_value, text_list)


def add_parser(subparsers):
    parser = subparsers.add_parser("record", help="append an account section and record its evidence")
    parser.add_argument("--baseline", required=True, type=Path, help="existing Markdown baseline")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--section", type=Path, help="account section to append")
    selection.add_argument("--account-map", type=Path, help="JSON map of references to section headings")
    parser.add_argument("--account-ref", type=Path, help="text file selecting a heading from the map")
    parser.add_argument("--report", required=True, type=Path, help="JSON output from diff")
    parser.add_argument("--evidence", required=True, type=Path, help="destination for evidence JSON")
    parser.add_argument("--checksum", required=True, type=Path, help="destination for the evidence digest")
    parser.add_argument("--output", type=Path, help="write the current baseline digest to a file")
    parser.set_defaults(run=run)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_paths(args):
    if bool(args.account_map) != bool(args.account_ref):
        raise ValueError("--account-map and --account-ref must be supplied together")
    selector = [args.section] if args.section else [args.account_map, args.account_ref]
    destinations = [args.baseline, args.evidence, args.checksum]
    if args.output is not None:
        destinations.append(args.output)
    paths = [*destinations, args.report, *selector]
    if any(p.is_symlink() for p in destinations):
        raise ValueError("record destinations must not be symlinks")
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("record inputs and destinations must be distinct")
    identities = set()
    for p in paths:
        try:
            info = p.stat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("record paths must name regular files")
        identity = info.st_dev, info.st_ino
        if identity in identities:
            raise ValueError("record inputs and destinations must be distinct files")
        identities.add(identity)


@contextmanager
def staged_record_file(path, data, mode=None):
    fd, name = mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as dest:
            dest.write(data)
            if mode is not None:
                os.fchmod(dest.fileno(), mode)
            dest.flush()
            os.fsync(dest.fileno())
        yield temporary
    finally:
        temporary.unlink(missing_ok=True)


def sync_directory(path):
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read_private_record_file(path, size=-1):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("existing record output must be an owner-only regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read(size)
    finally:
        os.close(fd)


def publish(path, data):
    # Each published name always refers to a complete file, even during a retry.
    with staged_record_file(path, data) as temporary:
        try:
            os.link(temporary, path)
        except FileExistsError:
            if read_private_record_file(path, len(data) + 1) != data:
                raise ValueError("record output already exists with different contents") from None


def append_section(before, section, recorded_digest=None):
    decoded = section.decode("utf-8")
    if recorded_digest is not None:
        # Earlier records padded nonempty baselines to two consecutive LF bytes.
        # Recover their exact append only when its recorded digest agrees.
        padded = before
        if padded and not padded.endswith(b"\n"):
            padded += b"\n"
        if padded and not padded.endswith(b"\n\n"):
            padded += b"\n"
        previous = padded + section
        if (re.match(rb"^#{1,6}[ \t]+\S", section) and section.endswith(b"\n")
                and digest(previous) == recorded_digest):
            return previous
    if before:
        ending = b"\n"
        if before.endswith(b"\r\n"):
            ending = b"\r\n"
        elif before.endswith(b"\r"):
            ending = b"\r"
        if not before.endswith(ending):
            before += ending
        last_line = before.removesuffix(ending).rstrip(b" \t")
        if last_line and not last_line.endswith((b"\n", b"\r")):
            before += ending
    after = before + section
    heading = re.match(r"^#{1,6}([ \t][^\r\n]*)", decoded)
    if heading and section.endswith(b"\n"):
        title = re.sub(r"(?<![ \t])[ \t]+#+[ \t]*\Z", "", heading[1])
        # A matching record may already contain a heading made only of closing hashes.
        if title.strip() or (not title and recorded_digest == digest(after)):
            return after
    raise ValueError("the account section must start with a column-one hash heading "
                     "(one to six hashes, a space or tab, and heading text) and end with LF")


RESULT_GROUPS = {"missing": "Missing", "extra": "Extra", "duplicate": "Duplicate",
                 "state_mismatch": "State mismatches", "unclassified": "Unclassified", "checks": "Checks"}
MARKDOWN_ESCAPES = str.maketrans({character: "\\" + character for character in punctuation})


def single_line(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def validate_archive_paths(paths):
    require(isinstance(paths, list) and paths, "expected a nonempty list of archive differences")
    for path in paths:
        # Reported POSIX names are literal evidence, including whitespace and
        # backslashes. They are not ZIP member selectors or paths to open.
        require(isinstance(path, str) and "\x00" not in path
                and all(part not in ("", ".", "..") for part in path.split("/")),
                "expected a relative POSIX file path")
    require(len(paths) == len(set(paths)), "duplicate archive difference path")


def selector_key(row):
    return row["name"], row.get("layer"), frozenset(row.get("sources", ()))


def validate_entry_count(row, missing, retry):
    fields(row, ["name", "check", "count", "ok"], ["sources", "layer", "allow_zero"])
    count = row["count"]
    require(type(count) is int and count >= 0, "invalid entry count")
    missing_entry = selector_key(row) in missing
    if "allow_zero" in row:
        require(type(row["allow_zero"]) is bool, "invalid single-entry allowance")
        require(missing_entry == (count == 0 and not row["allow_zero"]),
                "single-entry count contradicts the missing results")
    require(not missing_entry or count == 0, "missing entry has observed copies")
    if count == 0 and not missing_entry and not row["ok"] and "allow_zero" not in row:
        require(retry, "earlier zero-copy failure needs its original record evidence")
    else:
        require(row["ok"] == (count <= 1 and not missing_entry),
                "single-entry result contradicts the observed count")


def validate_result(group, row, missing, retry):
    require(isinstance(row, dict), "expected a diff result object")
    identity = ["name", "source", "layer"]
    for field in identity:
        if field in row:
            label(row[field])
    if "sources" in row:
        text_list(row["sources"])
        if group == "duplicate":
            require(len(row["sources"]) >= 2, "expected at least two distinct duplicate sources")
    selector = ["sources", "layer"]
    if group == "missing":
        fields(row, ["name"], selector)
    elif group == "duplicate":
        if "layers" in row:
            fields(row, ["name", "layers"])
            text_list(row["layers"])
            require(set(row["layers"]) == CROSS_LAYER_DUPLICATE_LAYERS,
                    "expected synced and desktop layers for a cross-layer duplicate")
        else:
            fields(row, ["name", "layer", "sources"])
    elif group == "extra" and "copies_over_one" in row:
        fields(row, ["name", "layer", "copies_over_one"], ["sources"])
        require(type(row["copies_over_one"]) is int and row["copies_over_one"] > 0, "invalid copy count")
    elif group == "unclassified":
        fields(row, identity, ["state"])
        if "state" in row:
            label(row["state"])
    elif group == "state_mismatch":
        fields(row, [*identity, "expected", "observed"], ["skill"])
        if "skill" in row:
            label(row["skill"])
            require(all(type(row[k]) is bool for k in ("expected", "observed")), "invalid skill settings")
        else:
            require(all(row[k] in ("enabled", "disabled") for k in ("expected", "observed")),
                    "state mismatch requires enabled or disabled evidence")
        require(row["expected"] != row["observed"], "state mismatch contains equal values")
    elif group == "checks":
        require(type(row.get("ok")) is bool, "expected a boolean check result")
        check = row.get("check")
        if check == "single_entry":
            validate_entry_count(row, missing, retry)
        elif check == "forbidden_version":
            fields(row, [*identity, "check", "observed", "ok"], ["sha256", "forbidden_versions"])
            if "sha256" in row:
                sha256_value(row["sha256"])
            label(row["observed"])
            if "forbidden_versions" in row:
                text_list(row["forbidden_versions"])
                require(row["ok"] == (row["observed"] not in row["forbidden_versions"]),
                        "excluded-version result contradicts the observed version")
            else:
                require(retry, "excluded-version check lacks its exclusion list; generate a fresh diff")
        elif check in ("expected_version", "expected_sha256"):
            fields(row, [*identity, "check", "expected", "observed", "ok"])
            if check == "expected_sha256":
                sha256_value(row["expected"], expected=True)
                sha256_value(row["observed"])
            else:
                label(row["expected"])
                label(row["observed"])
            require(row["ok"] == (row["expected"] == row["observed"]),
                    f"{check} result contradicts the observed value")
        elif check == "archive":
            fields(row, [*identity, "check", "installed", "ok", "differences"])
            label(row["installed"])
            fields(row["differences"], [], ["missing", "changed", "extra"])
            seen_paths = set()
            for paths in row["differences"].values():
                validate_archive_paths(paths)
                require(seen_paths.isdisjoint(paths), "archive path appears in conflicting difference groups")
                seen_paths.update(paths)
            require(row["ok"] == (not row["differences"]), "archive result contradicts its differences")
        else:
            raise ValueError("unknown kind of diff check")
    else:
        fields(row, identity)


def copy_evidence_count(rows):
    """Return the copies established by one identity or rule scope."""
    checks = defaultdict(list)
    mismatches = defaultdict(list)
    for row in rows:
        if "check" in row:
            checks[row["check"]].append(row)
        else:
            mismatches[row.get("skill")].append(row)

    # Each configured check runs on every copy. A setting appears only on failure.
    counts = {len(results) for results in checks.values()}
    require(len(counts) <= 1, "per-copy checks disagree on the number of copies")
    failures = max(map(len, mismatches.values()), default=0)
    for results in mismatches.values():
        require(len({r["expected"] for r in results}) == 1, "conflicting expected settings")
    copies = next(iter(counts), failures)
    require(copies >= failures, "more setting mismatches than checked copies")

    exclusions = checks.get("forbidden_version", ())
    excluded_sets = {frozenset(r["forbidden_versions"]) for r in exclusions if "forbidden_versions" in r}
    require(len(excluded_sets) <= 1, "conflicting version exclusion lists")
    excluded_versions = next(iter(excluded_sets), ())
    for pin, field in (("expected_version", "observed"), ("expected_sha256", "sha256")):
        pinned = checks.get(pin, ())
        if not pinned:
            continue
        expected = pinned[0]["expected"]
        require(all(row["expected"] == expected for row in pinned), f"conflicting {pin} values")
        if pin == "expected_version":
            require(expected not in excluded_versions, "required version is also excluded")
        if exclusions:
            observed = Counter(row["observed"] for row in pinned)
            require(observed == Counter(row.get(field) for row in exclusions),
                    f"{pin} observations disagree with excluded-version evidence")
    return copies


def report_counts(missing, single_entries, overflows):
    """Collect complete rule selectors and their per-layer overflow projections."""
    counts = {}
    full = {}
    for rows, field in ((missing, None), (single_entries, "count"), (overflows, "copies_over_one")):
        seen = set()
        for row in rows:
            key = selector_key(row)
            require(key not in seen, "duplicate count for the same selector")
            seen.add(key)
            count = row[field] if field else 0
            if field == "copies_over_one":
                count += 1
            else:
                # Only a missing rule and its zero single-entry count can share a selector.
                require(all(key == old or not overlap(row, previous) for old, previous in full.items()),
                        "overlapping rule selectors in reported counts")
                full[key] = row
            if key in counts:
                require(counts[key][1] == count, "conflicting counts for the same selector")
            counts[key] = row, count
    return counts.values()


def validate_named_evidence(groups):
    checks = groups["checks"]
    single_entries = [r for r in checks if r["check"] == "single_entry"]
    overflows = [r for r in groups["extra"] if "copies_over_one" in r]
    excluded = {(r["layer"], r["source"]) for r in groups["extra"] if "source" in r}
    source_duplicates = [r for r in groups["duplicate"] if "sources" in r]
    cross_duplicate = any("layers" in r for r in groups["duplicate"])

    # Cross-layer duplicates may report a raw spelling. The other groups identify rules.
    known = checks or groups["missing"] or groups["extra"] or groups["state_mismatch"] or source_duplicates
    require(not (known and groups["unclassified"]), "known rule name also appears as unclassified")

    evidence = defaultdict(list)
    for row in [*checks, *groups["state_mismatch"]]:
        if row.get("check") != "single_entry":
            identity = row["layer"], row["source"]
            require(identity not in excluded, "excluded copy also has a policy check or state mismatch")
            evidence[identity].append(row)
    observed = {}
    for identity, rows in evidence.items():
        with row_context(f"layer {identity[0]!r}, source {identity[1]!r}"):
            observed[identity] = copy_evidence_count(rows)
    for duplicate in source_duplicates:
        for source in duplicate["sources"]:
            observed.setdefault((duplicate["layer"], source), 1)

    counts = report_counts(groups["missing"], single_entries, overflows)
    # All-source rules cannot declare aliases. If they cover both layers,
    # a cross-layer finding for this name proves a selected copy in each.
    unaliased = {row.get("layer") for row, count in counts if "sources" not in row}
    both_layers = None in unaliased or CROSS_LAYER_DUPLICATE_LAYERS <= unaliased
    for selector, count in counts:
        name, layer, sources = selector_key(selector)
        minimum = Counter()
        selected = []
        for (other_layer, source), copies in observed.items():
            if (layer is None or layer == other_layer) and (not sources or source in sources):
                minimum[other_layer] += copies
                selected.extend(evidence.get((other_layer, source), ()))
        require(not any((layer is None or layer == other_layer) and (not sources or source in sources)
                        for other_layer, source in excluded),
                "excluded copy falls within a non-absent rule selector")
        for overflow in overflows:
            if overlap(selector, overflow):
                require(sources == frozenset(overflow.get("sources", ())),
                        "overlapping copy counts have different source selectors")
                other_layer = overflow["layer"]
                minimum[other_layer] = max(minimum[other_layer], overflow["copies_over_one"] + 1)
        if cross_duplicate and both_layers and not sources:
            for other_layer in CROSS_LAYER_DUPLICATE_LAYERS:
                if layer is None or layer == other_layer:
                    minimum[other_layer] = max(minimum[other_layer], 1)
        require(count >= sum(minimum.values()), "reported count is lower than the observed copies")
        established = copy_evidence_count(selected)
        if any("check" in row for row in selected):
            require(count == established, "reported count differs from the per-copy checks")


def validate_report_evidence(report):
    by_name = defaultdict(lambda: defaultdict(list))
    for group in RESULT_GROUPS:
        for row in report[group]:
            by_name[row["name"]][group].append(row)
    for name, groups in by_name.items():
        with row_context(f"report evidence for {name!r}"):
            validate_named_evidence(groups)


def validate_policy_report(report, *, retry):
    digests = ["baseline_sha256", "table_sha256", "read_sha256"]
    require(isinstance(report, dict) and report.keys() == {*RESULT_GROUPS, *digests},
            "record requires a policy diff report for a Markdown baseline")
    for field in digests:
        require(re.fullmatch(r"[0-9a-f]{64}", label(report[field])), "invalid diff input SHA-256")
    missing = set()
    installed_copies = set()
    for key in RESULT_GROUPS:
        rows = report[key]
        if not isinstance(rows, list):
            raise ValueError("expected an array of diff results")
        for index, row in enumerate(rows, 1):
            name = row.get("name") if isinstance(row, dict) else None
            with row_context(row_location(key, index, name)):
                validate_result(key, row, missing, retry)
                if key == "missing":
                    missing.add(selector_key(row))
                elif key == "checks" and row["check"] == "archive":
                    copy = row["installed"]
                    require(copy not in installed_copies, "installed copy reused for distinct archive checks")
                    installed_copies.add(copy)
    validate_report_evidence(report)


def mapped_section(args, report):
    headings = read_json(args.account_map)
    reference = args.account_ref.read_text(encoding="utf-8").removesuffix("\n")
    if not isinstance(headings, dict) or not all(single_line(k) and single_line(v)
                                                 for k, v in headings.items()):
        raise ValueError("account map requires single-line references and headings")
    if len(set(headings.values())) != len(headings):
        raise ValueError("account section headings must be unique")
    if not single_line(reference) or reference not in headings:
        raise ValueError("account reference does not select a heading")
    title = headings[reference].translate(MARKDOWN_ESCAPES)
    lines = ["## " + title, ""]
    for key, group_title in RESULT_GROUPS.items():
        rows = report[key]
        if key == "checks":
            failed = sum(not row["ok"] for row in rows)
            lines.append(f"{group_title} ({failed} failed of {len(rows)})")
        else:
            lines.append(f"{group_title} ({len(rows)})")
        lines.append("")
        lines.extend("    " + json.dumps(row, sort_keys=True) for row in rows)
        if rows:
            lines.append("")
    return ("\n".join(lines).rstrip() + "\n").encode()


@contextmanager
def stage_baseline_digest(path, result, replay):
    if path is None:
        yield
        return
    data = (result + "\n").encode()
    if path.exists():
        if not replay or read_private_record_file(path, len(data) + 1) != data:
            raise ValueError("baseline digest destination already exists with a conflicting record")
        yield
    else:
        with staged_record_file(path, data) as stage:
            yield stage


def check_markdown_baseline(path, before):
    message = "record requires a Markdown baseline; JSON inputs cannot be extended"
    require(not path.name.lower().endswith(".json"), message)

    def reject_non_json_constant(token):
        raise json.JSONDecodeError("non-JSON numeric constant", token, 0)

    try:
        # Classify syntax without converting numbers or requiring unique keys.
        json.loads(before, parse_int=str, parse_float=str, parse_constant=reject_non_json_constant)
    except json.JSONDecodeError:
        return
    except RecursionError as error:
        raise ValueError("cannot establish the format of a deeply nested baseline") from error
    raise ValueError(message)


def record_locked(args):
    check_paths(args)
    current = args.baseline.read_bytes()
    current.decode("utf-8")
    require(b"\x00" not in current, "record requires a UTF-8 text baseline without NUL bytes")
    before = current
    recorded_digest = None
    existing = read_private_record_file(args.evidence) if args.evidence.exists() else None
    if existing is not None:
        saved = json.loads(existing)
        size = saved.get("baseline_before_bytes") if isinstance(saved, dict) else None
        if type(size) is not int or not 0 <= size <= len(current):
            raise ValueError("existing evidence does not identify this baseline")
        before = current[:size]
        recorded_digest = saved.get("baseline_after_sha256")
    report = read_json(args.report)
    validate_policy_report(report, retry=existing is not None)
    if report["baseline_sha256"] != digest(before):
        raise ValueError("report must identify the baseline used for the diff")
    check_markdown_baseline(args.baseline, before)
    section = args.section.read_bytes() if args.section else mapped_section(args, report)
    require(b"\x00" not in section, "a Markdown section cannot contain NUL bytes")
    after = append_section(before, section, recorded_digest)
    evidence = {
        "baseline_before_bytes": len(before),
        "baseline_before_sha256": digest(before),
        "baseline_after_sha256": digest(after),
        "section_sha256": digest(section),
        "report": report,
    }
    data = (json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    checksum = (digest(data) + "\n").encode()
    if existing is not None and existing != data:
        raise ValueError("existing evidence belongs to a different record")
    if current != before and not current.startswith(after):
        raise ValueError("baseline changed after this report")
    existing_sum = read_private_record_file(args.checksum, len(checksum) + 1) if args.checksum.exists() else None
    if existing_sum is not None and existing_sum != checksum:
        raise ValueError("existing checksum belongs to a different record")
    result = digest(after if before == current else current)
    with stage_baseline_digest(args.output, result, replay=existing is not None) as staged_digest:
        # A previous attempt may have published a name before its directory sync failed.
        if existing is None:
            publish(args.evidence, data)
        sync_directory(args.evidence.parent)
        if existing_sum is None:
            publish(args.checksum, checksum)
        sync_directory(args.checksum.parent)
        # Newly published files can expose aliases on a case-insensitive filesystem.
        check_paths(args)
        if (read_private_record_file(args.evidence, len(data) + 1) != data
                or read_private_record_file(args.checksum, len(checksum) + 1) != checksum):
            raise ValueError("record evidence or checksum changed before the append")
        if staged_digest is not None:
            os.link(staged_digest, args.output)
        if args.output is not None:
            sync_directory(args.output.parent)
    if before == current:
        mode = stat.S_IMODE(args.baseline.stat().st_mode)
        with staged_record_file(args.baseline, after, mode) as temporary:
            if args.baseline.read_bytes() != current:
                raise ValueError("baseline changed before the append")
            temporary.replace(args.baseline)
    sync_directory(args.baseline.parent)
    return result


def run(args):
    # The directory inode stays stable when the baseline is replaced.
    lock = os.open(args.baseline.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = record_locked(args)
    finally:
        os.close(lock)
    if args.output is None:
        print(result)
