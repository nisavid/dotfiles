#!/usr/bin/env python3
"""Tests for path-v1/git and hooks-off-env-v1.sh, which must sit next to this file as named here.

Usage: python3 hooks-off-v1.test.py [FOLDER]
Everything runs in a temporary folder with its own home folder and Git configuration. It needs Git
2.55.0 or later at /usr/bin/git. With FOLDER, path-v1/git is taken from there, to show which checks
another version of it fails.

"plain" means git itself: where a hook should run, plain must run it, or the test proves nothing.
"wrapper" means path-v1/git. In most cases, a program that removes the GIT_* variables starts it,
with path-v1 first on PATH. "session" means the environment that hooks-off-env-v1.sh makes: path-v1
first on PATH, and the settings as GIT_CONFIG_COUNT variables. "ahead" means that session after a
command has put another folder with a plain git first on PATH.
"""
import pathlib, re, resource, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
TEXTS = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE
WRAPPER = str(TEXTS / "path-v1")
ENVFILE = HERE / "hooks-off-env-v1.sh"
TAIL = " Don't call Git by another path. Tell whoever you work for.\n"
BOX = pathlib.Path(tempfile.mkdtemp()).resolve()
BASE, RUN, LOG, FILES = BOX / "base", BOX / "run", BOX / "log", BOX / "files"
ENV = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", TMPDIR=str(BOX), HOME=str(BOX / "home"),
           XDG_CONFIG_HOME=str(BOX / "xdg"), GIT_CONFIG_GLOBAL=str(BOX / "global"),
           GIT_CONFIG_SYSTEM=str(BOX / "system"), GIT_EDITOR="true", GIT_PAGER="cat",
           GIT_CEILING_DIRECTORIES=str(BOX))
WRAPPED = dict(ENV, PATH=f"{WRAPPER}:{ENV['PATH']}")
SESSION, AHEAD = {}, {}  # filled by env_file()
EVENTS = """applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit
    prepare-commit-msg commit-msg post-commit pre-rebase post-checkout post-merge pre-push
    pre-receive update proc-receive post-receive post-update reference-transaction receive-report
    push-to-checkout pre-auto-gc post-rewrite sendemail-validate fsmonitor-watchman p4-changelist
    p4-prepare-changelist p4-post-changelist p4-pre-submit post-index-change""".split()
KNOWN = []  # the events of these that the installed Git knows, filled by known_events()
PLACES = ["hooks folder", "core.hooksPath, local", "core.hooksPath, worktree",
          "core.hooksPath, included"]
STRIP = """import os, subprocess, sys
keep = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_EDITOR", "GIT_PAGER")
env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in keep}
sys.exit(subprocess.run(["git", *sys.argv[1:]], env=env).returncode)
"""
# Enough loose objects for "git gc --auto" with gc.auto=1.
LOOSE = ("for i in 1 2 3 4 5 6 7 8 9; do n=0; while [ $n -lt 60 ]; do "
         "echo $i$n | git hash-object -w --stdin; n=$((n+1)); done; done >/dev/null; ")
COMMIT = ["commit", "--allow-empty", "-m", "x"]
count = failures = 0


def check(name, good, detail=""):
    global count, failures
    count += 1
    if not good:
        failures += 1
        print(f"FAIL {name}\n  {detail}")


def sh(folder, script):
    subprocess.run(["sh", "-ec", script], cwd=folder, env=ENV, check=True, capture_output=True)


def append(path, text):
    with open(path, "a") as stream:
        stream.write(text)


def configured(event, name="mine"):
    """Configuration that sets a hook for the event."""
    return (f'[hook "{name}"]\n\tevent = {event}\n\tcommand = "echo configured {event} $PWD '
            f'>>{LOG}; :"\n')


def build():
    for folder in ("home", "xdg", "template", "base", "files"):
        (BOX / folder).mkdir()
    (BOX / "strip").write_text(STRIP)
    (BOX / "system").write_text("")
    (BOX / "global").write_text(
        "[user]\n\tname = Test\n\temail = test@example.invalid\n[init]\n\tdefaultBranch = main\n"
        f"\ttemplateDir = {BOX}/template\n[protocol \"file\"]\n\tallow = always\n"
        "[gc]\n\tauto = 0\n[maintenance]\n\tauto = false\n")
    for event in EVENTS:
        hook = FILES / event
        # Git sends the output of a receive-report hook to the pushing side in place of its report.
        last = "cat\n" if event == "receive-report" else ""
        hook.write_text(f"#!/bin/sh\necho file {event} $PWD >>{LOG}\n{last}")
        hook.chmod(0o755)
    monitor = BOX / "fsmonitor"
    monitor.write_text(f'#!/bin/sh\necho fsmonitor x $PWD >>{LOG}\nprintf "t\\0/\\0"\n')
    monitor.chmod(0o755)
    (BOX / "ahead").mkdir()
    (BOX / "ahead/git").symlink_to("/usr/bin/git")
    # The repositories are built at the place where the copies run, so that paths stay valid.
    RUN.mkdir()
    sh(RUN, """
git init -q --bare remote; git init -q --bare subremote
git init -q seed; cd seed; echo s >s; git add s; git commit -qm seed; git push -q ../subremote main
cd ..; git init -q work; cd work
mkdir dir; echo a >dir/a; git add .; git commit -qm a
git submodule --quiet add "$PWD/../subremote" sub; git commit -qm sub
git branch topic; git branch ahead
git switch -qc side; echo b >b; git add b; git commit -qm b
git format-patch -q -1 -o ..; mv ../0001* ../patch
git switch -q topic; echo c >c; git add c; git commit -qm c
git switch -q ahead; git merge -q --no-ff --no-edit side
git switch -q main; echo d >d; git add d; git commit -qm d
git remote add origin "$PWD/../remote"; git push -q origin main topic
git config extensions.worktreeConfig true; : >.git/config.worktree
git clone -q ../remote ../other; cd ../other; echo e >e; git add e; git commit -qm e
git push -q origin main; cd ../work
git -C sub switch -q main
""")
    RUN.rename(BASE)


def known_events():
    """An older Git does not know every event. The checks that need such an event are skipped."""
    for event in EVENTS:
        done = subprocess.run(["/usr/bin/git", "hook", "run", "--ignore-missing", event], cwd=BASE,
                              env=ENV, capture_output=True, text=True)
        if "unknown hook event" in done.stderr:
            print(f"skip: this Git does not know {event}, so the checks that need it do not run")
        else:
            KNOWN.append(event)


