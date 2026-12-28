#!/usr/bin/env python3
"""Render the evidence for one commit as a pull request comment.

The comment holds results and CI links. It holds no local paths.
"""

import argparse
import json
from pathlib import Path

MARKER = "<!-- loop-evidence -->"


def code(text):
    """Show untrusted text as inline code, so it cannot add markup or mentions."""
    return "`" + " ".join(str(text).replace("`", "'").replace("|", "/").split()) + "`"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--verify", "--breaks", "--review"):
        parser.add_argument(flag, required=True, type=Path)
    for flag in ("--ci", "--retries"):
        parser.add_argument(flag, required=True, type=json.loads)
    args = parser.parse_args()
    verify, breaks, review = (json.loads(path.read_text()) for path in (args.verify, args.breaks, args.review))

    lines = [MARKER, f"## Loop evidence for {code(verify['head'])}", "",
             "| Criterion | Checks | Deliberate breaks caught |", "| --- | --- | --- |"]
    for criterion in verify["criteria"]:
        checks = [f"{code(c['id'])} {'flaky, passed on rerun' if c['flaky'] else 'pass'}"
                  for c in verify["checks"] if criterion in c["covers"]]
        caught = [code(b["name"]) for b in breaks["breaks"] if b["covers"] == criterion]
        lines.append(f"| {code(criterion)} | {', '.join(checks)} | {', '.join(caught)} |")

    links = ", ".join(f"[{code(run['name'])}]({run['link']})" for run in args.ci) or "none (the project has no CI)"
    lines += ["", f"- CI runs: {links}", f"- Approved spec: {code(verify['specHash'])}",
              f"- Code review: {code(review['summary'])}"]
    for item in args.retries:
        lines.append(f"- More attempts allowed: {code(item['note'])}")
    if review["findings"]:
        lines += ["", "<details><summary>Review notes</summary>", ""]
        for item in review["findings"]:
            lines.append(f"- {code(item['path'])}: {code(item['title'])}")
        lines += ["", "</details>"]
    lines += ["", "The checks, breaks, and review ran on the author's machine."]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
