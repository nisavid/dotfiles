"""Compare a page observation to the synced projection of a CLI listing."""
import os
from collections import Counter, defaultdict
from pathlib import Path
import subprocess

from inventory import (declared_layers, label, observation_location, parse_json, read_json, row_context,
                       row_location, validate_observation)
from output import save_new, write_report


def add_parser(subparsers):
    parser = subparsers.add_parser("probe", help="compare page and CLI observations")
    parser.add_argument("--page", type=Path, required=True)
    listing = parser.add_mutually_exclusive_group(required=True)
    listing.add_argument("--save-cli", type=Path, help="capture the CLI listing in a new file")
    listing.add_argument("--read-cli", type=Path, help="compare an existing CLI capture offline")
    parser.add_argument("--output", type=Path, help="write the comparison to a new JSON file")
    parser.set_defaults(run=run)


def source_id(value):
    slug, sep, source = label(value).rpartition("@")
    if not sep:
        raise ValueError("expected a source-qualified plugin id")
    return label(slug), label(source)


def captured_entries(data):
    if "plugins" in data or "fields" in data:
        raise ValueError("ambiguous page capture format")
    rows = data["rows"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("capture needs a nonempty row array")
    count = data.get("row_count", len(rows))
    if type(count) is not int or count != len(rows):
        raise ValueError("capture row_count must match observed rows")
    entries = []
    for index, row in enumerate(rows, 1):
        name = row.get("name") if isinstance(row, dict) else None
        with row_context(row_location("page", index, name)):
            if not isinstance(row, dict) or type(row.get("enabled")) is not bool:
                raise ValueError("expected captured row with boolean enabled")
            entries.append((label(row.get("name")),
                            label(row.get("marketplace")),
                            "enabled" if row["enabled"] else "disabled"))
    return entries


def page_entries(data):
    if not isinstance(data, dict):
        raise ValueError("expected a page object")
    native = "rows" in data
    # Native captures require both flags. Earlier formats may omit them.
    default = None if native else False
    if any(data.get(flag, default) is not False for flag in ("has_more", "degraded")):
        raise ValueError("capture is incomplete or degraded")
    if native:
        return captured_entries(data)
    if not isinstance(data.get("plugins"), list):
        raise ValueError("page needs a plugins array")
    rows = data["plugins"]
    if "fields" in data:
        if data["fields"] != ["name@marketplace", "display_name", "authored_version"]:
            raise ValueError("unrecognized positional page fields")
        if not rows:
            raise ValueError("page contains no observations")
        if "row_count" in data and (
            type(data["row_count"]) is not int or data["row_count"] != len(rows)
        ):
            raise ValueError("page row_count must match observed rows")
        entries = []
        for index, row in enumerate(rows, 1):
            name = row[0] if isinstance(row, list) and row else None
            with row_context(row_location("page", index, name)):
                if (not isinstance(row, list) or len(row) != 3
                        or not all(isinstance(value, str) for value in row)):
                    raise ValueError("expected three text fields in each positional page row")
                name, source = source_id(row[0])
                entries.append((name, source, None))
        return entries
    if type(data.get("row_count")) is not int or data["row_count"] != len(rows):
        raise ValueError("page row_count must match observed rows")
    declared = declared_layers(data)
    for index, row in enumerate(rows, 1):
        with row_context(observation_location("page", index, row)):
            validate_observation(row, declared)
    entries = [(row["name"], row["source"], row["state"]) for row in rows if row["layer"] == "page"]
    if not entries:
        raise ValueError("page contains no page-layer entries")
    return entries


def cli_entries(data):
    if not isinstance(data, list):
        raise ValueError("CLI output needs a row array")
    entries = []
    for index, row in enumerate(data, 1):
        name = row.get("id") if isinstance(row, dict) else None
        with row_context(row_location("CLI", index, name)):
            if not isinstance(row, dict) or type(row.get("enabled")) is not bool:
                raise ValueError("expected CLI row with boolean enabled")
            slug, source = source_id(row.get("id"))
            scope = label(row.get("scope"))
            if (scope == "synced") != (source == "synced"):
                raise ValueError("CLI synced scope and id disagree")
            if scope == "synced":
                entries.append((slug, "enabled" if row["enabled"] else "disabled"))
    return entries


def compare(page, cli):
    known_states = {"enabled", "disabled"}
    observed = defaultdict(Counter)
    listed = defaultdict(Counter)
    unavailable = set()
    has_known_state = False

    sources = defaultdict(set)
    for name, source, state in page:
        sources[name].add(source)
        if state in known_states:
            has_known_state = True
        else:
            unavailable.add(name)
            state = None
        observed[name][state] += 1
    for name, state in cli:
        listed[name][state] += 1

    page_only, cli_only = [], []
    for name in sorted(observed.keys() | listed.keys()):
        expected, actual = observed[name], listed[name]
        unknown = expected.pop(None, 0)
        missing = expected - actual
        remaining = actual - expected
        available = sum(remaining.values())
        if unknown > available:
            missing[None] = unknown - available

        # Unknown page rows can account for any remaining CLI state. For each
        # state, report only the count that stays extra under every pairing.
        extra = Counter({state: count - unknown for state, count in remaining.items()
                         if count > unknown})
        unattributed = available - unknown - sum(extra.values())
        if unattributed > 0:
            extra[None] = unattributed
        for rows, counts in ((page_only, missing), (cli_only, extra)):
            for state in sorted(counts, key=lambda state: (state is None, state)):
                rows.append({"name": name, "state": state, "count": counts[state]})

    ambiguous = sorted(name for name, candidates in sources.items() if len(candidates) > 1)
    if page_only or cli_only:
        status = "different"
    elif ambiguous or unavailable:
        status = "inconclusive"
    else:
        status = "match"
    return {
        "projection": (["name", "enabled", "multiplicity"] if has_known_state
                       else ["name", "multiplicity"]),
        "state_unavailable": sorted(unavailable),
        "status": status,
        "ambiguous_sources": ambiguous,
        "page_only": page_only,
        "cli_only": cli_only,
    }


def run(args):
    page = page_entries(read_json(args.page))
    if args.read_cli is not None:
        cli = cli_entries(read_json(args.read_cli))
        write_report(args.output, compare(page, cli))
        return
    if args.save_cli.parent.resolve() != args.page.parent.resolve():
        raise ValueError("save the CLI output beside the page read")
    if os.path.lexists(args.save_cli):
        raise ValueError("CLI output destination already exists")
    if args.output is not None:
        if os.path.lexists(args.output) or args.output.resolve() == args.save_cli.resolve():
            raise ValueError("comparison requires a separate new output file")
        if not args.output.parent.is_dir():
            raise ValueError("comparison output directory does not exist")
    try:
        result = subprocess.run(
            ["claude", "plugin", "list", "--json"], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60, check=True,
        )
    except subprocess.SubprocessError as error:
        raise ValueError("CLI listing failed") from error
    save_new(args.save_cli, result.stdout)
    cli = cli_entries(parse_json(result.stdout))
    write_report(args.output, compare(page, cli))