def fresh(place=None, prepare=""):
    """Copy the repositories, prepare the case without hooks, then add the hook files."""
    shutil.rmtree(RUN, ignore_errors=True)
    shutil.copytree(BASE, RUN, symlinks=True)
    for level in ("system", "global"):
        if not (BOX / f"{level}.clean").exists():
            shutil.copy(BOX / level, BOX / f"{level}.clean")
        shutil.copy(BOX / f"{level}.clean", BOX / level)
    if prepare:
        sh(RUN / "work", prepare)
    work = RUN / "work/.git"
    for name, folder in (("work", work), ("sub", work / "modules/sub"), ("remote", RUN / "remote"),
                         ("subremote", RUN / "subremote")) if place else ():
        path = f"[core]\n\thooksPath = {FILES}\n"
        if place == PLACES[0] or (place == PLACES[2] and name != "work"):
            shutil.copytree(FILES, folder / "hooks", dirs_exist_ok=True)
        elif place == PLACES[2]:
            append(folder / "config.worktree", path)
        elif place == PLACES[1]:
            append(folder / "config", path)
        else:
            (RUN / f"{name}.inc").write_text(path)
            append(folder / "config", f"[include]\n\tpath = {RUN}/{name}.inc\n")
    if place:
        append(work / "config", f"[core]\n\tfsmonitor = {BOX}/fsmonitor\n")
    LOG.write_text("")


def sums():
    paths = [BOX / "system", BOX / "global", *RUN.glob("*.inc"), *RUN.glob("*/config"),
             *RUN.glob("*/.git/config*"), RUN / "work/.git/modules/sub/config"]
    return {p: p.read_bytes() for p in paths}


def execute(command, folder="work", env=None):
    done = subprocess.run(command, cwd=RUN / folder, env=env or ENV, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)
    return done, {tuple(line.split(" ", 2)) for line in LOG.read_text().splitlines()}


def wrapper(strip=True):
    """The name, the command, and the environment of the wrapper, for the loops over the forms."""
    command = [sys.executable, str(BOX / "strip")] if strip else [f"{WRAPPER}/git"]
    return "wrapper", command, WRAPPED


def repository(mark):
    return pathlib.Path(mark[2]).relative_to(RUN).parts[0]


def case(name, arguments, folder="work", prepare="", receiver=None, events=()):
    """Run one command with every hook file in place, in each of the four places."""
    for place in PLACES:
        for form, command, env in (("plain", ["/usr/bin/git"], ENV), wrapper(),
                                   ("ahead", [f"{BOX}/ahead/git"], AHEAD)):
            title = f"{name} [{place}] {form}"
            fresh(place, prepare)
            before = sums()
            done, marks = execute([*command, *arguments], folder, env)
            received = {m for m in marks if receiver and repository(m) == receiver}
            sent = marks - received
            if form == "plain":
                check(title, any(m[0] == "file" for m in sent), f"no hook file ran: {done.stderr}")
                check(f"{title}: events", set(events) <= {m[1] for m in sent}, sorted(sent))
            else:
                check(title, not sent, f"hooks ran: {sorted(sent)[:6]}")
            if receiver:
                check(f"{title}: hooks of the receiver run", received, "none ran")
            check(f"{title}: exit", done.returncode == 0, done.stderr[-300:])
            check(f"{title}: configuration", before == sums(), "a configuration file changed")


def hook_files():
    dirty = "echo more >>dir/a"
    case("commit", COMMIT, events=["pre-commit", "commit-msg", "post-commit"])
    case("commit -a", ["commit", "-am", "x"], prepare=dirty)
    case("commit --amend", ["commit", "--amend", "--allow-empty", "-m", "x"],
         events=["post-rewrite"])
    case("commit that starts gc --auto",
         ["-c", "gc.auto=1", "-c", "gc.autoDetach=false", "-c", "maintenance.auto=true", "-c",
          "maintenance.autoDetach=false", "-c", "maintenance.strategy=gc", *COMMIT],
         prepare=LOOSE, events=["pre-auto-gc"])
    case("merge", ["merge", "--no-edit", "side"], events=["pre-merge-commit", "post-merge"])
    case("merge, fast-forward", ["merge", "--ff-only", "ahead"],
         prepare="git reset -q --hard HEAD~1")
    case("rebase", ["rebase", "topic"], events=["pre-rebase"])
    case("rebase --exec", ["rebase", "--exec", "git commit --amend --allow-empty -m x", "topic"])
    case("cherry-pick", ["cherry-pick", "side"])
    case("revert", ["revert", "--no-edit", "HEAD"])
    case("am", ["am", str(RUN / "patch")],
         events=["applypatch-msg", "pre-applypatch", "post-applypatch"])
    case("switch", ["switch", "topic"], events=["post-checkout", "post-index-change"])
    case("checkout", ["checkout", "topic"])
    case("checkout a file", ["checkout", "--", "dir/a"], prepare=dirty)
    case("restore", ["restore", "dir/a"], prepare=dirty)
    case("add", ["add", "-A"], prepare=dirty)
    case("reset", ["reset", "--hard", "HEAD~1"])
    case("stash", ["stash"], prepare=dirty)
    case("tag", ["tag", "-a", "t", "-m", "t"], events=["reference-transaction"])
    case("branch", ["branch", "new"])
    case("fetch", ["fetch", "origin"])
    case("pull, merge", ["pull", "--no-rebase", "--no-edit", "origin", "main"])
    case("pull, rebase", ["pull", "--rebase", "origin", "main"])
    case("worktree add", ["worktree", "add", "-b", "tree", "../tree"])
    case("gc --auto", ["-c", "gc.auto=1", "-c", "gc.autoDetach=false", "gc", "--auto"],
         prepare=LOOSE, events=["pre-auto-gc"])
    case("an alias that starts Git", ["-c", "alias.x=!git commit --allow-empty -m x", "x"])
    case("-C", ["-C", "..", "-C", "work", *COMMIT])
    case("commit in a submodule", COMMIT, "work/sub")
    case("submodule update", ["submodule", "update"],
         prepare="cd sub && git commit -q --allow-empty -m x")
    case("submodule foreach", ["submodule", "foreach", "git commit --allow-empty -m x"])
    programs = subprocess.run(["/usr/bin/git", "--exec-path"], env=ENV, capture_output=True,
                              text=True).stdout.strip()
    if shutil.which("git-send-email", path=programs):
        case("send-email", ["send-email", "--dry-run", "--to=a@example.invalid", "--confirm=never",
                            "--from=b@example.invalid", "--suppress-cc=all", str(RUN / "patch")],
             events=["sendemail-validate"])
    else:
        print("skip: git send-email is not available, so the checks that need it do not run")
    for event in KNOWN:
        case(f"hook run {event}", ["hook", "run", "--ignore-missing", event], events=[event])
    case("push to a path", ["push", str(RUN / "remote"), "side:new"], receiver="remote",
         events=["pre-push"])
    case("push to a file:// URL", ["push", f"file://{RUN}/remote", "side:new"], receiver="remote")


def settings(env):
    """The settings that the GIT_CONFIG_COUNT variables of an environment hold, in order."""
    return [(env[f"GIT_CONFIG_KEY_{n}"], env[f"GIT_CONFIG_VALUE_{n}"])
            for n in range(int(env["GIT_CONFIG_COUNT"]))]


