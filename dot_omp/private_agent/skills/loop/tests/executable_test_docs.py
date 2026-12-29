#!/usr/bin/env python3
"""Check that an agent can load every document, link, and command it is told to use."""

from pathlib import Path
import re

skill = Path(__file__).resolve().parents[1]
# context-mode replaces a tool result over 4,096 bytes, so a whole-file read must stay below that.
LIMIT = 3800
entry = skill/'SKILL.md'
references = sorted((skill/'references').glob('*.md'))
prompts = sorted((skill/'scripts/lib').glob('*.md'))
failures = []


def prose_lines(path):
    fenced = False
    for line in path.read_text().splitlines():
        if line.lstrip().startswith('```'):
            fenced = not fenced
        elif not fenced:
            yield line


def anchors(path):
    titles = [line.lstrip('#').strip() for line in prose_lines(path) if re.match(r'#{1,6} ', line)]
    return {re.sub(r'[^\w\- ]', '', title.lower()).replace(' ', '-') for title in titles}


for path in (entry, *references, *prompts):
    size = path.stat().st_size
    if size > LIMIT:
        failures.append(f'{path.name} has {size} bytes; the limit is {LIMIT}')

linked = set()
for path in (entry, *references):
    for target in re.findall(r'\]\(([^)\s]+)\)', '\n'.join(prose_lines(path))):
        if target.startswith('http'):
            continue
        name, _, anchor = target.partition('#')
        found = (path.parent/name).resolve() if name else path
        if not found.is_file():
            failures.append(f'{path.name} links to a missing file: {target}')
        elif anchor and anchor not in anchors(found):
            failures.append(f'{path.name} links to a missing section: {target}')
        elif path == entry:
            linked.add(found)
for path in references:
    if path not in linked:
        failures.append(f'SKILL.md does not link {path.name}')

script = (skill/'scripts/loop').read_text()
commands = set(re.findall(r'^    ([a-z][a-z-]*)\) +(?:cmd_|exec|state_file)', script, re.M))
documents = '\n'.join(path.read_text() for path in (entry, *references))
blocks = '\n'.join(re.findall(r'^```.*?^```', documents, re.M | re.S))
used = set(re.findall(r'`loop ([a-z][a-z-]*)', documents) + re.findall(r'^loop ([a-z][a-z-]*)', blocks, re.M))
failures += [f'a document names an unknown command: loop {name}' for name in sorted(used - commands)]
failures += [f'no document names the command: loop {name}' for name in sorted(commands - used)]

steps = set(re.findall(r'^\s+step ".*" (\S+\.md)$', (skill/'scripts/status.sh').read_text(), re.M))
assert commands and steps
failures += [f'loop where names a missing reference: {name}' for name in sorted(steps - {p.name for p in references})]

assert not failures, '\n' + '\n'.join(failures)
print(f'PASS {len(references)} references load whole, every link resolves, and every command is documented')
