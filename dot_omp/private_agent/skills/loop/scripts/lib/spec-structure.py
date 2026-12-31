#!/usr/bin/env python3
"""Check the Markdown structure used by the loop's draft and issue body."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys


@dataclass
class Token:
    title: str = ""
    level: int = 0
    text: str = ""
    language: str = ""
    closed: bool = False

    @property
    def is_code(self):
        return bool(self.language or self.closed)


def markdown(lines, *, ignore_comments=False):
    fence = None
    block = None
    in_comment = False
    for line in lines:
        opening_fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if ignore_comments and not fence and (in_comment or not opening_fence):
            visible = []
            pos = 0
            while pos < len(line):
                if in_comment:
                    end = line.find("-->", pos)
                    if end < 0:
                        break
                    pos = end + 3
                    in_comment = False
                elif line[pos] == "\\" and pos + 1 < len(line):
                    visible.append(line[pos:pos + 2])
                    pos += 2
                elif line[pos] == "`":
                    marker = re.match(r"`+", line[pos:]).group()
                    end = re.search(
                        r"(?<!`)" + re.escape(marker) + r"(?!`)",
                        line[pos + len(marker):],
                    )
                    length = len(marker) + (end.end() if end else 0)
                    visible.append(line[pos:pos + length])
                    pos += length
                elif line.startswith("<!--", pos):
                    in_comment = True
                    pos += 4
                else:
                    visible.append(line[pos])
                    pos += 1
            line = "".join(visible)
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                block.closed = True
                yield block
                fence = block = None
            else:
                block.text += line + "\n"
        elif marker:
            fence = marker[1]
            block = Token(language=marker[2].strip() or "text")
        else:
            heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$", line)
            if heading:
                yield Token(title=heading[2].rstrip("#").strip(), level=len(heading[1]))
            else:
                yield Token(text=line)
    if block:
        yield block


def sections(tokens, level):
    result = {}
    for index, token in enumerate(tokens):
        if token.level != level:
            continue
        end = next((i for i in range(index + 1, len(tokens))
                    if tokens[i].level and tokens[i].level <= level), len(tokens))
        result.setdefault(token.title, []).append(tokens[index + 1:end])
    return result


def steps(tokens):
    current = []
    indent = 0
    for token in tokens:
        if token.is_code:
            continue
        if token.level or re.match(r"^\s*- \[[ xX]\](?:\s|$)", token.text):
            if current:
                yield current
            current = []
            if not token.level:
                current.append(token.text)
                indent = len(token.text) - len(token.text.lstrip())
        elif current and len(token.text) - len(token.text.lstrip()) > indent:
            current.append(token.text)
    if current:
        yield current


def prose(tokens):
    return "\n".join(t.text for t in tokens if not t.is_code and not t.level).strip()


def has_example(tokens, title=""):
    text = title + "\n" + prose(tokens)
    return bool(re.search(r"\bexamples?\b|\be\.g\.(?=[,\s]|$)", text, re.IGNORECASE)) or any(
        token.is_code and token.closed and token.text.strip() for token in tokens
    )


def sequence_diagram(token):
    if not token.closed or token.language != "mermaid":
        return False
    lines = [line.strip() for line in token.text.splitlines()
             if line.strip() and not line.lstrip().startswith("%%")]
    return (len(lines) > 1 and lines[0] == "sequenceDiagram" and
            any(re.search(r"\S\s*-+[<>x)]+\s*[^:]+:\s*\S", line) for line in lines[1:]))


findings = []


def error(check, message):
    findings.append({"severity": "error", "check": check, "message": message})


def required(groups, names, check):
    result = {}
    for name in names:
        matches = groups.get(name, [])
        if len(matches) != 1:
            error(check, f"expected one {name} heading in its section")
        result[name] = matches[0] if matches else []
    return result


CHECKBOX = r"^\s*- \[[ xX]\]\s*"
CRITERION_ID = re.compile(r"^(BC-[1-9][0-9]*):\s+")
MISE_TASK = re.compile(r"^(?:[A-Za-z_]\w*=\S*\s+)*mise\s+(?:-C\s+\S+\s+)?run\s+\S")


def item_details(lines):
    indent = len(lines[0]) - len(lines[0].lstrip())
    return [line.lstrip() for line in lines[1:] if len(line) - len(line.lstrip()) > indent]


def scenario_error(item, lines):
    scenario = CRITERION_ID.sub("", re.sub(CHECKBOX, "", " ".join(lines)), count=1)
    scenario = re.sub(r"\*\*(given|when|then)\*\*", r"\1", scenario, flags=re.I)
    if not re.match(r"^given\s+\S.*?\s+when\s+\S.*?\s+then\s+\S", scenario, re.I):
        error("behaviours", f"criterion {item} needs Given, When, and Then")


def verification_plan(criteria_tokens, plan_tokens, scenarios=False):
    """Read criterion IDs and the executable checks that the plan declares."""
    ids = []
    for item, lines in enumerate(steps(criteria_tokens), 1):
        if scenarios:
            scenario_error(item, lines)
        match = CRITERION_ID.match(re.sub(CHECKBOX, "", lines[0]))
        if not match:
            error("criteria-ids", f"criterion {item} needs an ID such as BC-{item}: at its start")
        elif match[1] in ids:
            error("criteria-ids", f"{match[1]} is used more than once")
        else:
            ids.append(match[1])
    checks = []
    covered = set()
    test_changes = set()
    docs = set()
    docs_declared = False
    for lines in steps(plan_tokens):
        title = re.sub(CHECKBOX, "", lines[0]).strip()
        runs = []
        covers = []
        suite = ""
        tests = []
        tests_declared = False
        for line in item_details(lines):
            if line.startswith("- **Run**"):
                run = re.match(r"- \*\*Run\*\*\s+(`+)\s*(\S.*?)\s*\1\s*$", line)
                if run:
                    runs.append(run[2])
                    if not MISE_TASK.match(run[2]):
                        error("plan-checks", f"{title}: run a mise task, such as mise run test:unit, not {run[2]}")
                else:
                    error("plan-checks", f"{title}: put each Run command in backticks on one line")
            elif line.startswith("- **Covers**"):
                found = re.findall(r"BC-[1-9][0-9]*", line)
                if not found:
                    error("plan-checks", f"{title}: Covers needs criterion IDs")
                for criterion in found:
                    if criterion not in ids:
                        error("plan-checks", f"{title}: Covers names unknown criterion {criterion}")
                covers += found
            elif line.startswith("- **Suite**"):
                name = re.match(r"- \*\*Suite\*\*\s+(`?)([\w.-]+(?:/[\w.-]+)*)\1\s*$", line)
                if not name or suite:
                    error("plan-checks", f"{title}: name one Suite, such as integration")
                else:
                    suite = name[2]
            elif line.startswith("- **Test**"):
                rest = line[len("- **Test**"):]
                names = [span[2].strip(" `") for span in re.finditer(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", rest)]
                if not names and not re.match(r"[ \t]+None\b[ \t.,:;-]*\w", rest):
                    error("plan-checks", f"{title}: Test needs test names in backticks, or None and the reason")
                tests += names
                tests_declared = True
            elif line.startswith("- **Test changes**"):
                rest = line[len("- **Test changes**"):]
                paths = re.findall(r"`([^`]+)`", rest)
                if not paths or not re.sub(r"`[^`]*`", "", rest).strip(" ,;:-\u2014"):
                    error("plan-checks", f"{title}: Test changes needs paths in backticks and a reason")
                test_changes.update(paths)
            elif line.startswith("- **Docs**"):
                rest = line[len("- **Docs**"):]
                paths = re.findall(r"`([^`]+)`", rest)
                if not paths and not re.match(r"[ \t]+None\b[ \t.,:;-]*\w", rest):
                    error("plan-checks", f"{title}: Docs needs paths in backticks, or None and the reason")
                docs.update(paths)
                docs_declared = True
        if covers and not runs:
            error("plan-checks", f"{title}: Covers needs a Run command")
        if covers and not suite:
            error("plan-checks", f"{title}: Covers needs a Suite, such as integration")
        if covers and not tests_declared:
            error("plan-checks", f"{title}: Covers needs a Test, or None and the reason")
        if tests and not suite:
            error("plan-checks", f"{title}: Test needs a Suite")
        for command in runs:
            checks.append({"id": f"C{len(checks) + 1}", "item": title, "command": command,
                           "covers": list(dict.fromkeys(covers)), "suite": suite, "tests": tests})
            covered.update(covers)
    for criterion in ids:
        if criterion not in covered:
            error("plan-checks", f"{criterion} has no Run command that covers it")
    return {"criteria": ids, "checks": checks, "testChanges": sorted(test_changes),
            "docs": sorted(docs), "docsDeclared": docs_declared}


def check_decisions(tokens):
    """Check each recorded decision. Return those that the agent made alone."""
    entries = [(title, block) for title, blocks in sections(tokens, 4).items() for block in blocks]
    assumptions = [block for title, block in entries if title == "Assumptions"]
    entries = [(title, block) for title, block in entries if title != "Assumptions"]
    if not entries and not re.match(r"No decisions\.[ \t]+\S", prose(tokens)):
        error("decisions", "record each decision, or write No decisions. and the reason")
    ids = set()
    needed = []
    by_agent = []
    for title, block in entries:
        match = re.match(r"(D-[1-9][0-9]*): \S", title)
        if not match:
            error("decisions", f"{title} needs an ID and a title, such as D-1: Where to retry")
        elif match[1] in ids:
            error("decisions", f"{match[1]} is used more than once")
        else:
            ids.add(match[1])
        notes = prose(block)
        for label in ("Choice", "Why", "Rejected"):
            if not re.search(r"^- \*\*" + label + r"\*\*[ \t]+\S", notes, re.M):
                error("decisions", f"{title} needs a {label} entry")
        for line in re.findall(r"^- \*\*Depends on\*\*(.*)$", notes, re.M):
            needed += [(title, item) for item in re.findall(r"D-[1-9][0-9]*", line)]
        decided = re.search(r"^- \*\*Decided by\*\*[ \t]+(User|Agent)\.?[ \t]*$", notes, re.M)
        if not decided:
            error("decisions", f"{title} needs Decided by User or Agent")
        elif decided[1] == "Agent":
            by_agent.append(title)
    for title, item in needed:
        if item not in ids:
            error("decisions", f"{title} depends on the unknown decision {item}")
    for block in assumptions:
        # An item can continue on indented lines.
        for item in re.split(r"^- ", prose(block), flags=re.M)[1:]:
            if not re.search(r"\*\*If wrong\*\*\s+\S", item):
                error("decisions", f"an assumption needs its effect under If wrong: {item.splitlines()[0]}")
    return by_agent


def check_contracts(tokens, kind):
    entries = sections(tokens, 4)
    data_models = kind == "data-models"
    if entries:
        for title, entries_with_title in entries.items():
            if len(entries_with_title) != 1:
                error(kind, f"duplicate contract heading: {title}")
            block = entries_with_title[0]
            roles = set()
            pending = ""
            for token in block:
                if token.is_code:
                    if token.closed and token.text.strip() and pending:
                        roles.add(pending)
                    pending = ""
                elif token.text.strip():
                    label = re.fullmatch(r"\*\*(Before|After)\*\*", token.text.strip())
                    pending = label[1] if label else ""
            expected = {"After"} if title.startswith("New ") else (
                {"Before"} if title.startswith("Removed ") else {"Before", "After"})
            if not expected.issubset(roles):
                error(kind, f"{title} needs the relevant Before and After code blocks")
            notes = prose(block)
            if data_models:
                if not re.match(r"^(New|Modified|Removed) ", title):
                    error(kind, f"{title} needs a New, Modified, or Removed heading")
                if not re.search(r"^- \*\*Compatibility\*\*\s+\S", notes, re.M):
                    error(kind, f"{title} needs a Compatibility note")
            else:
                if not re.search(r"^- \*\*Breaking\*\*\s+(yes|no)\b", notes, re.M | re.I):
                    error(kind, f"{title} needs a Breaking note")
                if not re.search(r"^- \*\*Consumers\*\*\s+[0-9]+(?:[ .,(]|$)", notes, re.M):
                    error(kind, f"{title} needs a numeric Consumers count")
        return
    text = prose(tokens)
    if re.fullmatch(r"No changes\.?", text, re.I):
        return
    # Existing issue bodies may use the older contract tables.
    rows = [[column.strip() for column in line[1:-1].split("|")]
            for line in text.splitlines() if line.startswith("|") and line.endswith("|")]
    header = "Entity" if data_models else "Interface"
    rows = [row for row in rows if row[0] != header and not re.fullmatch(r":?-+:?", row[0])]
    if not rows:
        error(kind, "describe the changed contracts or write No changes.")
        return
    for row in rows:
        if data_models and (len(row) < 4 or row[1].lower() not in {"new", "modified", "removed"} or not row[3]):
            error(kind, f"{row[0]} needs a change type and a compatibility note")
        elif not data_models and (len(row) < 5 or not re.match(r"[0-9]+(?:[ .,(]|$)|none(?: yet)?$", row[4], re.I)):
            error(kind, f"{row[0]} needs a numeric consumer count")


def split_parts(text):
    """Split at the Technical spec heading: the issue body, then the plan comment."""
    fence, lines = None, text.splitlines()
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        elif re.match(r"^ {0,3}##[ \t]+Technical spec[ \t#]*$", line):
            return "\n".join(lines[:index]).strip("\n"), "\n".join(lines[index:]).strip("\n")
    return "\n".join(lines).strip("\n"), ""


if "--split" in sys.argv[1:]:
    target = Path(sys.argv[sys.argv.index("--split") + 1])
    product_part, plan_part = split_parts(sys.stdin.read())
    (target / "product.md").write_text(product_part + "\n")
    (target / "plan.md").write_text(f"<!-- loop-plan -->\n{plan_part}\n" if plan_part else "")
    sys.exit()
if "--diagrams" in sys.argv[1:]:
    section, diagrams = "", []
    for token in markdown(sys.stdin.read().splitlines(), ignore_comments=True):
        if token.level:
            section = token.title
        elif token.language.split()[:1] == ["mermaid"]:
            diagrams.append({"section": section, "text": token.text})
    print(json.dumps(diagrams))
    sys.exit()
strict = "--require-plan-evidence" in sys.argv[1:]
scope_only = "--review-scope-only" in sys.argv[1:]
product_only = "--product-only" in sys.argv[1:]
checks_only = "--checks" in sys.argv[1:]
source = sys.stdin.read().splitlines()
body = list(markdown(source, ignore_comments=scope_only or product_only or checks_only))
if checks_only:
    groups = sections(body, 2)
    names = ("Behaviour criteria", "Plan")
    if all(len(groups.get(name, [])) == 1 for name in names):
        plan = verification_plan(groups["Behaviour criteria"][0], groups["Plan"][0], scenarios=True)
        if not plan["criteria"]:
            error("behaviours", "add at least one behaviour criterion")
    else:
        error("sections", "expected one Behaviour criteria heading and one Plan heading")
        plan = {"criteria": [], "checks": [], "testChanges": []}
    print(json.dumps({"findings": findings, **plan}))
    sys.exit(1 if findings else 0)
if scope_only or product_only:
    groups = sections(body, 2)
    names = ("Product spec", "Behaviour criteria", *(() if product_only else ("Technical spec",)))
    valid = all(len(groups.get(name, [])) == 1 and prose(groups[name][0]) for name in names)
    sys.exit(0 if valid else 1)
if any(t.is_code and not t.closed for t in body):
    error("sections", "close all fenced code blocks")
top = required(sections(body, 2), ("Product spec", "Behaviour criteria", "Technical spec", "Plan"), "sections")
product = top["Product spec"]
if not prose(product):
    error("product", "Product spec is empty")
if strict:
    for name, content in required(sections(product, 3), ("Functional requirements", "Non-functional requirements"), "product").items():
        if not prose(content):
            error("product", f"{name} is empty")

technical_names = ("Architecture decision", "Data models", "Interfaces", "Folder structure", "Workflows")
technical = required(sections(top["Technical spec"], 3), technical_names, "spec-sections")
agent_decisions = []
if strict:
    agent_decisions = check_decisions(
        required(sections(top["Technical spec"], 3), ("Decisions",), "decisions")["Decisions"])
architecture = prose(technical["Architecture decision"])
if not architecture:
    error("architecture", "Architecture decision is empty")
elif strict:
    fields = ("Seam added", "Composes by", "Call sites touched", "Invariant and owner",
              "Input validation", "Rejected", "Fits because", "Costs")
    missing = [name for name in fields
               if not re.search(r"^\|\s*" + name + r"\s*\|\s*[^|\s]", architecture, re.MULTILINE)]
    walkthrough = sections(technical["Architecture decision"], 4)
    if missing and walkthrough:
        for title, blocks in walkthrough.items():
            for block in blocks:
                if not prose(block):
                    error("architecture", f"{title} needs an explanation")
                if not has_example(block, title):
                    error("architecture", f"{title} needs an example")
    elif missing and len(missing) < len(fields):
        for name in missing:
            error("architecture", f"Architecture decision needs a {name} entry")
    elif missing and not has_example(technical["Architecture decision"]):
        error("architecture", "Architecture decision needs an example")
check_contracts(technical["Data models"], "data-models")
check_contracts(technical["Interfaces"], "interfaces")
if not any(t.is_code and t.closed and re.search(r"\b(NEW|MOD|DEL)\b", t.text)
           for t in technical["Folder structure"]) and not re.search(r"\b(NEW|MOD|DEL)\b", prose(technical["Folder structure"])):
    error("folders", "show the changed paths with NEW, MOD, or DEL")
if not any(sequence_diagram(t) for t in technical["Workflows"]):
    error("workflows", "add a closed Mermaid sequenceDiagram with an interaction under Workflows")

criteria = list(steps(top["Behaviour criteria"]))
if not criteria:
    error("behaviours", "add at least one behaviour criterion")
for item, lines in enumerate(criteria, 1):
    scenario_error(item, lines)

plan_titles = []
for lines in steps(top["Plan"]):
    title = re.sub(r"^\s*- \[[ xX]\]\s*", "", lines[0]).strip()
    if not title:
        error("plan", "each plan item needs a title")
    plan_titles.append(title)
    if strict:
        indent = len(lines[0]) - len(lines[0].lstrip())
        details = [line.lstrip() for line in lines[1:] if len(line) - len(line.lstrip()) > indent]
        for label in ("Verify", "Expected"):
            if not any(re.match(r"- \*\*" + label + r"\*\*\s+\S", line) for line in details):
                error("plan-evidence", f"{title} needs a {label} entry")
if not plan_titles:
    error("plan", "add at least one plan item")
if strict:
    # Read the checks as loop approve and loop verify do: commented-out lines do not count.
    visible = sections(list(markdown(source, ignore_comments=True)), 2)
    if all(len(visible.get(name, [])) == 1 for name in ("Behaviour criteria", "Plan")):
        if not verification_plan(visible["Behaviour criteria"][0], visible["Plan"][0])["docsDeclared"]:
            error("plan-docs", "the plan needs a Docs entry with the live docs to update, or None and the reason")
print(json.dumps({"findings": findings, "planTitles": plan_titles, "agentDecisions": agent_decisions}))
