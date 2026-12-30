#!/usr/bin/env python3
"""Run the approved checks, prove that they can fail, and guard the PR diff.

The loop script owns run identity and state. This helper executes the checks,
writes evidence files, and prints the evidence path on success.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import fnmatch
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib

HERE = Path(__file__).resolve().parent
CHECK_SECONDS = int(os.environ.get("LOOP_CHECK_SECONDS", 1800))
READY_SECONDS = int(os.environ.get("LOOP_READY_SECONDS", 120))
STANDARD_SUITES = ("unit", "contract", "integration", "concurrency", "resilience", "compatibility", "benchmark")

PROTECTED = (
    ".github/workflows/**", ".github/actions/**", ".github/CODEOWNERS", "CODEOWNERS",
    ".gitlab-ci.yml", ".circleci/**", ".buildkite/**", "Jenkinsfile", "azure-pipelines.yml",
    "codecov.yml", ".codecov.yml", ".coveragerc", "pytest.ini", "jest.config.*",
    "vitest.config.*", ".golangci.yml", ".golangci.yaml", "mise.toml", "mise.lock",
)
TEST_NAMES = ("*_test.go", "test_*.py", "*_test.py", "conftest.py", "*.test.*", "*.spec.*",
              "*Test.java", "*Tests.java", "*Test.kt", "*Tests.kt", "*Test.cs", "*Tests.cs", "*_spec.rb")
TEST_DIRS = {"test", "tests", "__tests__", "spec", "testdata"}
SKIP_MARKER = re.compile("|".join((
    r"\bt\.Skip(?:Now|f)?\(", r"@pytest\.mark\.(?:skip|skipif|xfail)\b", r"\bpytest\.(?:skip|xfail)\(",
    r"@unittest\.skip", r"\.skipTest\(", r"\b(?:it|test|describe|context)\.(?:skip|only|todo)\b",
    r"\bx(?:it|test|describe)\(", r"\bf(?:it|describe)\(", r"@(?:Disabled|Ignore)\b", r"#\[ignore\]",
    r"\[(?:Fact|Theory)\(.*\bSkip\s*=", r"\[Ignore\b", r"\bAssert\.Ignore\(",
)))
TEST_DEFINITION = re.compile(
    r"^\s*(?:func (?:Test|Benchmark|Fuzz)\w*\(|(?:async\s+)?def test_\w*|(?:it|test)\s*\(|"
    r"@(?:Parameterized)?Test\b|#\[test\]|\[(?:Fact|Theory|Test|TestCase|TestMethod)\b)")
SLEEP = re.compile(
    r"\btime\.[sS]leep\(|\bThread\.[sS]leep\(|\bTask\.Delay\(|\basyncio\.sleep\(|\bdelay\(\s*\d|"
    r"\bwaitForTimeout\(|\bcy\.wait\(\s*\d|\bsetTimeout\(\s*(?:resolve|done|r)\b")
FAKE_CLOCK = re.compile(r"\bsynctest\b|\brunTest\b|\buseFakeTimers\b|\bFakeTimeProvider\b|\bfreezegun\b|\btime_machine\b")


class AppError(Exception):
    """The app under test did not start cleanly."""


def fail(message):
    print(f"verify: {message}", file=sys.stderr)
    sys.exit(1)


def git(*args, cwd=None):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        fail(f"git {' '.join(args[:2])} failed: {result.stderr.strip()}")
    return result.stdout


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def matches(path, pattern):
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    return fnmatch.fnmatchcase(path, pattern)


def is_test(path):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(name, p) for p in TEST_NAMES) or bool(TEST_DIRS & set(path.split("/")[:-1]))


def read_mise(text, where):
    """Return the task names, and the folder of each suite. A task named test:<suite> is a suite."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        fail(f"{where} is not valid TOML: {error}")
    tasks = data.get("tasks", {})
    folders = data.get("_", {}).get("suites", {})
    if not isinstance(folders, dict) or not all(isinstance(f, str) and f.strip("/ ") for f in folders.values()):
        fail(f"{where}: [_.suites] must map a suite name to its folder")
    suites = {}
    for name, task in tasks.items():
        if name != "test" and not name.startswith("test:"):
            continue
        if isinstance(task, dict) and "sources" in task:
            fail(f"{where}: remove sources from the task {name}; mise skips it when the files are unchanged, "
                 "and a skipped test looks like a pass")
        if name != "test":
            suite = name.removeprefix("test:")
            suites[suite] = folders.get(suite, "" if suite == "unit" else f"test/{suite}")
    unknown = sorted(set(folders) - set(suites))
    if unknown:
        fail(f"{where}: [_.suites] names {unknown[0]}, but there is no task test:{unknown[0]}")
    return {"tasks": set(tasks), "suites": suites}