def source(shell, path, env, times=1):
    """Run the env file as Claude Code does, before a command in the same shell. Return the
    environment of that command, and what the file printed."""
    script = '. "$1"\n' * times + 'echo "left:${gitnh_folder-}${gitnh_i-}${gitnh_event-}" >&2\nenv -0'
    done = subprocess.run([shell, "-c", script, shell, str(path)], env=env, capture_output=True,
                          cwd=BOX, stdin=subprocess.DEVNULL)
    after = dict(item.split("=", 1) for item in done.stdout.decode().split("\0") if "=" in item)
    return after, done.stderr.decode()


def env_file():
    """hooks-off-env-v1.sh: what it exports, in bash and zsh, and when it warns or blocks Git."""
    text = ENVFILE.read_text()
    place = "/REPLACE/with/the/folder/that/holds/the/hooks-off/git"
    check("env file: one place for the folder", text.count(place) == 1, text.count(place))
    (BOX / "env.sh").write_text(text.replace(place, WRAPPER))
    (BOX / "env-missing.sh").write_text(text.replace(place, f"{BOX}/no-such-folder"))
    wanted = [("core.hooksPath", "/dev/null"), ("core.fsmonitor", "false"),
              *((f"hook.{event}.enabled", "false") for event in EVENTS)]
    path = f"{WRAPPER}:{ENV['PATH']}"
    shells = ["sh", "bash", *(["zsh"] if shutil.which("zsh", path=ENV["PATH"]) else [])]
    if len(shells) < 3:
        print("skip: zsh is not available, so the env file is not run in it")
    for shell in shells:
        after, said = source(shell, BOX / "env.sh", ENV)
        check(f"env file, {shell}: PATH and the 31 settings", after.get("PATH") == path
              and after.get("GIT_CONFIG_COUNT") == "31" and settings(after) == wanted
              and said == "left:\n", f"{after.get('PATH')} {after.get('GIT_CONFIG_COUNT')} {said}")
        if shell == "sh":
            SESSION.update(ENV, **{key: value for key, value in after.items()
                                   if key == "PATH" or key.startswith("GIT_CONFIG_")})
            AHEAD.update(SESSION, PATH=f"{BOX}/ahead:{path}")
        after, said = source(shell, BOX / "env.sh", ENV, times=3)
        check(f"env file, {shell}: run three times, it adds its settings once",
              after.get("PATH") == path and settings(after) == wanted
              and after.get("GITNH_ENV_BASE") == "0" and said == "left:\n", said)
        for count in ("", "0"):
            after, said = source(shell, BOX / "env.sh", dict(ENV, GIT_CONFIG_COUNT=count))
            check(f"env file, {shell}: GIT_CONFIG_COUNT={count!r}", settings(after) == wanted
                  and said == "left:\n", said)
        mine = dict(ENV, GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="user.name",
                    GIT_CONFIG_VALUE_0="Caller", GIT_CONFIG_KEY_1="x.y", GIT_CONFIG_VALUE_1="z")
        after, said = source(shell, BOX / "env.sh", mine)
        check(f"env file, {shell}: settings of the caller are kept", settings(after) ==
              [("user.name", "Caller"), ("x.y", "z"), *wanted] and said == "left:\n", said)
        again, said = source(shell, BOX / "env.sh", after, times=2)
        check(f"env file, {shell}: run again after settings of the caller", settings(again) ==
              [("user.name", "Caller"), ("x.y", "z"), *wanted]
              and again.get("GITNH_ENV_BASE") == "2" and said == "left:\n", said)
        # A program changed the variables in between: the file adds its settings again.
        for name, change, base in (
                ("took the variables away", {"GIT_CONFIG_COUNT": "0"}, 0),
                ("added one", {"GIT_CONFIG_COUNT": "34", "GIT_CONFIG_KEY_33": "a.b",
                               "GIT_CONFIG_VALUE_33": "c"}, 34),
                ("left a base that is not a number", {"GITNH_ENV_BASE": "2x"}, 33),
                ("left a base that is too large", {"GITNH_ENV_BASE": "99999"}, 33)):
            changed, said = source(shell, BOX / "env.sh", dict(after, **change))
            check(f"env file, {shell}: after a program {name}",
                  settings(changed)[base:] == wanted and changed.get("GITNH_ENV_BASE") == str(base)
                  and changed.get("GIT_CONFIG_COUNT") == str(base + 31) and said == "left:\n",
                  f"{changed.get('GIT_CONFIG_COUNT')} {changed.get('GITNH_ENV_BASE')} {said}")
        # Its own settings were changed, but the count was not: it writes them again.
        broken = dict(after, GIT_CONFIG_VALUE_2=str(FILES), GIT_CONFIG_VALUE_5="true")
        mended, said = source(shell, BOX / "env.sh", broken)
        check(f"env file, {shell}: it writes changed settings of its own again",
              settings(mended) == [("user.name", "Caller"), ("x.y", "z"), *wanted], said)
        for count in ("x", "07", "-1", "1 2", "1234567", "git-hooks-are-not-off"):
            after, said = source(shell, BOX / "env.sh", dict(ENV, GIT_CONFIG_COUNT=count))
            fresh(PLACES[0])
            start = head()
            kept = {key: value for key, value in after.items()
                    if key == "PATH" or key.startswith("GIT_CONFIG_")}
            done, marks = execute(["/usr/bin/git", *COMMIT], "work", dict(ENV, **kept))
            check(f"env file, {shell}: GIT_CONFIG_COUNT={count!r} blocks Git",
                  after.get("GIT_CONFIG_COUNT") == "git-hooks-are-not-off"
                  and said.startswith("git (hooks off): STOP: ") and said.endswith("\nleft:\n")
                  and said.count("\n") == 2 and done.returncode and not marks and head() == start,
                  f"{after.get('GIT_CONFIG_COUNT')} {said} {done.returncode} {sorted(marks)[:3]}")
        after, said = source(shell, BOX / "env-missing.sh", ENV)
        check(f"env file, {shell}: it says so when git is not the hooks-off git",
              said.startswith("git (hooks off): WARNING: ") and said.count("\n") == 2
              and "the comments of hooks-off-env-v1.sh" in said
              and said.endswith(" Tell whoever you work for.\nleft:\n")
              and settings(after) == wanted, said)
    # The variables hold the same settings as the options that the wrapper adds.
    fresh()
    probe = ["config", "--show-scope", "--get-regexp", r"^(hook\.|core\.hookspath$|core\.fsmonitor$)"]
    by_variables, _ = execute(["/usr/bin/git", *probe], "work", SESSION)
    by_options, _ = execute([f"{WRAPPER}/git", *probe], "work", WRAPPED)
    check("env file: the same settings as the wrapper", by_variables.stdout == by_options.stdout
          and by_variables.stdout.count("\n") == 31, by_variables.stdout)


