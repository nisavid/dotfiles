"""Validate baseline-backed rules and compare offline inventory evidence."""
from collections import Counter, defaultdict
import hashlib
import json
import re
from pathlib import Path

from archive_compare import compare_archive, relative_path
from output import write_report


PRESENCE_STATES = ("enabled", "disabled", "installed")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def read_json(path):
    return parse_json(path.read_bytes())


def parse_json(data):
    return json.loads(data, object_pairs_hook=unique_keys,
                      parse_constant=lambda value: require(False, f"invalid JSON number {value}"))


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), "expected a JSON object")
    missing = set(required) - obj.keys()
    unknown = obj.keys() - set(required) - set(optional)
    require(not missing, f"missing fields: {sorted(missing)}")
    require(not unknown, f"unknown fields: {sorted(unknown)}")


def label(value):
    require(isinstance(value, str) and value and value.strip() == value, "expected nonempty text")
    return value


def text_list(value):
    require(isinstance(value, list) and value, "expected nonempty text list")
    for item in value:
        label(item)
    require(len(value) == len(set(value)), "duplicate list entry")


def validate_rule(row, layers):
    fields(row, ["name", "want", "versions", "cite"],
           ["sources", "aliases", "layer", "allowed_states", "skills", "single_entry",
            "forbidden_versions", "archive"])
    label(row["name"])
    require(row["want"] in ("installed", "enabled", "disabled", "absent", "optional"),
            "unknown required state")
    require(row["versions"] == "follow-listing", "unknown version policy")
    if "layer" in row:
        require(label(row["layer"]) in layers, "unknown rule layer")
    for key in ("sources", "allowed_states", "forbidden_versions"):
        if key in row:
            text_list(row[key])
    if "aliases" in row:
        aliases = row["aliases"]
        require(isinstance(aliases, dict) and aliases, "expected aliases by source")
        for source, names in aliases.items():
            require(source in row.get("sources", ()), "alias source must be selected by the rule")
            text_list(names)
            require(row["name"] not in names, "alias repeats the rule name")
    if "allowed_states" in row:
        require(not set(row["allowed_states"]).intersection(PRESENCE_STATES),
                "allowed_states accepts distinct observed states only")
    if "skills" in row:
        skills = row["skills"]
        require(isinstance(skills, dict) and skills, "expected skill settings")
        for name, value in skills.items():
            label(name)
            require(type(value) is bool, "expected boolean skill setting")
    if "single_entry" in row:
        require(type(row["single_entry"]) is bool, "expected boolean single_entry")
    if "archive" in row:
        relative_path(label(row["archive"]))
    if row["want"] == "absent":
        require(not ({"archive", "skills", "single_entry", "forbidden_versions"} & row.keys()),
                "checks on an excluded entry are ambiguous")


def listing_names(rule, source):
    return {rule["name"], *rule.get("aliases", {}).get(source, ())}


def overlap(left, right):
    if "layer" in left and "layer" in right and left["layer"] != right["layer"]:
        return False
    for source in left.get("sources", right.get("sources", [None])):
        if "sources" not in right or source in right["sources"]:
            if listing_names(left, source) & listing_names(right, source):
                return True
    return False


def read_table(path):
    table = path.read_bytes()
    policy = parse_json(table)
    fields(policy, ["format", "counts", "rules"])
    require(type(policy["format"]) is int and policy["format"] == 1, "unsupported format")
    require(isinstance(policy["counts"], dict) and policy["counts"], "missing layer counts")
    for layer, bounds in policy["counts"].items():
        label(layer)
        require(isinstance(bounds, list) and len(bounds) == 2
                and all(type(n) is int for n in bounds) and 0 <= bounds[0] <= bounds[1],
                "invalid row-count bounds")
    return policy, hashlib.sha256(table).hexdigest()


def validate(args):
    baseline = args.baseline.read_bytes()
    lines = re.split(r"\r\n?|\n", baseline.decode("utf-8"))
    policy, table_digest = read_table(args.table)
    require(isinstance(policy["rules"], list) and policy["rules"], "expected nonempty rules")
    for index, row in enumerate(policy["rules"]):
        validate_rule(row, policy["counts"])
        require(not any(overlap(old, row) for old in policy["rules"][:index]),
                "overlapping rule selectors")
        fields(row["cite"], ["line", "text"])
        line = row["cite"]["line"]
        cited = row["cite"]["text"]
        require(type(line) is int and 1 <= line <= len(lines) and isinstance(cited, str)
                and cited.strip() and cited == lines[line - 1], "baseline citation does not match")
    return policy, hashlib.sha256(baseline).hexdigest(), table_digest


def observed_layers(data, row_layers):
    observed = set(row_layers)
    if "layers" not in data:
        return observed
    text_list(data["layers"])
    declared = set(data["layers"])
    require(observed <= declared, "read contains an undeclared layer")
    return declared