def join(module, path):
    return "/".join(part for part in (module, path.strip("/")) if part)


def mise_modules(rev="HEAD"):
    """Read the committed mise.toml of each module. The key "" is the repository root."""
    found = {}
    for path in git("ls-tree", "-r", "--full-tree", "--name-only", "-z", rev).split("\0"):
        folder, _, name = path.rpartition("/")
        if name == "mise.toml":
            found[folder] = read_mise(git("show", f"{rev}:{path}"), path)
    return found


def find_suite(name, found, planned=False):
    """Return the module and suite for a name such as resilience or billing/resilience.

    A planned change can name a standard suite that has no task yet.
    """
    module, _, suite = name.rpartition("/")
    if not module and found and "" not in found:
        if len(found) > 1:
            fail(f"suite {name}: name the module too, such as {sorted(found)[0]}/{suite}")
        module = next(iter(found))
    known = suite in found.get(module, {}).get("suites", {})
    if not known and not (planned and suite in STANDARD_SUITES and (not module or module in found)):
        fail(f"suite {name} has no task test:{suite} in {join(module, 'mise.toml')}; add and commit it"
             + (f", or use {', '.join(STANDARD_SUITES)}" if planned else ""))
    return module, suite


def in_suite(path, module, suite, found):
    """Tell whether a file belongs to the suite, and not to a suite or module inside its folder."""
    folder = join(module, found[module]["suites"][suite])
    inner = {join(m, path) for m, data in found.items() for path in ("", *data["suites"].values()) if data["suites"]}
    prefix = f"{folder}/" if folder else ""
    return path.startswith(prefix) and (folder != module or is_test(path)) and \
        not any(path.startswith(f"{other}/") for other in inner if other != folder and other.startswith(prefix) and other)


def tree_state(root):
    return (git("rev-parse", "HEAD", cwd=root).strip(),
            git("status", "--porcelain=v1", "-z", "--untracked-files=all", cwd=root))


def read_plan(spec):
    with open(spec) as stream:
        result = subprocess.run([sys.executable, str(HERE / "spec-structure.py"), "--checks"],
                                stdin=stream, capture_output=True, text=True)
    plan = json.loads(result.stdout)
    if result.returncode:
        fail("the approved spec has no valid verification plan: " +
             "; ".join(item["message"] for item in plan["findings"]))
    return plan


def run_command(command, cwd, log_path, timeout):
    """Run one command; return its exit code, or None when it timed out."""
    start = time.monotonic()
    with open(log_path, "wb") as log:
        process = subprocess.Popen(["bash", "-c", command], cwd=cwd, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            log.write(f"\n[loop] timed out after {timeout} seconds\n".encode())
            code = None
    return code, round((time.monotonic() - start) * 1000)


def signal_group(process, number):
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):
        pass  # The whole group has exited. macOS reports a group of zombies as EPERM.