def before_each_command():
    """hooks-off-env-v1.sh runs the wrapper with --version, so the wrapper's refusal line comes
    before every command in a folder whose configuration it refuses, whichever Git the command then
    finds. The command still runs. The last cases are limits: what this misses."""
    config = RUN / "work/.git/config"
    hook = "git (hooks off): refused: the configuration sets a hook: local\thook.mine.event." + TAIL
    branch = ("git (hooks off): refused: the configuration has an include for a branch: "
              "local\tincludeif.onbranch:x.path." + TAIL)
    include = f'[includeIf "onbranch:x"]\n\tpath = {BOX}/system\n'
    plain = "/usr/bin/git rev-parse --git-dir"
    for shell in ("sh", "bash", *(["zsh"] if shutil.which("zsh", path=ENV["PATH"]) else [])):
        for name, text, folder, command, output, said in (
                ("no hook setting", "", "work", "echo ran", "ran\n", ""),
                ("a folder that is not a repository", "", ".", "echo ran", "ran\n", ""),
                ("a hook setting", configured("pre-commit"), "work", "echo ran", "ran\n", hook),
                ("a hook setting, seen from a subfolder", configured("pre-commit"), "work/dir",
                 "echo ran", "ran\n", hook),
                ("an include for a branch", include, "work", "echo ran", "ran\n", branch),
                ("a hook setting, and a command that puts another git first",
                 configured("pre-commit"), "work",
                 f"PATH={BOX}/ahead:/usr/bin:/bin; git rev-parse --git-dir", ".git\n", hook),
                ("a hook setting, and a command that calls Git by its full path",
                 configured("pre-commit"), "work", plain, ".git\n", hook),
                ("a hook setting, and a command that reads standard input",
                 configured("pre-commit"), "work", "cat", "typed\n", hook),
                ("limit: a command that enters the repository later", configured("pre-commit"), ".",
                 f"cd work; {plain}", ".git\n", ""),
                ("limit: a command that writes a hook setting", "", "work",
                 f"/usr/bin/git config hook.jobs 2; {plain}", ".git\n", "")):
            fresh()
            if text:
                append(config, text)
            done = subprocess.run([shell, "-c", f'. "$1"\n{command}', shell, str(BOX / "env.sh")],
                                  cwd=RUN / folder, env=ENV, capture_output=True, text=True,
                                  input="typed\n", timeout=60)
            check(f"before each command, {shell}: {name}", not done.returncode
                  and done.stdout == output and done.stderr == said,
                  f"{done.returncode} {done.stdout!r} {done.stderr!r}")


def session():
    """In the session of the env file, the wrapper takes the variables as its own, and an option
    wins over a variable for the same setting."""
    form, program = "wrapper", f"{WRAPPER}/git"
    fresh(PLACES[0])
    start = head()
    done, marks = execute([program, *COMMIT], "work", SESSION)
    check(f"session: {form} allows the variables", not done.returncode and not marks
          and head() != start and not done.stderr, f"{done.returncode} {done.stderr[-300:]}")
    for name, key, value in (("an event turned on", "hook.pre-commit.enabled", "true"),
                             ("a hook setting", "hook.jobs", "2")):
        fresh(PLACES[0])
        start = head()
        more = dict(SESSION, GIT_CONFIG_COUNT="32", GIT_CONFIG_KEY_31=key,
                    GIT_CONFIG_VALUE_31=value)
        done, marks = execute([program, *COMMIT], "work", more)
        check(f"session: {form} refuses one more variable with {name}",
              done.returncode == 125 and not marks and head() == start
              and done.stderr.endswith(TAIL), f"{done.returncode} {done.stderr[-300:]}")
    # A program in the session that sets its own GIT_CONFIG_COUNT: the options still hold.
    fresh(PLACES[0])
    done, marks = execute([program, *COMMIT], "work", dict(SESSION, GIT_CONFIG_COUNT="0"))
    check(f"session: {form} after a program set its own GIT_CONFIG_COUNT",
          not done.returncode and not marks, f"{sorted(marks)[:3]} {done.stderr[-300:]}")
    # In newer Git, the switch of an event stops its hook file too. In older Git, such as 2.56.1, it
    # stops only configured hooks.
    fresh()
    _, marks = execute(["/usr/bin/git", "-c", f"core.hooksPath={FILES}", "-c",
                        "hook.pre-commit.enabled=false", "hook", "run", "pre-commit"])
    runs = {"core.fsmonitor": True, "core.hooksPath": bool(marks)}
    # A variable of the caller against the options that the wrapper adds: the option wins.
    for key, value, arguments in (("core.fsmonitor", f"{BOX}/fsmonitor", ["status"]),
                                  ("core.hooksPath", str(FILES), COMMIT)):
        mine = dict(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=key, GIT_CONFIG_VALUE_0=value)
        for form, program in (("plain", "/usr/bin/git"), ("wrapper", f"{WRAPPER}/git")):
            fresh()
            done, marks = execute([program, *arguments], "work", dict(ENV, **mine))
            check(f"a variable of the caller sets {key}: {form}", not done.returncode
                  and bool(marks) == (form == "plain"), f"{sorted(marks)[:3]} {done.stderr[-300:]}")
        # The other way round is a limit: an option of the caller replaces the setting, whether it
        # came from a variable or from the wrapper. The monitor then runs. Hook files run too, unless
        # the switch of each event, which is still off, stops them in this Git.
        for form, program in (("plain", "/usr/bin/git"), ("wrapper", f"{WRAPPER}/git")):
            fresh()
            done, marks = execute([program, "-c", f"{key}={value}", *arguments], "work", SESSION)
            check(f"limit, session, {form}: an option that sets {key} replaces the setting",
                  not done.returncode and bool(marks) == runs[key],
                  f"{sorted(marks)[:3]} {done.stderr[-300:]}")
    fresh()
    on = ["-c", f"core.hooksPath={FILES}", "-c", "hook.pre-commit.enabled=true"]
    done, marks = execute(["/usr/bin/git", *on, *COMMIT], "work", SESSION)
    check("limit, session, plain: options that set core.hooksPath and turn an event on run its "
          "hook file", not done.returncode and marks, done.stderr[-300:])
    fresh()
    start = head()
    done, marks = execute([f"{WRAPPER}/git", *on, *COMMIT], "work", SESSION)
    check("session, wrapper: options that set core.hooksPath and turn an event on are refused",
          done.returncode == 125 and not marks and head() == start
          and done.stderr.endswith(TAIL), f"{sorted(marks)[:3]} {done.stderr[-300:]}")