def validate_observation(row):
    fields(row, ["name", "source", "layer", "state"], ["version", "skills", "installed", "sha256"])
    for key in ("name", "source", "layer", "state"):
        label(row[key])
    for key in ("version", "installed"):
        if key in row:
            label(row[key])
    if "sha256" in row:
        require(re.fullmatch(r"[0-9a-f]{64}", label(row["sha256"])), "invalid observed SHA-256")
    if "skills" in row:
        require(isinstance(row["skills"], dict), "expected observed skill settings")
        for key, enabled in row["skills"].items():
            label(key)
            require(type(enabled) is bool, "expected observed boolean skill setting")


def observations(data, bounds):
    fields(data, ["plugins"], ["row_count", "layers"])
    rows = data["plugins"]
    require(isinstance(rows, list), "plugins must be an array")
    if "row_count" not in data:
        fields(data, ["plugins"])
        layer = "inventory" if set(bounds) == {"inventory"} else "desktop"
        converted = []
        for row in rows:
            fields(row, ["id", "name", "enabled", "installPath"])
            name, sep, source = label(row["id"]).rpartition("@")
            require(sep and name == row["name"] and type(row["enabled"]) is bool,
                    "invalid Desktop row")
            label(row["installPath"])
            converted.append(dict(name=name, source=source, layer=layer,
                                  state="enabled" if row["enabled"] else "disabled"))
        rows = converted
    else:
        require(type(data["row_count"]) is int and data["row_count"] == len(rows),
                "saved row count does not match rows")
    for row in rows:
        validate_observation(row)
    counts = Counter(row["layer"] for row in rows)
    layers = {layer} if "row_count" not in data else observed_layers(data, counts)
    require(layers == set(bounds), "missing or unexpected layer")
    for layer, (low, high) in bounds.items():
        require(low <= counts[layer] <= high, f"implausible row count for {layer}")
    return rows


def selected(rule, obs):
    return (rule.get("layer", obs["layer"]) == obs["layer"]
            and ("sources" not in rule or obs["source"] in rule["sources"])
            and obs["name"] in listing_names(rule, obs["source"]))


def identity(obs):
    return {key: obs[key] for key in ("name", "source", "layer")}


def row_description(obs):
    return f"{obs['name']!r} from {obs['source']!r} in layer {obs['layer']!r}"


def pairwise_input(path, bounds):
    saved = path.read_bytes()
    grouped = defaultdict(list)
    for row in observations(parse_json(saved), {"inventory": bounds}):
        require(row["state"] in PRESENCE_STATES, "read contains an unknown state")
        grouped[row["name"]].append(row.get("version"))
    return grouped, hashlib.sha256(saved).hexdigest()


def compare_pair(args):
    require(args.store is None and args.installations is None,
            "archive inputs require a policy comparison")
    table, table_digest = read_table(args.table)
    require(table["rules"] == [], "pairwise comparison needs an empty rules array")
    fields(table["counts"], ["baseline", "read"])
    first, first_digest = pairwise_input(args.baseline, table["counts"]["baseline"])
    second, second_digest = pairwise_input(args.read, table["counts"]["read"])
    version_differences = []
    unavailable = []
    for name in sorted(first.keys() & second.keys()):
        if None in first[name] or None in second[name]:
            unavailable.append(name)
        elif Counter(first[name]) != Counter(second[name]):
            version_differences.append({"name": name, "baseline": sorted(first[name]),
                                        "read": sorted(second[name])})
    sides = {"baseline": first, "read": second}
    report = {
        "baseline_sha256": first_digest, "read_sha256": second_digest, "table_sha256": table_digest,
        "row_counts": {side: sum(map(len, groups.values())) for side, groups in sides.items()},
        "distinct_names": {side: len(groups) for side, groups in sides.items()},
        "only_in_baseline": sorted(first.keys() - second.keys()),
        "only_in_read": sorted(second.keys() - first.keys()),
        "repeated_names": {side: {name: len(rows) for name, rows in groups.items() if len(rows) > 1}
                           for side, groups in sides.items()},
        "version_differences": version_differences,
        "version_not_observed": unavailable,
    }
    write_report(args.output, report)