@contextmanager
def running_app(tasks, cwd, logs):
    """Run the serve task, wait until serve:ready passes, and always clean up."""
    if "serve:ready" not in tasks:
        yield
        return
    def is_ready():
        return run_command("mise run serve:ready", cwd, logs / "ready.log", READY_SECONDS)[0] == 0
    # If the app is ready now, another instance would answer the checks.
    if is_ready():
        raise AppError("serve:ready passed before the app started; stop the instance that is already running")
    with open(logs / "serve.log", "wb") as log:
        app = subprocess.Popen(["mise", "run", "serve"], cwd=cwd, stdin=subprocess.DEVNULL,
                               stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        deadline = time.monotonic() + READY_SECONDS
        while not is_ready():
            # The serve task can start a background service and exit with 0.
            if app.poll() not in (None, 0):
                raise AppError(f"the serve task failed with exit code {app.returncode}")
            if time.monotonic() > deadline:
                raise AppError(f"the app was not ready after {READY_SECONDS} seconds")
            time.sleep(0.5)
        yield
    finally:
        signal_group(app, signal.SIGTERM)
        try:
            app.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        signal_group(app, signal.SIGKILL)
        app.wait()
        if "serve:clean" in tasks and run_command("mise run serve:clean", cwd, logs / "clean.log", READY_SECONDS)[0] != 0:
            print(f"verify: the serve:clean task failed; see {logs / 'clean.log'}", file=sys.stderr)


def write_record(path, record):
    path.write_text(json.dumps(record, indent=2) + "\n")


def run_check(check, root, logs):
    log = logs / f"{check['id']}.log"
    code, duration = run_command(check["command"], root, log, CHECK_SECONDS)
    flaky = False
    if code not in (0, None):
        # One rerun on the same commit separates a flaky check from a broken one.
        log.rename(logs / f"{check['id']}.first.log")
        code, duration = run_command(check["command"], root, log, CHECK_SECONDS)
        flaky = code == 0
    outcome = "FLAKY (passed on rerun)" if flaky else "pass" if code == 0 else \
        "TIMEOUT" if code is None else "FAIL"
    print(f"{check['id']} {outcome} in {duration} ms: {check['command']}", file=sys.stderr)
    return {**check, "exitCode": code, "timedOut": code is None, "flaky": flaky,
            "durationMs": duration, "log": str(log), "logHash": digest(log)}


def cmd_run(args):
    root = git("rev-parse", "--show-toplevel").strip()
    start = tree_state(root)
    if start[1]:
        fail("commit or remove every change first; verification needs a clean worktree")
    plan = read_plan(args.spec)
    found = mise_modules()
    if not found:
        fail("this repository has no mise.toml; add its tasks and commit it first")
    if not shutil.which("mise"):
        fail("install mise first; every check runs through it")
    # Each module starts its own app. A check without a suite belongs to the root.
    modules = {}
    for check in plan["checks"]:
        module = find_suite(check["suite"], found)[0] if check["suite"] else ""
        modules.setdefault(module, []).append({**check, "module": module})
    logs = Path(args.out) / "logs"
    logs.mkdir(parents=True)
    results = []
    app_error = None
    try:
        for module, checks in modules.items():
            module_logs = logs / module
            module_logs.mkdir(parents=True, exist_ok=True)
            with running_app(found.get(module, {}).get("tasks", ()), Path(root) / module, module_logs):
                results += [run_check(check, root, logs) for check in checks]
    except AppError as error:
        app_error = str(error)
    results.sort(key=lambda result: int(result["id"][1:]))
    changed = tree_state(root) != start
    failed = [r["id"] for r in results if r["exitCode"] != 0]
    record = {"kind": "verify", "status": "fail" if changed or failed or app_error else "pass",
              "head": start[0], "specHash": args.spec_hash, "at": now(), "criteria": plan["criteria"],
              "checks": results, "appError": app_error}
    evidence = Path(args.out) / "verify.json"
    write_record(evidence, record)
    if changed:
        fail("a check changed the worktree or HEAD; checks must not modify the code")
    if app_error:
        fail(f"app: {app_error}; logs are in {logs}")
    if failed:
        fail(f"checks failed: {', '.join(failed)}; logs are in {logs}")
    print(evidence)


def patch_paths(root, patch):
    result = subprocess.run(["git", "apply", "--numstat", "-z", str(patch)], cwd=root,
                            capture_output=True, text=True)
    if result.returncode:
        return None
    tokens = result.stdout.split("\0")
    paths = []
    index = 0
    while index < len(tokens):
        parts = tokens[index].split("\t", 2)
        index += 1
        if len(parts) < 3:
            continue
        if parts[2]:
            paths.append(parts[2])
        else:
            paths += tokens[index:index + 2]
            index += 2
    return paths


def load_breaks(args, root, plan, verify, out):
    checks = {check["id"]: check for check in verify["checks"]}
    folder = Path(args.breaks)
    definitions = sorted(folder.glob("*.json")) if folder.is_dir() else []
    if not definitions:
        fail(f"add one deliberate break for each criterion under {folder}")
    problems = []
    breaks = []
    for definition in definitions:
        name = definition.stem
        try:
            data = json.loads(definition.read_text())
        except ValueError:
            problems.append(f"{name}: the definition is not valid JSON")
            continue
        covers, failure = data.get("covers"), data.get("failure")
        check = checks.get(data.get("check"))
        if covers not in plan["criteria"]:
            problems.append(f"{name}: covers must name a criterion in the approved spec")
        if not check or covers not in check["covers"]:
            problems.append(f"{name}: check must name a verified Run check that covers {covers}")
        try:
            pattern = re.compile(failure) if isinstance(failure, str) and failure.strip() else None
        except re.error:
            pattern = None
        if not pattern:
            problems.append(f"{name}: failure must be a regular expression for the expected failure")
        source = folder / data["patch"] if isinstance(data.get("patch"), str) else None
        if not source or source.resolve().parent != folder.resolve() or not source.is_file():
            problems.append(f"{name}: patch must name a file in {folder}")
            continue
        # Check and apply the evidence copy, so the reviewed break is the one that ran.
        patch = out / f"{name}.patch"
        shutil.copyfile(source, patch)
        paths = patch_paths(root, patch)
        if not paths:
            problems.append(f"{name}: the patch must be a Git patch that applies to HEAD and changes a file")
        for path in paths or []:
            if is_test(path) or any(matches(path, p) for p in PROTECTED):
                problems.append(f"{name}: a break may change only implementation files, not {path}")
        if check and pattern:
            if digest(check["log"]) != check["logHash"]:
                problems.append(f"{name}: the verify log of {check['id']} changed; run loop verify again")
            elif pattern.search(Path(check["log"]).read_text(errors="replace")):
                problems.append(f"{name}: the failure pattern also matches the passing log of {check['id']}")
        breaks.append({"name": name, "covers": covers, "check": check, "pattern": pattern,
                       "patch": patch, "failure": failure})
    if problems:
        fail("; ".join(problems))
    missing = [c for c in plan["criteria"] if c not in {b["covers"] for b in breaks}]
    if missing:
        fail(f"add a deliberate break for {', '.join(missing)}")
    return breaks


def remove_tree(root, tree):
    # The second --force removes a worktree that git was still creating when the run died.
    subprocess.run(["git", "worktree", "remove", "--force", "--force", str(tree)], cwd=root, capture_output=True)
    shutil.rmtree(tree.parent, ignore_errors=True)
    subprocess.run(["git", "worktree", "prune"], cwd=root, capture_output=True)


def clear_leftovers(root):
    """Remove the temporary worktrees of killed runs. A live run holds the lock on its owner file."""
    for line in git("worktree", "list", "--porcelain", cwd=root).splitlines():
        tree = Path(line.removeprefix("worktree "))
        owner = tree.parent / "owner.lock"
        if not line.startswith("worktree ") or not tree.parent.name.startswith("loop-tree-") or not owner.is_file():
            continue
        with owner.open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            remove_tree(root, tree)
            print(f"verify: removed the leftover worktree {tree}", file=sys.stderr)


@contextmanager
def disposable_worktree(root, head):
    """Check out HEAD in a temporary worktree, and always remove it."""
    parent = Path(tempfile.mkdtemp(prefix="loop-tree-"))
    tree = parent / "tree"
    with (parent / "owner.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        trusted = os.environ.get("MISE_TRUSTED_CONFIG_PATHS")
        try:
            git("worktree", "add", "--detach", "--quiet", str(tree), head, cwd=root)
            # mise asks before it uses a config from a new folder. This is the code of the run itself.
            os.environ["MISE_TRUSTED_CONFIG_PATHS"] = ":".join(filter(None, (str(tree.resolve()), trusted)))
            yield tree
        finally:
            if trusted is None:
                os.environ.pop("MISE_TRUSTED_CONFIG_PATHS", None)
            else:
                os.environ["MISE_TRUSTED_CONFIG_PATHS"] = trusted
            remove_tree(root, tree)


def prove(root, head, item, out, found):
    """Apply one break in a disposable worktree and run its check there."""
    module = item["check"]["module"]
    tasks = found.get(module, {}).get("tasks", ())
    log = out / f"{item['name']}.log"
    patch = item["patch"]
    result = {"name": item["name"], "covers": item["covers"], "check": item["check"]["id"],
              "command": item["check"]["command"], "patch": str(patch),
              "patchHash": digest(patch), "failure": item["failure"], "log": str(log)}
    logs = out / f"{item['name']}.app"
    logs.mkdir()
    with disposable_worktree(root, head) as tree:
        if "setup" in tasks and \
                run_command("mise run setup", tree / module, out / f"{item['name']}.setup.log", CHECK_SECONDS)[0] != 0:
            return {**result, "outcome": "inconclusive", "reason": "the setup task failed"}
        applied = subprocess.run(["git", "apply", str(patch.resolve())], cwd=tree,
                                 capture_output=True, text=True)
        if applied.returncode:
            return {**result, "outcome": "inconclusive", "reason": "the patch did not apply"}
        try:
            with running_app(tasks, tree / module, logs):
                code, duration = run_command(item["check"]["command"], tree, log, CHECK_SECONDS)
        except AppError as error:
            return {**result, "outcome": "inconclusive", "reason": str(error)}
        result.update(exitCode=code, durationMs=duration, logHash=digest(log))
        if code is None:
            return {**result, "outcome": "inconclusive", "reason": "the check timed out"}
        if code == 0:
            return {**result, "outcome": "not-caught", "reason": "the check passed with the break applied"}
        if not item["pattern"].search(log.read_text(errors="replace")):
            return {**result, "outcome": "inconclusive",
                    "reason": "the check failed without the expected failure"}
        return {**result, "outcome": "proven"}


def cmd_prove_fail(args):
    root = git("rev-parse", "--show-toplevel").strip()
    start = tree_state(root)
    if start[1]:
        fail("commit or remove every change first; prove-fail needs a clean worktree")
    plan = read_plan(args.spec)
    verify = json.loads(Path(args.verify).read_text())
    if verify.get("status") != "pass" or verify.get("head") != start[0] or verify.get("specHash") != args.spec_hash:
        fail("run loop verify for this commit and the approved spec first")
    found = mise_modules()
    out = Path(args.out)
    out.mkdir(parents=True)
    breaks = load_breaks(args, root, plan, verify, out)
    clear_leftovers(root)
    results = []
    for item in breaks:
        result = prove(root, start[0], item, out, found)
        print(f"{result['name']} ({result['covers']}, {result['check']}): {result['outcome']}"
              f"{' - ' + result['reason'] if 'reason' in result else ''}", file=sys.stderr)
        results.append(result)
    changed = tree_state(root) != start
    weak = [r["name"] for r in results if r["outcome"] != "proven"]
    record = {"kind": "breaks", "status": "fail" if changed or weak else "pass", "head": start[0],
              "specHash": args.spec_hash, "verifySha": args.verify_sha, "at": now(),
              "criteria": plan["criteria"], "breaks": results}
    evidence = out / "breaks.json"
    write_record(evidence, record)
    if changed:
        fail("the implementation worktree changed during prove-fail; no evidence was recorded")
    if weak:
        fail(f"breaks not proven: {', '.join(weak)}; tighten the check or the break")
    print(evidence)


def name_status(base, head):
    tokens = git("diff", "--name-status", "-z", "-M", base, head).split("\0")
    changes = []
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        if status[0] in "RC":
            changes.append((status[0], tokens[index], tokens[index + 1]))
            index += 2
        else:
            changes.append((status[0], tokens[index], tokens[index]))
            index += 1
    return changes


def test_findings(base, head, changes):
    findings = []
    for status, old, new in changes:
        if is_test(old) and (status == "D" or (status == "R" and not is_test(new))):
            findings.append((old, "deletes a test file"))
            continue
        if not is_test(new) or status not in "AMR":
            continue
        lines = git("diff", "-U0", "--no-color", "--no-ext-diff", "-M", base, head, "--", *{old, new}).splitlines()
        added = [line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")]
        removed = [line[1:] for line in lines if line.startswith("-") and not line.startswith("---")]
        if any(SKIP_MARKER.search(line) for line in added):
            findings.append((new, "adds a skip or focus marker"))
        if any(SLEEP.search(line) for line in added) and not FAKE_CLOCK.search(git("show", f"{head}:{new}")):
            findings.append((new, "adds a real sleep"))
        lost = sum(bool(TEST_DEFINITION.search(line)) for line in removed) - \
            sum(bool(TEST_DEFINITION.search(line)) for line in added)
        if lost > 0:
            findings.append((new, f"removes {lost} test definition(s)"))
    return findings


def undeclared_test_changes(plan, base, head, changes):
    """Report test changes that weaken the tests and that the plan does not list."""
    declared = set(plan["testChanges"])
    undeclared = []
    for path, reason in test_findings(base, head, changes):
        if path in declared:
            print(f"verify: declared test change: {path} {reason}", file=sys.stderr)
        else:
            undeclared.append(f"{path} {reason}")
    if undeclared:
        print("verify: undeclared test change: " + "; ".join(undeclared) +
              "; list each path under Test changes in the approved plan", file=sys.stderr)
    return bool(undeclared)


def cmd_guard(args):
    changes = name_status(args.base, args.head)
    infrastructure = sorted({path for _, old, new in changes for path in {old, new}
                             if any(matches(path, p) for p in PROTECTED)})
    undeclared = undeclared_test_changes(read_plan(args.spec), args.base, args.head, changes)
    if infrastructure:
        print("verify: needs human: verification infrastructure changed: " + ", ".join(infrastructure) +
              "; a human must review and merge this PR", file=sys.stderr)
    sys.exit(1 if infrastructure or undeclared else 0)


def cmd_suites(args):
    found = mise_modules()
    for check in read_plan(args.spec)["checks"]:
        if check["suite"]:
            find_suite(check["suite"], found, planned=True)


def cmd_tests(args):
    """Check that each test in the plan is in its suite, and that no test was weakened."""
    plan = read_plan(args.spec)
    found = mise_modules(args.head)
    missing = []
    for name, suite_name in dict.fromkeys((t, c["suite"]) for c in plan["checks"] for t in c["tests"]):
        module, suite = find_suite(suite_name, found)
        result = subprocess.run(["git", "grep", "-l", "-z", "-w", "-F", "--full-name", "-e", name, args.head, "--", ":/"],
                                capture_output=True, text=True)
        if result.returncode > 1:
            fail(f"git grep failed: {result.stderr.strip()}")
        paths = [path.partition(":")[2] for path in result.stdout.split("\0") if path]
        if not any(in_suite(path, module, suite, found) for path in paths):
            missing.append(f"{name} is not in the {suite_name} suite")
    if missing:
        print("verify: missing test: " + "; ".join(missing), file=sys.stderr)
    undeclared = undeclared_test_changes(plan, args.base, args.head, name_status(args.base, args.head))
    sys.exit(1 if missing or undeclared else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--spec", required=True)
    run.add_argument("--spec-hash", required=True)
    run.add_argument("--out", required=True)
    run.set_defaults(handler=cmd_run)
    prove_fail = commands.add_parser("prove-fail")
    for flag in ("--spec", "--spec-hash", "--verify", "--verify-sha", "--breaks", "--out"):
        prove_fail.add_argument(flag, required=True)
    prove_fail.set_defaults(handler=cmd_prove_fail)
    suites = commands.add_parser("suites")
    suites.add_argument("--spec", required=True)
    suites.set_defaults(handler=cmd_suites)
    for name, handler in (("tests", cmd_tests), ("guard", cmd_guard)):
        command = commands.add_parser(name)
        for flag in ("--base", "--head", "--spec"):
            command.add_argument(flag, required=True)
        command.set_defaults(handler=handler)
    args = parser.parse_args()
    # mise prints each command first. A test name in it would then show up in a passing log.
    os.environ["MISE_QUIET"] = "1"
    args.handler(args)


if __name__ == "__main__":
    main()