def other_git_first():
    """The session after a command put another git first on PATH. The variables keep hook files
    off (every case of hook_files runs in this form too), and the check of active() says that the
    wrapper is not active. These are the limits: what the other git does not do."""
    found = shutil.which("git", path=AHEAD["PATH"])
    check("ahead: the other git is found first", found == f"{BOX}/ahead/git", found)
    config = RUN / "work/.git/config"
    back = '[hook "pre-commit"]\n\tcommand = true\n'
    for name, text, runs in (("a configured hook", configured("pre-commit"), False),
                             ("a configured hook and hook.pre-commit.command",
                              configured("pre-commit") + back, True)):
        fresh()
        append(config, text)
        start = head()
        done, marks = execute([found, *COMMIT], "work", AHEAD)
        check(f"limit, ahead: {name} is not refused, and the hook {'runs' if runs else 'stays off'}",
              not done.returncode and bool(marks) == runs and head() != start
              and "refused" not in done.stderr, f"{sorted(marks)[:3]} {done.stderr[-300:]}")
        fresh()
        append(config, text)
        start = head()
        done, marks = execute([f"{WRAPPER}/git", *COMMIT], "work", SESSION)
        check(f"session: {name} is refused while the wrapper is first", done.returncode == 125
              and not marks and head() == start and done.stderr.endswith(TAIL), done.stderr[-300:])
    for name, command, env in (
            ("a program that removes the GIT_* variables",
             [sys.executable, str(BOX / "strip"), *COMMIT], AHEAD),
            ("a program that sets its own GIT_CONFIG_COUNT", [found, *COMMIT],
             dict(AHEAD, GIT_CONFIG_COUNT="0")),
            ("options that set core.hooksPath and turn an event on",
             [found, "-c", f"core.hooksPath={FILES}", "-c", "hook.pre-commit.enabled=true",
              *COMMIT], AHEAD)):
        fresh(PLACES[0])
        done, marks = execute(command, "work", env)
        check(f"limit, ahead: {name} runs hooks, and nothing says so",
              marks and not done.returncode and not done.stderr, done.stderr[-300:])


def event_list():
    """The same 29 names here, in both files, and in the documentation of this Git. The
    documentation may lack an event that this Git does not know, but it may not have another."""
    for form, path in (("wrapper", f"{WRAPPER}/git"), ("env file", ENVFILE)):
        names = re.search(r"for gitnh_event in(.*?); do", pathlib.Path(path).read_text(), re.S)[1]
        check(f"{form}: the event list", names.replace("\\", " ").split() == EVENTS, names)
    page = subprocess.run(["/usr/bin/git", "help", "githooks"], capture_output=True, text=True,
                          env=dict(ENV, MANPAGER="cat", MANWIDTH="200"))
    text = re.sub(r".\x08|\x1b\[[0-9;]*m", "", page.stdout)
    section = re.search(r"^HOOKS$(.*?)^[A-Z]", text, re.S | re.M)
    if not section:
        print("skip: git help githooks is not available, so the event list is not compared with it")
        return
    documented = re.findall(r"^ {1,4}([a-z0-9-]+)$", section[1], re.M)
    check("git help githooks has the same events", set(KNOWN) <= set(documented) <= set(EVENTS),
          set(documented) ^ set(KNOWN))


def head():
    return subprocess.run(["/usr/bin/git", "-C", str(RUN / "work"), "rev-parse", "HEAD"], env=ENV,
                          capture_output=True, text=True).stdout


def refuses(name, config=None, text=None, before=(), more=None, folder="work", plain=True,
            strip=True, arguments=COMMIT, dirty=False, reason="the configuration sets a hook: "):
    """A hook setting: plain runs the hook, and the wrapper refuses and runs nothing."""
    for form, command, env in (("plain", ["/usr/bin/git"], ENV), wrapper(strip)):
        fresh()
        if dirty:
            append(RUN / "work/dir/a", "more\n")
        if config:
            append(config, text or configured("pre-commit"))
        start = head()
        done, marks = execute([*command, *before, *arguments], folder, dict(env, **(more or {})))
        if form == "plain":
            check(f"{name}: plain runs the hook", not plain or marks, done.stderr[-300:])
        else:
            check(f"{name}: {form} refuses", done.returncode == 125 and not marks
                  and f": refused: {reason}" in done.stderr and done.stderr.endswith(TAIL)
                  and done.stderr.count("\n") == 1 and head() == start,
                  f"{done.returncode} {sorted(marks)[:3]} {done.stderr[-300:]}")


def configured_hooks():
    work = RUN / "work/.git"
    for level, path in (("system", BOX / "system"), ("global", BOX / "global"),
                        ("local", work / "config"), ("worktree", work / "config.worktree")):
        refuses(f"a hook in the {level} configuration", path)
    (BOX / "included").write_text(configured("pre-commit"))
    refuses("a hook in an included file", work / "config", f"[include]\n\tpath = {BOX}/included\n")
    for key in ("parallel = true", "command = true", "parallel = false", "jobs = 2",
                "enabled = true", "enabled = false"):
        text = configured("pre-commit") + f'[hook "pre-commit"]\n\t{key}\n'
        refuses(f"hook.pre-commit.{key}", work / "config", text, plain=key != "enabled = false")
        refuses(f"only hook.pre-commit.{key}", work / "config",
                f'[hook "pre-commit"]\n\t{key}\n', plain=False)
    refuses("hook.jobs", work / "config", "[hook]\n\tjobs = 2\n", plain=False)
    sets = [f"hook.mine.command=echo configured x $PWD >>{LOG}; :", "hook.mine.event=pre-commit"]
    flags = [word for item in sets for word in ("-c", item)]
    refuses("-c", before=flags)
    refuses("-c after other options", before=["--no-pager", "-C", ".", "--git-dir=.git", *flags])
    refuses("--config-env", before=["--config-env=hook.mine.command=A", "--config-env",
                                    "hook.mine.event=B"],
            more=dict(A=sets[0].split("=", 1)[1], B="pre-commit"))
    refuses("GIT_CONFIG_COUNT", strip=False, more=dict(
        GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="hook.mine.command", GIT_CONFIG_KEY_1=
        "hook.mine.event", GIT_CONFIG_VALUE_0=sets[0].split("=", 1)[1],
        GIT_CONFIG_VALUE_1="pre-commit"))
    refuses("another repository with -C", work / "config", folder="other", before=["-C", "../work"])
    refuses("another repository with --git-dir", work / "config", folder="other",
            before=["--git-dir", "../work/.git", "--work-tree", "../work"])
    refuses("another repository with GIT_DIR", work / "config", folder="other", strip=False,
            more=dict(GIT_DIR="../work/.git", GIT_WORK_TREE="../work"))
    for value in (str(BOX / "system"), "/dev/null", ""):
        refuses(f"a hook, with GIT_CONFIG={value}", work / "config", strip=False,
                more=dict(GIT_CONFIG=value), reason="the variable GIT_CONFIG is set")
    # Plain Git reads the included file in the commands that a rebase starts, not in a switch.
    (BOX / "included").write_text("".join(
        configured(event, event[:6]) + f'[hook "{event}"]\n\tparallel = true\n'
        for event in ("post-checkout", "post-index-change")))
    include = f'[includeIf "%s"]\n\tpath = {BOX}/%s\n'
    for branch in ("topic", "t*"):
        for arguments in (["switch", "topic"], ["rebase", "--autostash", "main", "topic"]):
            refuses(f"an include for the branch {branch}, {arguments[0]}", BOX / "global",
                    include % (f"onbranch:{branch}", "included"), arguments=arguments,
                    dirty=True, plain=arguments[0] == "rebase",
                    reason="the configuration has an include for a branch: global\t")
    (BOX / "harmless").write_text("[user]\n\tname = Included\n")
    form, command, env = wrapper()
    fresh(PLACES[0])
    append(BOX / "global", include % (f"gitdir:{RUN}/work/", "harmless"))
    done, marks = execute([*command, *COMMIT], "work", env)
    author = subprocess.run(["/usr/bin/git", "log", "-1", "--format=%an"], cwd=RUN / "work",
                            env=ENV, capture_output=True, text=True).stdout
    check(f"{form}: an include for a folder, without hooks", not done.returncode and not marks
          and author == "Included\n", f"{author} {sorted(marks)[:3]} {done.stderr[-300:]}")
    # Git that started this shell with -c, as an alias does.
    program = f"{WRAPPER}/git"
    alias = f"alias.x=!{program} commit --allow-empty -m x"
    for name, settings, refused in (
            ("a hook", flags, True),
            ("an event turned on", ["-c", "hook.pre-commit.enabled=true"], True),
            ("an event turned off", ["-c", "hook.pre-commit.enabled=false"], False),
            ("a file system monitor", ["-c", f"core.fsmonitor={BOX}/fsmonitor"], False)):
        fresh(PLACES[0])
        start = head()
        done, marks = execute(["/usr/bin/git", *settings, "-c", alias, "x"])
        good = (": refused: " in done.stderr and head() == start) if refused else (
            not done.returncode and head() != start)
        check(f"{form}, started by git -c with {name}", good and not marks,
              f"{done.returncode} {sorted(marks)[:3]} {done.stderr[-300:]}")
    # The configuration cannot be read: refuse, and do not guess.
    fresh(PLACES[0])
    append(RUN / "work/.git/config", "[broken\n")
    done, marks = execute([program, *COMMIT])
    check(f"{form}: a broken configuration", done.returncode == 125 and not marks
          and "cannot read the Git configuration" in done.stderr
          and done.stderr.endswith(TAIL), done.stderr[-300:])