def compare(args):
    if args.pairwise:
        return compare_pair(args)
    policy, digest, table_digest = validate(args)
    saved = args.read.read_bytes()
    rows = observations(parse_json(saved), policy["counts"])
    report = {key: [] for key in ("missing", "extra", "duplicate", "state_mismatch",
                                  "unclassified", "checks")}
    report.update(baseline_sha256=digest, table_sha256=table_digest,
                  read_sha256=hashlib.sha256(saved).hexdigest())
    bindings = read_json(args.installations) if args.installations else {}
    require(isinstance(bindings, dict), "expected a map of installed copies")
    used_installations = set()
    enabled_layers = defaultdict(set)
    required_sources = defaultdict(set)
    excluded_sources = defaultdict(set)
    known_names = {rule["name"] for rule in policy["rules"]}
    for obs in rows:
        rule = next((rule for rule in policy["rules"] if selected(rule, obs)), None)
        state = obs["state"]
        if rule is not None:
            if state not in PRESENCE_STATES and state not in rule.get("allowed_states", ()):
                raise ValueError(f"read contains an unknown state {state!r} for {row_description(obs)}")
        if state == "enabled" and obs["layer"] in ("synced", "desktop"):
            name = rule["name"] if rule is not None else obs["name"]
            enabled_layers[name].add(obs["layer"])
        if rule is None:
            if obs["name"] in known_names:
                report["extra"].append(identity(obs))
            else:
                report["unclassified"].append(dict(identity(obs), state=state))
        elif rule["want"] == "absent":
            excluded_sources[rule["name"], obs["layer"]].add(obs["source"])
        elif rule["want"] != "optional":
            required_sources[rule["name"], obs["layer"]].add(obs["source"])
    for name, layers in sorted(enabled_layers.items()):
        if len(layers) > 1:
            report["duplicate"].append(dict(name=name, layers=sorted(layers)))
    for key in sorted(required_sources.keys() & excluded_sources.keys()):
        name, layer = key
        for required in sorted(required_sources[key]):
            for excluded in sorted(excluded_sources[key]):
                report["duplicate"].append(dict(name=name, layer=layer, sources=sorted([required, excluded])))
    for rule in policy["rules"]:
        group = [obs for obs in rows if selected(rule, obs)]
        selector = {key: rule[key] for key in ("name", "sources", "layer") if key in rule}
        want = rule["want"]
        if not group and want not in ("absent", "optional"):
            report["missing"].append(selector)
        per_layer = Counter(obs["layer"] for obs in group)
        for layer, count in sorted(per_layer.items()):
            if count > 1 and want != "absent":
                report["extra"].append(dict(selector, layer=layer, copies_over_one=count-1))
                if rule.get("single_entry"):
                    sources = sorted({obs["source"] for obs in group if obs["layer"] == layer})
                    if len(sources) > 1:
                        report["duplicate"].append(dict(name=rule["name"], layer=layer, sources=sources))
        if rule.get("single_entry"):
            count = len(group)
            ok = count <= 1 if want == "optional" else count == 1
            report["checks"].append(dict(selector, check="single_entry", count=count, ok=ok))
        for obs in group:
            item = dict(identity(obs), name=rule["name"])
            if want == "absent":
                report["extra"].append(item)
            elif want in ("enabled", "disabled") and obs["state"] != want:
                if obs["state"] == "installed":
                    raise ValueError(f"read lacks enabled state for {row_description(obs)}")
                if obs["state"] not in rule.get("allowed_states", []):
                    report["state_mismatch"].append(dict(item, expected=want, observed=obs["state"]))
            for skill, desired in rule.get("skills", {}).items():
                if skill not in obs.get("skills", {}):
                    raise ValueError(f"read lacks setting for skill {skill!r} for {row_description(obs)}")
                value = obs["skills"][skill]
                if value != desired:
                    report["state_mismatch"].append(dict(item, skill=skill, expected=desired,
                                                         observed=value))
            if "forbidden_versions" in rule:
                if "version" not in obs:
                    raise ValueError(f"read lacks version for {row_description(obs)}")
                version = obs["version"]
                check = dict(item, check="forbidden_version", observed=version,
                             ok=version not in rule["forbidden_versions"])
                if "sha256" in obs:
                    check["sha256"] = obs["sha256"]
                report["checks"].append(check)
            if "archive" in rule:
                key = obs.get("installed")
                require(args.store and key in bindings, "archive check lacks store or installed copy")
                tree = args.installations.parent / label(bindings[key])
                changes = compare_archive(args.store, rule["archive"], tree,
                                          used_installations=used_installations)
                report["checks"].append(dict(item, check="archive", installed=key,
                                             ok=not changes, differences=changes))
    write_report(args.output, report)


def add_parser(subparsers):
    for name, run in [("validate", validate), ("diff", compare)]:
        parser = subparsers.add_parser(name)
        parser.add_argument("--baseline", type=Path, required=True)
        parser.add_argument("--table", type=Path, required=True)
        if name == "diff":
            parser.add_argument("--read", type=Path, required=True)
            parser.add_argument("--pairwise", action="store_true", help="compare two saved inventory reads")
            parser.add_argument("--output", type=Path, help="write the JSON report to a new file")
            parser.add_argument("--store", type=Path)
            parser.add_argument("--installations", type=Path)
        parser.set_defaults(run=run)
