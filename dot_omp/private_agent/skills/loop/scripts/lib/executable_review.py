#!/usr/bin/env python3
"""Prepare a review for a fresh subagent, and record the report it writes."""

import argparse
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
from verify import fail, git, now, tree_state, write_record  # noqa: E402


def write_request(out, template, **fields):
    request = out / "request.md"
    prompt = (Path(__file__).resolve().parent / template).read_text()
    request.write_text(prompt.format(report=out / "report.json", **fields))
    print(request)


def cmd_request(args):
    root = git("rev-parse", "--show-toplevel").strip()
    head, changes = tree_state(root)
    if changes:
        fail("commit or remove every change first; the review covers only the committed change")
    out = Path(args.out)
    out.mkdir(parents=True)
    spec, diff = out / "spec.md", out / "change.diff"
    shutil.copyfile(args.spec, spec)
    git("diff", "--no-color", "--no-ext-diff", "-M", f"--output={diff}", args.base, head)
    write_request(out, "review-prompt.md", spec=spec, diff=diff, breaks=args.breaks, head=head, root=root)


def cmd_design_request(args):
    out = Path(args.out)
    out.mkdir(parents=True)
    spec = out / "spec.md"
    shutil.copyfile(args.spec, spec)
    spec.chmod(0o444)
    write_request(out, "design-review-prompt.md", spec=spec, root=git("rev-parse", "--show-toplevel").strip(),
                  head=git("rev-parse", "HEAD").strip())


def text(value):
    return isinstance(value, str) and bool(value.strip())


def problems(report, needs_proof):
    if not isinstance(report, dict) or not isinstance(report.get("findings"), list) or not text(report.get("summary")):
        return ["it needs inspected, summary, and findings"]
    found = []
    for number, item in enumerate(report["findings"], 1):
        if not isinstance(item, dict) or item.get("severity") not in ("blocker", "note") or \
                not all(text(item.get(key)) for key in ("title", "path", "scenario")):
            found.append(f"finding {number} needs a severity of blocker or note, a title, a path, and a scenario")
            continue
        proof = item.get("reproduction")
        if needs_proof and item["severity"] == "blocker" and not (
                isinstance(proof, dict) and text(proof.get("command")) and text(proof.get("output"))):
            found.append(f"blocker {number} needs a reproduction with its command and output, or it must be a note")
    return found


def record(args, kind, advice, **fields):
    source = Path(args.out) / "report.json"
    try:
        report = json.loads(source.read_text())
    except (OSError, ValueError):
        fail(f"the reviewer wrote no valid JSON report to {source}")
    invalid = problems(report, kind == "review")
    if invalid:
        fail(f"the review report is not valid: {'; '.join(invalid)}; ask the reviewer to correct it")
    if report.get("inspected") is not True:
        fail(f"the reviewer could not finish the review: {report['summary']}")
    for item in report["findings"]:
        print(f"{item['severity']}: {item['path']}:{item.get('line', '')} {item['title']}\n"
              f"    {item['scenario']}", file=sys.stderr)
    blockers = sum(item["severity"] == "blocker" for item in report["findings"])
    evidence = Path(args.out) / "review.json"
    write_record(evidence, {
        "kind": kind, "status": "fail" if blockers else "pass", **fields, "specHash": args.spec_hash,
        "at": now(), "reviewer": args.reviewer, "summary": report["summary"], "findings": report["findings"]})
    if blockers:
        fail(f"{blockers} blocker(s) remain; {advice}")
    print(evidence)


def cmd_record(args):
    record(args, "review", "fix them in a new commit", head=args.head, base=args.base, breaksSha=args.breaks_sha)


def cmd_design_record(args):
    record(args, "design-review", "fix all findings together in the spec")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, handler, flags in (
            ("request", cmd_request, ("--base", "--spec", "--breaks", "--out")),
            ("record", cmd_record, ("--head", "--base", "--spec-hash", "--breaks-sha", "--reviewer", "--out")),
            ("design-request", cmd_design_request, ("--spec", "--out")),
            ("design-record", cmd_design_record, ("--spec-hash", "--reviewer", "--out"))):
        command = commands.add_parser(name)
        for flag in flags:
            command.add_argument(flag, required=True)
        command.set_defaults(handler=handler)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