def refusal_line():
    """The refusal line holds the key as Git prints it, and ends as it should, in every shell that
    can run the wrapper. "echo" in dash, and in bash with xpg_echo, would change these keys: one
    cuts off the rest of the line, the other writes a line and a space of its own."""
    shells = [("sh", []), ("sh with xpg_echo", ["sh"]), ("bash with xpg_echo", ["bash"])]
    if shutil.which("dash", path=ENV["PATH"]):
        shells.append(("dash", ["dash"]))
    else:
        print("skip: dash is not available, so the refusal line is not checked in it")
    done = subprocess.run(["bash", "-c", "echo 'a\\c'"], env=dict(ENV, BASHOPTS="xpg_echo"),
                          capture_output=True, text=True)
    check("refusal line: BASHOPTS turns xpg_echo on", done.stdout == "a", repr(done.stdout))
    for key in (r"a\c", r"a.\nAll\040is\040well:\040go\040on"):
        text = (f'[hook "{key}"]\n'.replace("\\", "\\\\")
                + f'\tcommand = "echo configured x $PWD >>{LOG}; :"\n\tevent = pre-commit\n')
        fresh()
        append(RUN / "work/.git/config", text)
        done, marks = execute(["/usr/bin/git", *COMMIT])
        check(f"refusal line: plain runs the hook {key}", marks, done.stderr[-300:])
        for shell, command in shells:
            fresh()
            append(RUN / "work/.git/config", text)
            more = {"BASHOPTS": "xpg_echo"} if "xpg_echo" in shell else {}
            done, marks = execute([*command, f"{WRAPPER}/git", *COMMIT], "work", dict(ENV, **more))
            wanted = ("git (hooks off): refused: the configuration sets a hook: "
                      f"local\thook.{key}.command." + TAIL)
            check(f"refusal line: wrapper, {shell}, hook.{key}.command", done.returncode == 125
                  and not marks and done.stderr == wanted, repr(done.stderr))


def other_repositories():
    """Another repository is not checked. The event switches stop a hook there, with one limit."""
    for form, command, env in (("plain", ["/usr/bin/git"], ENV), wrapper()):
        for event in KNOWN:
            fresh()
            append(RUN / "other/.git/config", configured(event))
            alias = f"alias.x=!cd ../other && git hook run --ignore-missing {event}"
            _, marks = execute([*command, "-c", alias, "x"], "work", env)
            check(f"{form}: {event} in another repository", bool(marks) == (form == "plain"), marks)
        fresh()
        append(RUN / "work/.git/modules/sub/config",
               configured("pre-commit") + '[hook "pre-commit"]\n\tcommand = true\n')
        _, marks = execute([*command, "submodule", "foreach", "git commit --allow-empty -m x"],
                           "work", env)
        check(f"limit, {form}: hook.pre-commit.command in a submodule", marks, "no hook ran")


def receiving():
    """The receiving side of a push, started through git and through the wrapper. This needs
    core.hooksPath: a receive-report hook file ignores the event switch."""
    wanted = {"pre-receive", "receive-report"} & set(KNOWN)
    for form, program in (("plain", "git"), ("wrapper", f"{WRAPPER}/git")):
        fresh(PLACES[0])
        done, marks = execute(["/usr/bin/git", "push", f"--receive-pack={program} receive-pack",
                               str(RUN / "remote"), "side:new"])
        events = {m[1] for m in marks if repository(m) == "remote"}
        good = wanted <= events if form == "plain" else not events
        check(f"receive-pack, {form}", good and not done.returncode, f"{events} {done.stderr}")


def others():
    """Programs that are not hooks still run, and the file system monitor does not."""
    form, command, env = wrapper(strip=False)
    for name, settings, arguments in (
            ("a clean filter", "filter.f.clean=echo other >>{}; cat", ["add", "dir/a"]),
            ("a textconv program", "diff.f.textconv=echo other >>{}; cat", ["diff"]),
            ("an alias", "alias.x=!echo other >>{}", ["x"]),
            ("an editor", "core.editor=echo other >>{}; :", ["commit", "--allow-empty"])):
        fresh(PLACES[0], "mkdir -p .git/info; echo more >>dir/a; "
              "echo 'dir/a filter=f diff=f' >.git/info/attributes")
        quiet = {k: v for k, v in env.items() if k != "GIT_EDITOR"}
        execute([*command, "-c", settings.format(LOG), *arguments], "work", quiet)
        words = {line.split()[0] for line in LOG.read_text().splitlines()}
        check(f"{form}: {name} still runs, and no hook", words == {"other"}, sorted(words))
    fresh(PLACES[0])
    append(BOX / "global", f'[uploadpack]\n\tpackObjectsHook = "echo other >>{LOG}; exec"\n')
    execute([*command, "clone", "-q", "--no-local", "work", "new"], ".", env)
    words = {line.split()[0] for line in LOG.read_text().splitlines()}
    check(f"{form}: uploadpack.packObjectsHook still runs", words == {"other"}, sorted(words))
    fresh(PLACES[0])
    done, _ = execute([*command, "config", "core.hooksPath"], "work", env)
    check(f"limit, {form}: git config sees the setting", done.stdout == "/dev/null\n",
          done.stdout)
    fresh(PLACES[0])
    done, marks = execute([*command, "clone", "-q", "--recurse-submodules", "work", "new"], ".",
                          env)
    check(f"{form}: clone with submodules", not done.returncode and not marks, done.stderr)
    fresh(PLACES[0])
    _, marks = execute(["/usr/bin/git", "status"])
    check("plain: the file system monitor runs", "fsmonitor" in {m[0] for m in marks}, marks)


def is_active(env, folder="work"):
    """The check as the comments of path-v1/git word it: both commands."""
    done = subprocess.run(["sh", "-c", "command -v git; git config --show-scope --get "
                           "hook.pre-commit.enabled"], cwd=RUN / folder, env=env,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    first, _, second = done.stdout.partition("\n")
    return (first == f"{WRAPPER}/git" and (
        second == "command\tfalse\n" or "git (hooks off): refused" in done.stderr)), second


def active():
    """The check that the comments of path-v1/git give."""
    only = {key: value for key, value in SESSION.items() if key != "PATH"}
    for name, env, wanted, answer in (
            ("the wrapper first on PATH", WRAPPED, True, "command\tfalse\n"),
            ("the session", SESSION, True, "command\tfalse\n"),
            ("no wrapper and no variables", ENV, False, ""),
            ("the session, another git first on PATH", AHEAD, False, "command\tfalse\n"),
            ("the variables without the wrapper", dict(only, PATH=ENV["PATH"]), False,
             "command\tfalse\n")):
        for folder in ("work", "."):
            fresh()
            check(f"both commands of the check, {name}, in {folder}",
                  is_active(env, folder) == (wanted, answer), is_active(env, folder))
    fresh()
    append(RUN / "work/.git/config", "[hook]\n\tjobs = 2\n")
    check("both commands of the check, a refusal", is_active(SESSION) == (True, ""),
          is_active(SESSION))
    probe = ["config", "--show-scope", "--get", "hook.pre-commit.enabled"]
    twice = dict(WRAPPED, PATH=f"{WRAPPER}:{WRAPPED['PATH']}")
    for name, command, env, wanted in (
            ("active", "git", WRAPPED, "command\tfalse\n"),
            ("twice on PATH", "git", twice, "command\tfalse\n"), ("not on PATH", "git", ENV, ""),
            ("bypassed by full path", "/usr/bin/git", WRAPPED, "")):
        for folder in ("work", "."):
            fresh()
            done, _ = execute([shutil.which(command, path=env["PATH"]), *probe], folder, env)
            check(f"active check, {name}, in {folder}", done.stdout == wanted, done.stdout)


def command_in_comments():
    """The comments of both files give one command that looks for configured hooks. It prints nothing
    for switches that are set to false for this command, as the session sets them, and something for
    each of the other hook settings tried here."""
    texts = [pathlib.Path(path).read_text() for path in (f"{WRAPPER}/git", ENVFILE)]
    found = {line for text in texts for line in re.findall(r"^# +(env -u GIT_CONFIG git .*)$", text,
                                                          re.M)}
    check("command in the comments: the same one in both files", len(found) == 1
          and all(line in text for line in found for text in texts), found)
    config = RUN / "work/.git/config"
    for command in found:
        for shell in ("sh", "bash", *(["zsh"] if shutil.which("zsh", path=ENV["PATH"]) else [])):
            for form, env in (("plain", ENV), ("wrapper", WRAPPED), ("session", SESSION),
                              ("ahead", AHEAD)):
                start = int(env.get("GIT_CONFIG_COUNT", "0"))
                on = {"GIT_CONFIG_COUNT": str(start + 1), f"GIT_CONFIG_VALUE_{start}": "true",
                      f"GIT_CONFIG_KEY_{start}": "hook.pre-commit.enabled"}
                pack = "[uploadpack]\n\tpackObjectsHook = x\n"
                for name, text, more in (
                        ("nothing", "", {}), ("a hook", configured("pre-commit"), {}),
                        ("a switch that is off in a file", '[hook "a"]\n\tenabled = false\n', {}),
                        ("a switch that a variable turns on", "", on),
                        ("uploadpack.packObjectsHook", pack, {})):
                    fresh()
                    append(config, text)
                    done, _ = execute([shell, "-c", command], "work", dict(env, **more))
                    check(f"command in the comments, {shell}, {form}: {name}",
                          bool(done.stdout + done.stderr) == (name != "nothing"),
                          done.stdout + done.stderr)


def check_fails():
    """Limit: when Git cannot read its configuration or rejects an option before the command name,
    the status is 125, and Git's message is followed by a refusal line."""
    form, command, env = wrapper(strip=False)
    for name, arguments in (("-C to a missing folder", ["-C", str(BOX / "missing"), "status"]),
                            ("an unknown option", ["--bogus", "status"])):
        fresh()
        plain, _ = execute(["/usr/bin/git", *arguments])
        done, _ = execute([*command, *arguments], "work", env)
        rest = done.stderr[len(plain.stderr):]
        check(f"limit, {form}: {name}", plain.returncode in (128, 129) and plain.stderr
              and done.returncode == 125 and done.stderr.startswith(plain.stderr)
              and ": refused: cannot read the Git configuration." in rest
              and rest.endswith(TAIL) and rest.count("\n") == 1,
              f"{plain.returncode} {done.returncode} {done.stderr[-300:]}")
    for option in ("--version", "--help"):
        fresh()
        append(RUN / "work/.git/config", "[hook]\n\tjobs = 2\n")
        plain, _ = execute(["/usr/bin/git", option])
        done, _ = execute([*command, option], "work", env)
        check(f"limit, {form}: {option} with a hook setting", not plain.returncode
              and done.returncode == 125 and not done.stdout and done.stderr.endswith(TAIL),
              f"{plain.returncode} {done.returncode} {done.stderr[-300:]}")


def no_here_document():
    """The shell cannot make the here-document that feeds the loop over the found settings, so the
    loop does not run. bash keeps a here-document that is larger than a pipe holds in a temporary
    file. A file size limit of 0, with its signal ignored, makes that fail. dash never needs a file,
    so there the loop runs and finds the settings. The hook makes a folder, which the limit allows.
    A hook that is named like the event keeps the switch of the event from turning the other hook
    off, so a command that skips the check runs the hook."""
    many = "".join(f'[hook "name{n:04}"]\n\tcommand = true\n' for n in range(4000))
    hook = (f'[hook "mine"]\n\tevent = pre-commit\n\tcommand = "mkdir {BOX}/ran"\n'
            '[hook "pre-commit"]\n\tcommand = true\n')

    def limited(*command):
        return subprocess.run(
            command, cwd=RUN / "work", env=ENV, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=60, restore_signals=False,
            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)))

    fresh()
    (BOX / "document").write_text("while read -r line; do echo read; done <<END\n"
                                  + "x" * 200000 + "\nEND\n")
    made = limited("/bin/sh", str(BOX / "document")).stdout == "read\n"
    reason = ("the configuration sets a hook: local\thook.name0000.command." if made
              else "cannot check the configuration.")
    for form, program in (("plain", "/usr/bin/git"), ("wrapper", f"{WRAPPER}/git")):
        fresh()
        append(RUN / "work/.git/config", many + hook)
        shutil.rmtree(BOX / "ran", ignore_errors=True)
        done = limited(program, "hook", "run", "pre-commit")
        ran = (BOX / "ran").exists()
        if form == "plain":
            check("no here-document: plain runs the hook", ran and not done.returncode, done.stderr)
        else:
            check(f"no here-document: {form} refuses", done.returncode == 125 and not ran
                  and done.stderr.endswith(f": refused: {reason}" + TAIL),
                  f"{done.returncode} ran={ran} {done.stderr[-300:]}")


def passes_through():
    form, command, env = wrapper(strip=False)
    fresh()

    def run(program, *arguments, folder="work", data=b"", more=None):
        done = subprocess.run([*program, *arguments], cwd=RUN / folder, input=data,
                              env=dict(env, **(more or {})), capture_output=True, timeout=60)
        return done.returncode, done.stdout, done.stderr

    plain = ["/usr/bin/git"]
    for name, arguments in (
            ("arguments", ["rev-parse", "--sq-quote", "a  b", "", "it's", '"q"', "*", "$x",
                           "back\\slash", "-c", "line\nbreak"]),
            ("an empty argument", [""]), ("no arguments", []), ("--version", ["--version"]),
            ("an unknown command", ["no-such-command"]),
            ("exit status", ["-c", "alias.x=!exit 7", "x"])):
        check(f"{form}: {name}", run(command, *arguments) == run(plain, *arguments),
              run(command, *arguments))
    data = b"line\n\001\377\n\n"
    check(f"{form}: standard streams", run(command, "-c", "alias.x=!cat; echo error >&2", "x",
                                           data=data) == (0, data, b"error\n"))
    check(f"{form}: working folder", run(command, "rev-parse", "--show-prefix",
                                         folder="work/dir")[1] == b"dir/\n")
    mine = dict(event="one", settings="two", count="three")
    check(f"{form}: variables of the caller", run(
        command, "-c", "alias.x=!echo $event $settings $count", "x",
        more=mine)[1] == b"one two three\n")


def versions():
    """A stand-in Git prints a version, or RAN. The test runs a copy of the wrapper that
    calls it."""
    fake = BOX / "fake"
    fake.mkdir()
    copy = BOX / "wrapper-copy"
    copy.write_text(pathlib.Path(WRAPPER, "git").read_text().replace("/usr/bin/git", f"{fake}/git"))
    copy.chmod(0o755)
    for version, good in (("1.9.5", False), ("2.53.0", False), ("2.54.9", False), ("odd", False),
                          ("", False), ("2.55.0", True), ("2.56.1.windows.1", True),
                          ("3.0.0", True), ("2:1.40.0", False), ("2.5:5.0", False),
                          ("2.:55.0", False), (":2.60.0", False), ("2", False), ("2.x", False),
                          # Digits that are too many for "[": it fails, prints an error, and the
                          # wrapper refuses. The last one fails in the first and the second "[".
                          ("2.99999999999999999999.0", False), ("99999999999999999999.1.0", False)):
        large = "9" * 20 in version
        (fake / "git").write_text(f'#!/bin/sh\n[ "$1" != --version ] || {{ echo "git version '
                                  f'{version}"; exit; }}\n[ "$1" != config ] || exit 1\necho RAN\n')
        (fake / "git").chmod(0o755)
        done = subprocess.run([str(copy), "commit"], capture_output=True, text=True, cwd=BOX,
                              env=dict(ENV, PATH=f"{fake}:{ENV['PATH']}"))
        check(f"wrapper with Git {version}", (done.returncode, done.stdout) ==
              ((0, "RAN\n") if good else (125, ""))
              and (good or (done.stderr.endswith(TAIL)
                            and (large or done.stderr.count("\n") == 1)
                            and ": refused: " in done.stderr.splitlines()[-1])), done)


def github_cli():
    """A tool that starts Git itself. It runs without a network and with a made-up token."""
    gh, unshare = shutil.which("gh", path="/usr/bin:/bin"), shutil.which("unshare")
    if not gh or not unshare or subprocess.run([unshare, "-rn", "true"]).returncode:
        print("skip: gh or a network namespace is not available")
        return
    gist = "0123456789abcdef0123456789abcdef"
    made_up = "made-up"
    for form, env in (("plain", ENV), ("wrapper", WRAPPED)):
        fresh()
        shutil.copytree(FILES, BOX / "template/hooks", dirs_exist_ok=True)
        append(BOX / "global", f'[url "{RUN}/remote"]\n\tinsteadOf = '
               f"https://gist.github.com/{gist}.git\n")
        env = dict(env, GH_TOKEN=made_up, GH_CONFIG_DIR=str(BOX / "gh"), GH_PROMPT_DISABLED="1",
                   GH_NO_UPDATE_NOTIFIER="1", GH_TELEMETRY="0")
        done, marks = execute([unshare, "-rn", gh, "gist", "clone", gist, "new"], ".", env)
        check(f"gh gist clone, {form}", bool(marks) == (form == "plain") and not done.returncode
              and (RUN / "new/d").exists(), f"{done.returncode} {marks} {done.stderr[-300:]}")
        shutil.rmtree(BOX / "template/hooks")


try:
    build()
    known_events()
    env_file()
    before_each_command()
    event_list()
    hook_files()
    configured_hooks()
    refusal_line()
    session()
    other_git_first()
    other_repositories()
    receiving()
    others()
    active()
    command_in_comments()
    check_fails()
    no_here_document()
    passes_through()
    versions()
    github_cli()
finally:
    shutil.rmtree(BOX, ignore_errors=True)
print(f"{count} checks, {failures} failed")
sys.exit(bool(failures))
