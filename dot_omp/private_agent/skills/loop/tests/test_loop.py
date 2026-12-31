#!/usr/bin/env python3
"""Run the loop against disposable Git repositories and provider stubs."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

entry = Path(__file__).resolve().parents[1] / "scripts" / "loop"


def check_grill_me_routing():
    product_guide = (entry.parents[1] / "references" / "product-spec.md").read_text()
    assert "read and follow the installed `grill-me` skill" in product_guide
    assert "`grilling`" not in product_guide
    assert "ask the user before proceeding without it" in product_guide
    print('PASS product brainstorming uses the installed grill-me skill')


MOCK = r'''
import json, os, sys
from pathlib import Path
from urllib.parse import urlsplit

args = sys.argv[1:]
mode = os.environ.get('LOOP_TEST_MODE', '')
store = Path(os.environ['LOOP_TEST_DB'])
db = json.loads(store.read_text())
def save():
    temporary = store.with_suffix('.tmp')
    temporary.write_text(json.dumps(db))
    temporary.replace(store)
def event(label):
    db['events'].append(label)
    save()
def value(flag):
    return args[args.index(flag)+1]
def gh_result(value):
    print(json.dumps(value))
def issue_url(number):
    return f'https://github.com/org/test/issues/{number}'

if Path(sys.argv[0]).name == 'jira-mcp-mock.py':
    action = args.pop(0)
    if action == 'discover-site':
        print('trusted.example.invalid')
        sys.exit(0)
    if action == 'verify-site':
        if args != ['trusted.example.invalid']:
            print('site is not available through MCP', file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    if action != 'request':
        raise RuntimeError(args)
    site, method, path = args[:3]
    args = args[3:]
    if site != 'trusted.example.invalid':
        print('site is not available through MCP', file=sys.stderr)
        sys.exit(1)
    uri = urlsplit(path).path
    result = {}
    if uri == '/myself':
        result = {'displayName':'Fixture'}
    elif uri.startswith('/project/'):
        result = {'name':'Fixture Project'}
    elif uri == '/search/jql':
        terms = [args[i+1] for i,arg in enumerate(args) if arg == '--data-urlencode']
        expected = next(term.split('gh-issue-')[1] for term in terms if term.startswith('jql='))
        result = {'issues': [row for row in db['jira'].values() if f'gh-issue-{expected}' in row['fields'].get('labels',[])]}
    elif uri == '/issue' and method == 'POST':
        fields = json.loads(value('-d'))['fields']
        key = f'ENG-{50+len(db["jira"])}'
        fields['status'] = {'name':'Open','statusCategory':{'key':'new'}}
        db['jira'][key] = {'key':key,'fields':fields}
        event('jira-create')
        if mode == 'lose-jira':
            sys.exit(1)
        result = {'key':key}
    elif uri.endswith('/remotelink'):
        key = uri.split('/')[2]
        if method == 'GET':
            result = [db['links'][key]] if key in db['links'] else []
        else:
            if mode == 'lose-link-invisible':
                event('jira-link-attempt')
                sys.exit(1)
            db['links'][key] = {'id':'1', **json.loads(value('-d'))}
            event('jira-link')
            if mode == 'lose-link':
                sys.exit(1)
            result = {'id':'1'}
    elif uri.endswith('/transitions'):
        key = uri.split('/')[2]
        if method == 'GET':
            result = {'transitions':[{'id':'1','to':{'name':'In Progress'}},{'id':'2','to':{'name':'Done'}}]}
        else:
            target = {'1':'In Progress','2':'Done'}[json.loads(value('-d'))['transition']['id']]
            db['jira'][key]['fields']['status'] = {'name':target}
            event('jira-status:'+target)
    elif uri.startswith('/issue/') and method == 'PUT':
        key = uri.split('/')[2]
        db['jira'][key]['fields'].update(json.loads(value('-d'))['fields'])
        event('jira-edit')
        result = {'key':key}
    elif uri.startswith('/issue/'):
        key = uri.split('/')[2]
        result = db['jira'].get(key)
        if result is None:
            sys.exit(1)
    else:
        raise RuntimeError(args)
    print(json.dumps(result))
    sys.exit(0)

a = args[:2]
if a == ['issue','create']:
    if mode == 'reject-before-create':
        sys.exit(1)
    number = str(db['next'])
    db['next'] += 1
    contents = Path(value('--body-file')).read_text()
    db['github'][number] = {'number':int(number),'node_id':number,'title':value('--title'),
                           'body':contents,'state':'open','labels':['loop']}
    event('github-create')
    if mode == 'lose-github':
        sys.exit(1)
    print(issue_url(number))
elif a == ['issue','edit']:
    issue = db['github'][args[2]]
    if '--add-label' in args:
        issue['labels'].append(value('--add-label'))
    elif '--remove-label' in args:
        issue['labels'] = [name for name in issue['labels'] if name != value('--remove-label')]
    else:
        issue['title'] = value('--title')
        issue['body'] = Path(value('--body-file')).read_bytes().decode()
        event('github-edit')
    save()
elif a == ['issue','view']:
    issue = db['github'][args[2]]
    gh_result(issue if '-q' not in args else issue['body'])
elif a == ['label','create']:
    assert args[2] == 'loop:draft'
elif a == ['api','-X'] and args[2:3] == ['POST']:
    path = args[3]
    assert path.endswith('/comments')
    number = path.split('/')[-2]
    comments = db['comments'].setdefault(number,[])
    entry = {'id':1000 + sum(map(len, db['comments'].values())),'body':value('-f')[len('body='):],'user':{'login':'fixture'}}
    comments.append(entry)
    event('github-comment')
    if mode == 'lose-comment':
        sys.exit(1)
    gh_result(entry)
elif a == ['api','user']:
    print('fixture')
elif a == ['api','-X'] and args[2:3] == ['PATCH']:
    ident = int(args[3].rsplit('/',1)[1])
    entry = next(c for rows in db['comments'].values() for c in rows if c['id'] == ident)
    entry['body'] = value('-f')[len('body='):]
    event('github-comment-edit')
    gh_result(entry)
elif a == ['api','--paginate']:
    path = next(arg for arg in args if arg.startswith('repos/'))
    suffix = path.split('/issues',1)[1]
    if not suffix:
        gh_result([list(db['github'].values())])
    elif suffix.endswith('/comments'):
        gh_result([db['comments'].get(suffix.split('/')[1],[])])
    else:
        parent = suffix.split('/')[1]
        gh_result([[db['github'][n] for n in db['children'].get(parent,[])]])
elif a == ['api','graphql']:
    if any('addSubIssue' in arg for arg in args):
        if mode == 'lose-attach':
            sys.exit(1)
        parent = next(arg[2:] for arg in args if arg.startswith('p='))
        child = next(arg[2:] for arg in args if arg.startswith('c='))
        db['children'].setdefault(parent,[]).append(child)
        event('github-attach')
    elif any('object(oid:$head)' in arg for arg in args):
        if mode == 'move-base-in-ci':
            db['pr']['baseRefOid'] = os.environ['MOVE_BASE']
            save()
        check_runs = [{'name':row['name'],'status':'COMPLETED',
                       'conclusion':{'pass':'SUCCESS','fail':'FAILURE','skipping':'SKIPPED'}[row['bucket']]}
                      for row in db['checks']]
        requested_head = next(arg[5:] for arg in args if arg.startswith('head='))
        gh_result([{'data':{'repository':{'object':{'oid':requested_head,
            'statusCheckRollup':{'contexts':{'nodes':check_runs}}}}}}])
    else:
        data = db['pr']
        if mode == 'move-base':
            data['baseRefOid'] = os.environ['MOVE_BASE']
            save()
        gh_result([{'data':{'repository':{'pullRequest':{
            'headRefOid':data['headRefOid'],'reviewDecision':data['reviewDecision'],
            'reviewThreads':{'nodes':[{'isResolved':True}]}
        }}}}])
elif args and args[0]=='api' and args[1].startswith('repos/'):
    print(args[1].rsplit('/',1)[1])
elif a == ['repo','view'] and value('--json') == 'defaultBranchRef':
    print('main')
elif a == ['pr','list']:
    known = db.get('created',{}).get(value('--head'),{}).get('base') == value('--base')
    gh_result([{'number':db['pr']['number']}] if known else [])
elif a == ['pr','create']:
    db.setdefault('created',{})[value('--head')] = {
        'title':value('--title'),'base':value('--base'),'body':Path(value('--body-file')).read_text()}
    event('pr-create')
    if mode == 'lose-pr':
        sys.exit(1)
    print(f"https://github.com/org/test/pull/{db['pr']['number']}")
elif a == ['pr','view']:
    item = db.get('prs',{}).get(args[2],db['pr'])
    gh_result(item)
elif a == ['pr','checks']:
    if '--watch' in args and any(row['bucket'] == 'fail' for row in db['checks']):
        sys.exit(1)
    gh_result(db['checks'])
else:
    raise RuntimeError(args)
'''


check_grill_me_routing()

with tempfile.TemporaryDirectory(prefix='loop-mocks-') as tmp:
    root = Path(tmp)
    repo = root/'repo'
    repo.mkdir()
    db_path = root/'db.json'
    bin_path = root/'bin'
    bin_path.mkdir()
    for tool in ('gh','jira-mcp-mock.py'):
        path = bin_path/tool
        path.write_text(f'#!{sys.executable}\n' + MOCK)
        path.chmod(0o755)
    python = bin_path/'python3'
    python.write_text(f'''#!{sys.executable}
import os, sys
if len(sys.argv) > 1 and sys.argv[1].endswith('/jira_mcp.py'):
    os.execv({sys.executable!r}, [{sys.executable!r}, {str(bin_path/'jira-mcp-mock.py')!r}, *sys.argv[2:]])
os.execv({sys.executable!r}, [{sys.executable!r}, *sys.argv[1:]])
''')
    python.chmod(0o755)
    mise = bin_path/'mise'
    mise.write_text(f'''#!{sys.executable}
import os, sys, tomllib
assert os.environ['MISE_QUIET'] == '1'
folder = os.getcwd()
if sys.argv[1] == 'exec':
    # Stand in for the Mermaid renderer.
    assert not os.path.exists('mise.toml')
    diagram = open(sys.argv[sys.argv.index('--input') + 1]).read()
    if os.environ.get('LOOP_TEST_MODE') == 'no-renderer':
        sys.exit('Error: Could not find Chrome')
    if 'BROKEN' in diagram:
        sys.exit('\\nError: Parse error on line 2:\\nExpecting NEWLINE\\nParser.parseError (https://x.invalid/a.js)')
    open(sys.argv[sys.argv.index('--output') + 1], 'w').write('<svg/>')
    sys.exit()
assert 'loop-tree-' not in folder or folder in os.environ['MISE_TRUSTED_CONFIG_PATHS'].split(':'), 'untrusted'
command, name = sys.argv[1:]
assert command == 'run'
with open('mise.toml', 'rb') as stream:
    task = tomllib.load(stream)['tasks'][name]
os.execvp('bash', ['bash', '-c', task['run']])
''')
    mise.chmod(0o755)
    env = os.environ.copy()
    for key in ('LOOP_DIR', 'LOOP_WRITE_LOCK', 'LOOP_GH_REPO', 'LOOP_JIRA_PROJECT',
                'ATLASSIAN_SITE', 'ATLASSIAN_EMAIL', 'ATLASSIAN_API_TOKEN'):
        env.pop(key, None)
    env.update(PATH=f'{bin_path}:{env["PATH"]}', LOOP_TEST_DB=str(db_path))
    def run(*args, ok=True, mode='', selected=None, working=None):
        local_env = (selected or env).copy()
        local_env['LOOP_TEST_MODE'] = mode
        result = subprocess.run(args, cwd=working or repo, env=local_env, capture_output=True, text=True, timeout=25)
        assert (result.returncode == 0) == ok, (args, result)
        return result
    def loop(*args, **kwargs):
        return run(str(entry), *args, **kwargs)
    def load():
        return json.loads(db_path.read_text())
    def write(data):
        db_path.write_text(json.dumps(data))
    # The check honours switches, so tests can force a hang, a flake, a worktree change, or a failure.
    check_command = ('test -z "$LOOP_TEST_SLOW" || sleep 30; '
                     'test -z "$LOOP_TEST_FLAKE" || test -e "$LOOP_TEST_FLAKE" || { touch "$LOOP_TEST_FLAKE"; exit 1; }; '
                     'test -z "$LOOP_TEST_DIRTY" || touch dirty.txt; test -z "$LOOP_TEST_FAIL" && '
                     'grep -q enabled feature.txt && echo PASS-BC1 || { echo FAIL-BC1; exit 1; }')
    def design_spec(description, docs='None, because no doc describes the report.'):
        return (f'## Product spec\n{description}\n'
                '### Functional requirements\n- Return a report.\n'
                '### Non-functional requirements\n- A failed request creates no file.\n'
                '## Behaviour criteria\n- [ ] BC-1: Given a request, when it succeeds, then return a report.\n'
                '## Technical spec\n### Decisions\n#### D-1: Where to retry\n'
                '- **Choice** The exporter retries.\n- **Why** It owns the file.\n'
                '- **Rejected** A retry in each caller, because it can save twice.\n- **Decided by** Agent\n'
                '#### D-2: When to retry\n'
                '- **Choice** After a timeout.\n- **Why** Other errors are final.\n'
                '- **Rejected** After each error, because it hides defects.\n- **Depends on** D-1\n- **Decided by** User\n'
                '#### Assumptions\n- The store rejects a duplicate ID.\n  **If wrong** a retry saves two reports.\n'
                '### Architecture decision\n'
                'The exporter owns the report. For example, it writes a CSV file.\n'
                '### Data models\nNo changes.\n### Interfaces\nNo changes.\n'
                '### Folder structure\n```text\nfeature.txt MOD\n```\n'
                '### Workflows\n```mermaid\nsequenceDiagram\n    User->>Exporter: Export\n```\n'
                '## Plan\n- [ ] Export the report.\n'
                '  - **Verify** Run the check.\n'
                '  - **Run** `mise run test:integration`\n'
                '  - **Covers** BC-1\n'
                '  - **Suite** integration\n'
                '  - **Test** `export returns a report`\n'
                '  - **Expected** The check passes.\n'
                f'  - **Docs** {docs}\n')
    def configure(work):
        folder = work/'.loop'
        folder.mkdir()
        (folder/'config.json').write_text('{"gh":{"repo":"org/test"},"jira":{"site":"trusted.example.invalid","project":"ENG"}}')
        (folder/'spec.md').write_text(design_spec('The approved report spec.'))
        (folder/'scope.json').write_text('{"jira":{"epic":"ENG-17"},"subissues":["Add export"]}')
    design_report = {'inspected':True, 'summary':'Reviewed the product and technical design.', 'findings':[]}
    def review_design(work, report=design_report, ok=True):
        request = Path(loop('design-review',working=work).stdout.strip())
        (request.parent/'report.json').write_text(json.dumps(report))
        return loop('record-design-review','DesignReviewer',working=work,ok=ok).stderr
    def push(title, **kwargs):
        return loop('draft','push','--title',title,'--body-file','.loop/spec.md',**kwargs)
    approval = ('approve','--scope-file','.loop/scope.json')
    def approve(work, title='Export reports'):
        push(title,working=work)
        loop('approve-product',working=work)
        push(title,working=work)
        review_design(work)
        loop(*approval,working=work)
    def change_pr(**changes):
        data = load()
        data['pr'].update(changes)
        write(data)
    def event_count(label):
        return load()['events'].count(label)
    def commit(label, *paths, working=None):
        run('git','add','--',*paths,working=working)
        run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture','commit','-qm',label,working=working)
        return run('git','rev-parse','HEAD',working=working).stdout.strip()
    run('git','init','-q','-b','draft/export')
    (repo/'.gitignore').write_text('.loop/\n')
    def tasks(**commands):
        return ''.join(f'[tasks."{name.replace("_", ":")}"]\nrun = {json.dumps(command)}\n'
                       for name, command in commands.items())
    folders = '[_.suites]\nintegration = "tests/integration"\n'
    mise_config = folders + tasks(test_unit='true', test_integration='bash tests/check.sh')
    (repo/'tests/integration').mkdir(parents=True)
    (repo/'tests/integration/export.sh').write_text('# export returns a report\n')
    (repo/'tests/check.sh').write_text(check_command + '\n')
    (repo/'mise.toml').write_text(mise_config)
    base = commit('base','.gitignore','mise.toml','tests')
    (repo/'feature.txt').write_text('enabled\n')
    head = commit('feature','feature.txt')
    configure(repo)
    epic = {'key':'ENG-17','fields':{'summary':'Reports','project':{'key':'ENG'},
            'issuetype':{'hierarchyLevel':1},'status':{'name':'Open'}}}
    write({'github':{},'jira':{'ENG-17':epic},'links':{},'children':{},'comments':{},'events':[],'next':212,
           'checks':[{'name':'integration','bucket':'pass','link':'https://ci.example.invalid/runs/1'}],
           'pr':{'number':7,'state':'OPEN','url':'fixture','title':'ENG-51 feat: export reports',
                 'headRefName':'ENG-51-export','headRefOid':head,'body':'Closes #212','isDraft':False,
                 'mergeable':'MERGEABLE','mergeStateStatus':'CLEAN','baseRefName':'main','baseRefOid':head,
                 'headRepository':{'name':'test'},'headRepositoryOwner':{'login':'org'},'reviewDecision':'APPROVED','statusCheckRollup':[],
                 'closingIssuesReferences':[{'number':212,'url':'https://github.com/org/test/issues/212'}]}})

    loop('sync','verify')
    config_path = repo/'.loop/config.json'
    saved_config = config_path.read_text()
    config_path.write_text(saved_config.replace('trusted.example.invalid', 'other.example.invalid'))
    assert 'not available through MCP' in loop('sync','verify',ok=False).stderr
    config_path.write_text(saved_config)
    loop('sync','verify')
    assert 'push the plan to its GitHub issue first' in loop('approve',ok=False).stderr
    assert 'next: run loop start' in loop('where').stdout

    assert 'needs --title' in loop('draft','push','--body-file','.loop/spec.md',ok=False).stderr
    assert 'push the product page' in loop('approve-product',ok=False).stderr
    spec_file = repo/'.loop/spec.md'
    full_spec = spec_file.read_text()
    product_part, plan_part = full_spec.split('## Technical spec\n')
    plan_part = '## Technical spec\n' + plan_part
    spec_file.write_text(product_part)
    push('Export reports',ok=False,mode='lose-github')
    assert event_count('github-create') == 1
    assert push('Export reports').stdout.strip() == '#212'
    assert event_count('github-create') == 1 and event_count('github-edit') == 0
    assert 'loop:draft' in load()['github']['212']['labels']
    first_draft = product_part
    spec_file.write_text(first_draft + '\nA later draft.\n')
    loop('draft','push','--body-file','.loop/spec.md')
    assert 'A later draft.' in load()['github']['212']['body'] and event_count('github-edit') == 1
    data = load()
    data['github']['212']['body'] = data['github']['212']['body'].replace('A later draft.', 'A reviewer edit.')
    data['comments']['212'] = [{'id':1,'body':'Please cover empty reports.','user':{'login':'reviewer'}}]
    write(data)
    spec_file.write_text(first_draft + '\nA local edit.\n')
    conflict = loop('draft','push','--body-file','.loop/spec.md',ok=False).stderr
    assert 'changed on GitHub since the last sync' in conflict and '-A reviewer edit.' in conflict, conflict
    assert 'A reviewer edit.' in load()['github']['212']['body']
    assert 'has changes that are not on GitHub' in loop('draft','pull','--body-file','.loop/spec.md',ok=False).stderr
    loop('draft','pull','--body-file','.loop/remote.md')
    assert (repo/'.loop/remote.md').read_text() == first_draft + '\nA reviewer edit.\n'
    spec_file.write_text(first_draft)
    loop('draft','push','--body-file','.loop/spec.md')
    assert 'A reviewer edit.' not in load()['github']['212']['body']
    comment, = json.loads(loop('draft','comments').stdout)
    assert comment['author'] == 'reviewer' and comment['body'] == 'Please cover empty reports.'
    data = load()
    data['comments'] = {}
    write(data)
    print('PASS the GitHub issue holds each draft, and an edit on GitHub is never overwritten')

    def plan_comments():
        return [row for row in load()['comments'].get('212',[]) if row['body'].startswith('<!-- loop-plan -->')]
    draft = ('draft','push','--body-file','.loop/spec.md')
    spec_file.write_text(full_spec)
    assert 'the technical plan waits' in loop(*draft).stderr and plan_comments() == []
    assert 'has changes that are not on GitHub' in loop('draft','pull','--body-file','.loop/spec.md',ok=False).stderr
    status = loop('where').stdout
    assert 'product page: not reviewed' in status and 'ask the user to review the product page' in status
    assert Path(status.split('read: ')[1].strip()).is_file()
    spec_file.write_text('## Product spec\nNo criteria yet.\n' + plan_part)
    assert 'needs a nonempty Product spec and Behaviour criteria' in loop('approve-product',ok=False).stderr
    spec_file.write_text(full_spec.replace('The approved report spec.','Another product.'))
    assert 'does not show this version of the product page' in loop('approve-product',ok=False).stderr
    spec_file.write_text(full_spec)
    loop('approve-product','--note','Good page')
    spec_file.write_text(product_part)
    status = loop('where').stdout
    assert 'next: settle the technical decisions' in status and status.strip().endswith('/decisions.md')
    spec_file.write_text(full_spec)
    loop(*draft,ok=False,mode='lose-comment')
    loop(*draft)
    comment, = plan_comments()
    assert comment['body'].strip() == '<!-- loop-plan -->\n' + plan_part.strip()
    assert '## Technical spec' not in load()['github']['212']['body']
    assert loop('draft','comments').stdout.strip() == '[]'
    spec_file.write_text(full_spec.replace('The exporter owns the report.','The store owns the report.'))
    loop(*draft)
    comment, = plan_comments()
    assert 'The store owns the report.' in comment['body'] and event_count('github-comment-edit') == 1
    data = load()
    data['comments']['212'][0]['body'] = comment['body'].replace('The store owns', 'A reviewer owns')
    write(data)
    spec_file.write_text(full_spec)
    assert 'plan comment on #212 changed on GitHub' in loop(*draft,ok=False).stderr
    loop('draft','pull','--body-file','.loop/remote-plan.md')
    assert (repo/'.loop/remote-plan.md').read_text() == (
        product_part + '\n' + plan_part.replace('The exporter owns', 'A reviewer owns'))
    loop(*draft)
    assert 'The exporter owns the report.' in plan_comments()[0]['body']
    # A changed product page is pushed for review, and the plan comment waits.
    spec_file.write_text(full_spec.replace('The approved report spec.','A wider product.') + '\nMore plan.\n')
    assert 'the technical plan waits' in loop(*draft).stderr
    assert 'A wider product.' in load()['github']['212']['body'] and 'More plan.' not in plan_comments()[0]['body']
    spec_file.write_text(full_spec)
    loop(*draft)
    print('PASS the technical plan follows in one comment, only after the product page is reviewed')

    broken_diagram = '```mermaid\nsequenceDiagram\n    A->>B: BROKEN\n```\n'
    spec_file.write_text(full_spec.replace('## Plan\n', broken_diagram + '## Plan\n'))
    before = load()
    for command in (draft, ('design-review',)):
        error = loop(*command,ok=False).stderr
        assert 'Diagram 2 of 2, under "Workflows", does not render' in error, error
        assert 'Parse error on line 2' in error and 'https://' not in error, error
        error = loop(*command,ok=False,mode='no-renderer').stderr
        assert 'do not change the diagrams' in error and 'Could not find Chrome' in error, error
    assert load() == before, 'a broken diagram must not reach GitHub'
    assert 'round' not in loop('where').stdout, 'a broken diagram must not use a review round'
    spec_file.write_text(full_spec.replace('## Plan\n', '<!--\n' + broken_diagram + '-->\n## Plan\n'))
    loop(*draft)
    spec_file.write_text(full_spec)
    loop(*draft)
    print('PASS a spec with a broken Mermaid diagram is not pushed or reviewed')

    spec_path = repo/'.loop/spec.md'
    saved_spec = spec_path.read_text()
    assert 'next: finish the spec, then run loop design-review' in loop('where').stdout
    for bad_spec in (product_part,
                     '~~~~md\n' + saved_spec + '~~~~\n',
                     '<!--\n' + saved_spec + '-->\n',
                     product_part + '## Technical spec\n## Plan\n' + saved_spec.split('## Plan\n')[1],
                     saved_spec + '\n## Product spec\nDuplicate.\n',
                     '## Product spec\n<!-- TODO -->\n## Behaviour criteria\n<!-- TODO -->\n'
                     '## Technical spec\n<!-- more\nnotes -->\n'):
        spec_path.write_text(bad_spec)
        assert 'reviewed sections' in loop('design-review',ok=False).stderr, bad_spec
    for bad_plan, message in ((saved_spec.replace('BC-1: ', ''), 'needs an ID'),
                              (saved_spec.replace('when it succeeds, ', ''), 'needs Given, When, and Then'),
                              (saved_spec.replace('  - **Covers** BC-1\n', ''), 'no Run command that covers it'),
                              (saved_spec.split('## Plan')[0], 'one Plan heading'),
                              (saved_spec.replace('mise run test:integration', 'make test'),
                               'run a mise task, such as mise run test:unit, not make test'),
                              (saved_spec.replace('  - **Suite** integration\n', ''), 'Covers needs a Suite'),
                              (saved_spec.replace('**Suite** integration', '**Suite** smoke'),
                               'suite smoke has no task test:smoke in mise.toml'),
                              (saved_spec.replace('  - **Test** `export returns a report`\n', ''), 'Covers needs a Test'),
                              (saved_spec.replace('**Test** `export returns a report`', '**Test** None.'),
                               'or None and the reason'),
                              (saved_spec.replace('### Workflows', '### Flows'), 'expected one Workflows heading'),
                              (saved_spec.replace('### Decisions', '### Choices'), 'expected one Decisions heading'),
                              (saved_spec.replace('#### D-1: ', '#### '), 'needs an ID and a title'),
                              (saved_spec.replace('#### D-2: ', '#### D-1: '), 'D-1 is used more than once'),
                              (saved_spec.replace('- **Why** It owns the file.\n', '- **Why**\n'), 'needs a Why entry'),
                              (saved_spec.replace('**Decided by** User', '**Decided by** Open'),
                               'needs Decided by User or Agent'),
                              (saved_spec.replace('**Depends on** D-1', '**Depends on** D-7'), 'unknown decision D-7'),
                              (saved_spec.replace('  **If wrong** a retry saves two reports.\n', ''),
                               'needs its effect under If wrong'),
                              (saved_spec.replace('  - **Docs** None, because no doc describes the report.\n', ''),
                               'the plan needs a Docs entry'),
                              (saved_spec.replace('**Docs** None, because no doc describes the report.', '**Docs** None.'),
                               'or None and the reason'),
                              (saved_spec.replace('The approved report spec.', 'Another product.'),
                               'has not reviewed this version of the product page')):
        spec_path.write_text(bad_plan)
        result = loop('design-review',ok=False).stderr
        assert message in result, result
    scope_check = entry.parent/'lib/spec-structure.py'
    for prefix in ('```xml\n<!--\n```\n',
                   'Explain `<!--` literally.\n',
                   'Explain `` `<!--` `` literally.\n',
                   'Explain \\<!-- literally.\n'):
        probe = subprocess.run([sys.executable, str(scope_check), '--review-scope-only'],
                               input=prefix + saved_spec, text=True, capture_output=True)
        assert probe.returncode == 0, (prefix, probe.stderr)
    spec_path.write_text(saved_spec)
    assert 'run loop design-review first' in loop('record-design-review','DesignReviewer',ok=False).stderr
    assert 'no passing design review' in loop(*approval,ok=False).stderr
    design_blocker = {'severity':'blocker','title':'A retry repeats the report','path':'feature.txt',
                      'scenario':'A repeat after a timeout saves two reports.'}
    for report, message in (({**design_report,'inspected':False}, 'could not finish the review'),
                            ({'inspected':True,'summary':'Fine.'}, 'needs inspected, summary, and findings'),
                            ({**design_report,'findings':[{**design_blocker,'scenario':''}]}, 'finding 1 needs'),
                            ({**design_report,'findings':[design_blocker]}, 'fix all findings together')):
        assert message in review_design(repo,report,ok=False), message
    assert 'next: fix all findings of the design review together' in loop('where').stdout
    assert 'no passing design review' in loop(*approval,ok=False).stderr
    request = Path(loop('design-review').stdout.strip())
    assert str(request.parent/'report.json') in request.read_text()
    assert (request.parent/'spec.md').read_text() == saved_spec
    assert 'next: give the design review request to a fresh subagent' in loop('where').stdout
    spec_path.write_text(saved_spec + '\nA later edit.\n')
    assert 'spec changed after the review request' in loop('record-design-review','DesignReviewer',ok=False).stderr
    for number in (2, 3):
        spec_path.write_text(saved_spec + f'\nDraft {number}.\n')
        for _ in range(2):
            assert f'round {number} of 3' in loop('design-review').stderr
    assert 'design review rounds: 3 of 3 used' in loop('where').stdout
    spec_path.write_text(saved_spec + '\nDraft 4.\n')
    assert 'stop revising the spec' in loop('design-review',ok=False).stderr
    loop('allow-retry','--note','One more design round')
    assert 'round 1 of 3' in loop('design-review').stderr
    spec_path.write_text(saved_spec)
    result = review_design(repo)
    assert 'decisions that you made yourself:\nD-1: Where to retry' in result and 'D-2' not in result, result
    approve(repo)
    status = loop('where').stdout
    assert 'design review rounds' not in status and 'next: run loop publish' in status
    print('PASS a fourth design review round needs the user, and each version needs its own review')
    state = Path(loop('state-path').stdout.strip())
    design_review = Path(json.loads(state.read_text())['approval']['reviewFile'])
    saved_review = design_review.read_text()
    design_review.write_text(saved_review + '\n')
    assert 'plan: STALE' in loop('where',ok=False).stdout
    design_review.unlink()
    assert 'plan: STALE' in loop('where',ok=False).stdout
    design_review.write_text(saved_review)
    print('PASS the loop checks the spec, writes the design review request, and pins the recorded review')

    scope_file = repo/'.loop/scope.json'
    saved_scope = scope_file.read_text()
    optional = json.loads(saved_config)
    optional['jira']['required'] = False
    without = {'gh':optional['gh']}
    def scope_result(settings, scope):
        config_path.write_text(json.dumps(settings))
        scope_file.write_text(json.dumps(scope))
        result = subprocess.run([str(entry),*approval],cwd=repo,env=env,capture_output=True,text=True,timeout=25)
        return result.returncode == 0
    mapped, epic_scope = json.loads(saved_config), {'jira':{'epic':'ENG-17'},'subissues':[]}
    for settings, scope, accepted in (
            (mapped, epic_scope, True), (mapped, {'jira':None,'subissues':[]}, False), (mapped, {'subissues':[]}, False),
            (mapped, {'jira':{'epic':'ENG-99'},'subissues':[]}, False), (mapped, {**epic_scope,'subissues':['A','A']}, False),
            (optional, {'jira':None,'subissues':[]}, True), (optional, {'subissues':[]}, False), (optional, epic_scope, True),
            (without, {'subissues':[]}, True), (without, epic_scope, False)):
        assert scope_result(settings, scope) == accepted, (settings, scope)
    assert scope_result(json.loads(saved_config), json.loads(saved_scope))
    config_path.write_text(saved_config)
    other_repo = dict(env, LOOP_GH_REPO='another/repo')
    assert 'different GitHub repository' in loop('publish',ok=False,selected=other_repo).stderr
    data = load()
    approved_body = data['github']['212']['body']
    data['github']['212']['body'] = 'Changed after approval'
    write(data)
    assert 'differs from the approved plan' in loop('publish',ok=False).stderr
    assert 'does not show this version' in loop(*approval,ok=False).stderr
    data['github']['212']['body'] = approved_body
    approved_comment = data['comments']['212'][0]['body']
    data['comments']['212'][0]['body'] = approved_comment + '\nChanged after approval'
    write(data)
    assert 'plan comment of issue #212 differs' in loop('publish',ok=False).stderr
    data['comments']['212'][0]['body'] = approved_comment
    write(data)
    assert event_count('github-create') == 1 and event_count('jira-create') == 0
    assert 'publish: PENDING' in loop('where').stdout
    assert 'not published' in loop('verify',ok=False).stderr
    print('PASS one approval covers the live issue, the sub-issues, and the Jira choice of the repository')

    publish = ('publish','--slug','export')
    loop(*publish,ok=False,mode='lose-attach')
    data = load()
    data['jira']['ENG-80'] = {'key':'ENG-80','fields':{'summary':'Export reports',
        'parent':{'key':'ENG-99'},'project':{'key':'ENG'},'description':'Mirrors https://github.com/org/test/issues/212',
        'status':{'name':'Open'},'labels':['gh-issue-212'],'issuetype':{'name':'Story'}}}
    write(data)
    assert 'is not a Story for #212 under ENG-17' in loop(*publish,ok=False).stderr
    data = load()
    del data['jira']['ENG-80']
    write(data)
    assert event_count('github-create') == 2 and event_count('github-attach') == 1
    loop(*publish,ok=False,mode='lose-jira')
    assert event_count('jira-create') == 1
    loop(*publish,ok=False,mode='lose-comment')
    loop(*publish,ok=False,mode='lose-link')
    assert event_count('jira-link') == 1
    loop(*publish,ok=False,mode='lose-link-invisible')
    assert event_count('jira-create') == 2 and event_count('jira-link-attempt') == 1
    blocked = loop(*publish,ok=False).stderr
    assert 'is unresolved (jira-remotelink 213 ENG-52)' in blocked and event_count('jira-link-attempt') == 1, blocked
    data = load()
    data['links']['ENG-52'] = {'id':'2','object':{'url':'https://github.com/org/test/issues/213','title':'x'}}
    write(data)
    path_before = loop('state-path').stdout.strip()
    assert loop(*publish).stdout.strip() == 'ENG-51-export'
    assert loop('state-path').stdout.strip() == path_before
    loop('publish')
    assert event_count('github-create') == 2 and event_count('jira-create') == 2 and event_count('jira-link') == 1
    assert [len(load()['comments'][number]) for number in ('212','213')] == [2,1]
    assert 'loop:draft' not in load()['github']['212']['labels']
    tickets = load()['jira']
    assert tickets['ENG-52']['fields']['parent'] == {'key':'ENG-51'}
    assert all(tickets[key]['fields']['status']['name'] == 'In Progress' for key in ('ENG-51','ENG-52'))
    print('PASS publish recovers from each lost response without a duplicate record')

    def reconcile(*args, **kwargs):
        return loop('sync','jira','--gh','212',*args,**kwargs).stderr
    def child(**changes):
        data = load()
        data['github']['213'].update(changes)
        write(data)
    def ticket_status(key='ENG-52'):
        return load()['jira'][key]['fields']['status']['name']
    assert reconcile() == ''
    assert 'plan item has no sub-issue: Export the report.' in loop('analyze','--gh','212',ok=False).stdout
    child(title='Add CSV export',state='closed')
    before = load()
    preview = reconcile('--dry-run')
    assert "title 'Add export' -> 'Add CSV export'" in preview and 'status In Progress -> Done' in preview, preview
    assert load() == before
    assert reconcile() == preview and reconcile() == ''
    assert ticket_status() == 'Done' and load()['jira']['ENG-52']['fields']['summary'] == 'Add CSV export'
    child(title='Add export',state='open')
    reconcile()
    assert ticket_status() == 'In Progress'
    data = load()
    data['jira']['ENG-52']['fields']['status'] = {'name':'In Review'}
    write(data)
    assert reconcile() == '' and ticket_status() == 'In Review'
    child(state='closed',state_reason='not_planned')
    assert 'closed as not_planned; ENG-52 stays at In Review' in reconcile()
    child(state='open',state_reason=None)
    data = load()
    data['github']['214'] = {'number':214,'node_id':'214','title':'Fresh issue','body':'','state':'open','labels':[]}
    write(data)
    assert 'give its epic with --epic' in loop('sync','jira','--gh','214',ok=False).stderr
    assert "create Story 'Fresh issue'" in loop('sync','jira','--gh','214','--dry-run').stderr
    assert event_count('jira-create') == 2
    data = load()
    del data['github']['214']
    write(data)
    print('PASS the reconcile script corrects Jira from GitHub and changes nothing on a second run')

    assert 'next: implement the plan' in loop('where').stdout
    run('git','init','-q','--bare',str(root/'origin.git'))
    run('git','remote','add','origin',str(root/'origin.git'))
    run('git','push','-q','origin',f'{base}:refs/heads/main')
    (repo/'.loop/pr.md').write_text('Adds the report export.\n')
    good = load()['pr'].copy()
    change_pr(headRepositoryOwner={'login':'fork'})
    assert 'does not match the intended' in loop('bind-pr','--pr','7','--base','main',ok=False).stderr
    change_pr(**good)
    change_pr(body='~~~text' + chr(10) + 'Refs #212' + chr(10) + '~~~', closingIssuesReferences=[])
    assert 'does not match the intended' in loop('bind-pr','--pr','7','--base','main',ok=False).stderr
    loop('open-pr','--title','feat: export reports','--body-file','.loop/pr.md','--base','main','--partial')
    assert load()['created']['ENG-51-export'] == {
        'title':'ENG-51 feat: export reports', 'base':'main', 'body':'Adds the report export.\n\n\nRefs #212\n'}
    assert run('git','rev-parse','refs/remotes/origin/ENG-51-export').stdout.strip() == head
    change_pr(state='MERGED')
    loop('sync','jira')
    assert ticket_status('ENG-51') == 'In Progress'
    data = load()
    data['prs'] = {'7':data['pr']}
    good = dict(good,number=8)
    data['pr'] = good
    data['github']['212']['title'] = 'Export reports'
    write(data)
    loop('bind-pr','--pr','8','--base','main')
    data = load()
    data['github']['212']['state'] = 'closed'
    write(data)
    loop('sync','jira')
    assert ticket_status('ENG-51') == 'Done'
    data = load()
    data['github']['212']['state'] = 'open'
    data['links'].pop('ENG-51')
    write(data)
    # A Jira failure only warns, and the binding still succeeds.
    assert 'Jira is behind GitHub' in loop('bind-pr','--pr','8','--base','main',mode='lose-link').stderr
    loop('sync','jira')
    print('PASS explicit PR binding rejects fork substitutions and fenced references')

    change_pr(**good)
    data = load()
    data['checks'] = []
    write(data)
    assert 'run loop verify' in loop('ship-gate','--no-ci',ok=False).stderr
    assert 'unknown subcommand' in loop('record-evidence','review',ok=False).stderr
    (repo/'scratch.txt').write_text('uncommitted\n')
    assert 'clean worktree' in loop('verify',ok=False).stderr
    (repo/'scratch.txt').unlink()
    assert 'run loop verify' in loop('prove-fail',ok=False).stderr
    loop('verify')
    assert 'checks must not modify' in loop('verify',ok=False,selected=dict(env, LOOP_TEST_DIRTY='1')).stderr
    (repo/'dirty.txt').unlink()
    assert 'run loop verify' in loop('ship-gate','--no-ci',ok=False).stderr
    loop('verify')
    assert 'checks failed: C1' in loop('verify',ok=False,selected=dict(env, LOOP_TEST_FAIL='1')).stderr
    assert 'run loop verify' in loop('ship-gate','--no-ci',ok=False).stderr
    result = loop('verify',ok=False,selected=dict(env, LOOP_TEST_SLOW='1', LOOP_CHECK_SECONDS='1')).stderr
    assert 'C1 TIMEOUT' in result and 'checks failed: C1' in result, result
    def recorded_state():
        return json.loads(state.read_text())
    def evidence(kind):
        return json.loads(Path(recorded_state()[f'evidence_{kind}']['file']).read_text())
    assert recorded_state()['failures'] == {'C1':[head]}
    assert 'C1 FLAKY' in loop('verify',selected=dict(env, LOOP_TEST_FLAKE=str(root/'flake'))).stderr
    assert evidence('verify')['checks'][0]['flaky'] is True and recorded_state()['failures'] == {}
    loop('verify')
    assert evidence('verify')['checks'][0]['flaky'] is False
    assert 'run loop prove-fail' in loop('ship-gate','--no-ci',ok=False).stderr
    print('PASS loop verify runs the approved checks on a clean commit, and a failure replaces a pass')

    failing = dict(env, LOOP_TEST_FAIL='1')
    for attempt in range(3):
        run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture',
            'commit','--allow-empty','-qm',f'attempt {attempt}')
        for _ in range(2):
            if attempt < 2:
                assert 'checks failed: C1' in loop('verify',ok=False,selected=failing).stderr
    assert 'checks failed: C1' in loop('verify',ok=False,selected=failing).stderr
    assert 'stop changing code: C1 failed on 3 commits' in loop('verify',ok=False).stderr
    assert 'stop changing code' in loop('review','--base',head,ok=False).stderr
    assert 'stop changing code' in loop('ship-gate','--no-ci',ok=False).stderr
    assert 'retries: STOPPED -- C1 failed on 3 commits' in loop('where').stdout
    assert 'usage' in loop('allow-retry','--note',' ',ok=False).stderr
    loop('allow-retry','--note','Try the other parser')
    assert [item['note'] for item in recorded_state()['retryApprovals']][-1] == 'Try the other parser'
    assert 'no failed attempts' in loop('allow-retry','--note','again',ok=False).stderr
    run('git','reset','-q','--hard',head)
    loop('verify')
    print('PASS three failed commits stop the run until the user allows more attempts')

    breaks = repo/'.loop/breaks'
    assert 'add one deliberate break' in loop('prove-fail',ok=False).stderr
    breaks.mkdir()
    (repo/'feature.txt').write_text('disabled\n')
    (breaks/'bc-1.patch').write_text(run('git','diff').stdout)
    run('git','checkout','--','feature.txt')
    def new_file_patch(path, text):
        return (f'diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n'
                f'+++ b/{path}\n@@ -0,0 +1 @@\n+{text}\n')
    (breaks/'touch-test.patch').write_text(new_file_patch('tests/fake.sh', 'exit 1'))
    (breaks/'unrelated.patch').write_text(new_file_patch('other.txt', 'noise'))
    def define_break(name, patch, failure, check='C1'):
        for old in breaks.glob('*.json'):
            old.unlink()
        (breaks/f'{name}.json').write_text(json.dumps({'covers':'BC-1','check':check,'patch':patch,'failure':failure}))
    def assert_untouched():
        assert run('git','worktree','list','--porcelain').stdout == worktrees
        assert run('git','status','--porcelain','--untracked-files=all').stdout == ''
        assert run('git','rev-parse','HEAD').stdout.strip() == head
        assert (repo/'feature.txt').read_text() == 'enabled\n'
    worktrees = run('git','worktree','list','--porcelain').stdout
    for name, patch, failure, check, message in (
            ('test-file', 'touch-test.patch', 'FAIL-BC1', 'C1', 'only implementation files, not tests/fake.sh'),
            ('wrong-check', 'bc-1.patch', 'FAIL-BC1', 'C9', 'verified Run check that covers BC-1'),
            ('generic', 'bc-1.patch', 'BC1', 'C1', 'also matches the passing log of C1'),
            ('unrelated', 'unrelated.patch', 'FAIL-BC1', 'C1', 'unrelated (BC-1, C1): not-caught'),
            ('wrong-failure', 'bc-1.patch', 'NO-SUCH-FAILURE', 'C1', 'wrong-failure (BC-1, C1): inconclusive')):
        define_break(name, patch, failure, check)
        result = loop('prove-fail',ok=False).stderr
        assert message in result, (name, result)
        assert_untouched()
    for old in list(breaks.iterdir()):
        old.unlink()
    add_break = ('add-break','BC-1','--failure','FAIL-BC1')
    assert 'change the implementation' in loop(*add_break,ok=False).stderr
    (repo/'feature.txt').write_text('disabled\n')
    assert 'no approved check covers BC-9' in loop('add-break','BC-9','--failure','x',ok=False).stderr
    assert 'choose the check for BC-1' in loop(*add_break,'--check','C7',ok=False).stderr
    (repo/'stray.txt').write_text('uncommitted\n')
    assert 'commit or remove everything else' in loop(*add_break,ok=False).stderr
    (repo/'stray.txt').unlink()
    assert (repo/'feature.txt').read_text() == 'disabled\n'
    loop(*add_break)
    assert sorted(path.name for path in breaks.iterdir()) == ['bc-1.json','bc-1.patch']
    assert_untouched()
    leftovers = {}
    for kind in ('killed', 'live', 'unmarked'):
        tree = root/f'loop-tree-{kind}'/'tree'
        tree.parent.mkdir()
        run('git','worktree','add','--detach','--quiet',str(tree),head)
        (tree/'feature.txt').write_text('disabled\n')
        if kind != 'unmarked':
            (tree.parent/'owner.lock').touch()
        leftovers[kind] = tree
    with (leftovers['live'].parent/'owner.lock').open() as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        loop('prove-fail')
        assert [kind for kind, tree in leftovers.items() if tree.parent.exists()] == ['live','unmarked']
        listed = run('git','worktree','list','--porcelain').stdout
        assert 'loop-tree-killed' not in listed and 'loop-tree-live' in listed and 'loop-tree-unmarked' in listed
    for kind in ('live', 'unmarked'):
        run('git','worktree','remove','--force',str(leftovers[kind]))
    assert_untouched()
    assert 'run loop review' in loop('ship-gate','--no-ci',ok=False).stderr
    print('PASS prove-fail runs each break in a disposable worktree and needs the named failure')

    up, pid = root/'app.up', root/'app.pid'
    def use_mise(text):
        run('git','reset','-q','--hard',head)
        (repo/'mise.toml').write_text(text)
        return commit('mise','mise.toml')
    def use_app(serve):
        return use_mise(mise_config + tasks(serve=serve, serve_ready=f'test -e {up}', serve_clean=f'rm -f {up}',
                                            setup=f'touch {root}/setup.ran'))
    impatient = dict(env, LOOP_READY_SECONDS='5')
    def assert_app_stopped():
        assert not up.exists()
        try:
            os.kill(int(pid.read_text()), 0)
        except ProcessLookupError:
            return
        raise AssertionError('the app is still running')
    use_app(f'echo $$ > {pid}; touch {up}; exec sleep 60')
    up.touch()
    assert 'already running' in loop('verify',ok=False).stderr
    assert up.exists(), 'loop must not clean up an instance that it did not start'
    up.unlink()
    loop('verify')
    assert_app_stopped()
    assert not (root/'setup.ran').exists(), 'setup belongs to the temporary worktree only'
    loop('prove-fail')
    assert_app_stopped()
    assert (root/'setup.ran').exists()
    loop('verify',ok=False,selected=failing)
    assert_app_stopped()
    crashed = use_app('exit 3')
    assert 'the serve task failed with exit code 3' in loop('verify',ok=False).stderr
    stuck = use_app('sleep 60')
    assert 'not ready after 5 seconds' in loop('verify',ok=False,selected=impatient).stderr
    assert recorded_state()['failures']['app'] == sorted([crashed, stuck])
    use_mise(tasks(test_unit='true'))
    assert 'suite integration has no task test:integration in mise.toml' in loop('verify',ok=False).stderr
    run('git','reset','-q','--hard',head)
    (repo/'mise.toml').unlink()
    commit('drop mise','mise.toml')
    assert 'this repository has no mise.toml' in loop('verify',ok=False).stderr
    run('git','reset','-q','--hard',head)
    loop('verify')
    assert recorded_state()['evidence_breaks'] is None
    loop('review','--base',head)
    assert evidence('breaks')['status'] == 'pass'
    loop('prove-fail')
    assert_untouched()
    sample = repo/'tests/integration/export.sh'
    sample.write_text('# export returns a report quickly\n# exports return a report\n')
    commit('rename the test','tests')
    assert 'export returns a report is not in' not in loop('review','--base',head).stderr
    sample.write_text('# another test\n')
    (repo/'tests/elsewhere.sh').write_text('# export returns a report\n')
    commit('move the test','tests')
    assert 'export returns a report is not in the integration suite' in loop('review','--base',head,ok=False).stderr
    run('git','reset','-q','--hard',head)
    print('PASS the serve tasks give the checks a fresh app, and the loop always stops it')

    clean_report = {'inspected':True,'summary':'No defects found.','findings':[]}
    note = {'severity':'note','title':'Export may drop rows','path':'feature.txt','line':1,
            'scenario':'A large report loses its last row.'}
    proof = {'command':'make large-export','output':'--- FAIL: TestLastRow'}
    def request_review():
        request = Path(loop('review','--base',head).stdout.strip())
        for path in (request, request.parent/'spec.md', request.parent/'change.diff'):
            assert path.is_file()
        assert str(request.parent/'report.json') in request.read_text() and head in request.read_text()
        return request.parent/'report.json'
    def review(report=clean_report, ok=True):
        request_review().write_text(json.dumps(report))
        return loop('record-review','SubagentOne',ok=ok).stderr
    assert 'usage' in loop('review','--base','wrong',ok=False).stderr
    assert 'available ancestor' in loop('review','--base','0' * len(head),ok=False).stderr
    assert 'no review request' in loop('record-review','SubagentOne',ok=False).stderr
    request_review()
    assert 'wrote no valid JSON report' in loop('record-review','SubagentOne',ok=False).stderr
    assert 'usage' in loop('record-review',ok=False).stderr
    for report, message in (({**clean_report,'inspected':False}, 'could not finish the review'),
                            ({'inspected':True,'summary':'Fine.'}, 'needs inspected, summary, and findings'),
                            ({**clean_report,'findings':[{**note,'severity':'blocker'}]}, 'blocker 1 needs a reproduction'),
                            ({**clean_report,'findings':[{**note,'scenario':''}]}, 'finding 1 needs')):
        assert message in review(report,ok=False), message
    request_review().write_text(json.dumps(clean_report))
    run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture',
        'commit','--allow-empty','-qm','later commit')
    assert 'no review request covers' in loop('record-review','SubagentOne',ok=False).stderr
    run('git','reset','-q','--hard',head)
    run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture','replace','--graft',head)
    assert 'replacement' in loop('review','--base',head,ok=False).stderr
    run('git','replace','-d',head)
    assert 'review' not in recorded_state()['failures'] and recorded_state()['evidence_review'] is None
    assert 'blocker(s) remain' in review({**clean_report,'findings':[{**note,'severity':'blocker','reproduction':proof}]},ok=False)
    assert recorded_state()['failures'] == {'review':[head]}
    assert 'run loop review' in loop('ship-gate','--no-ci',ok=False).stderr
    assert 'note: feature.txt:1 Export may drop rows' in review({**clean_report,'findings':[note]})
    assert evidence('review')['reviewer'] == 'SubagentOne' and recorded_state()['failures'] == {}
    print('PASS a subagent review covers one commit, and each blocker needs a reproduction')

    change_pr(mergeable='UNKNOWN',mergeStateStatus='BLOCKED')
    assert 'base branch policy' in loop('ship-gate','--no-ci',ok=False).stderr
    change_pr(**good)
    assert '8' not in load()['comments']
    loop('ship-gate','--no-ci')
    loop('ship-gate','--no-ci')
    published, = load()['comments']['8']
    assert '| `BC-1` | `C1` pass | `bc-1` |' in published['body'], published['body']
    assert '- `feature.txt`: `Export may drop rows`' in published['body']
    assert 'More attempts allowed: `Try the other parser`' in published['body'] and str(root) not in published['body']
    assert 'ready at' in loop('where').stdout
    change_pr(baseRefOid=base)
    assert 'reviewed base' in loop('ship-gate','--no-ci',ok=False).stderr
    assert 'live checks or commit evidence differ' in loop('where',ok=False).stdout
    change_pr(baseRefOid='0' * len(head))
    assert 'cannot determine the PR merge base' in loop('ship-gate','--no-ci',ok=False).stderr
    change_pr(**good)
    moved = dict(env, MOVE_BASE=base)
    assert 'PR merge base changed' in loop('ship-gate','--no-ci',ok=False,mode='move-base',selected=moved).stderr
    change_pr(**good)
    assert 'PR merge base changed' in loop('ship-gate','--no-ci',ok=False,mode='move-base-in-ci',selected=moved).stderr
    change_pr(**good)
    legacy_review = repo/'.loop/legacy-review.json'
    legacy_review.write_text('{"status":"pass","reviewer":"human","summary":"legacy review"}')
    legacy_state = json.loads(state.read_text())
    legacy_state['evidence_review']['file'] = str(legacy_review)
    legacy_state['evidence_review']['sha'] = run('git','hash-object','--no-filters','--',str(legacy_review)).stdout.strip()
    state.write_text(json.dumps(legacy_state))
    assert 'code review does not pass' in loop('ship-gate','--no-ci',ok=False).stderr
    review()
    loop('ship-gate','--no-ci')
    loop('prove-fail')
    assert 'did not cover the current deliberate breaks' in loop('ship-gate','--no-ci',ok=False).stderr
    review()
    loop('ship-gate','--no-ci')
    review_file = Path(recorded_state()['evidence_review']['file'])
    review_file.write_text(review_file.read_text() + chr(10))
    assert 'commit evidence differ' in loop('where',ok=False).stdout
    review()
    data = load()
    data['checks'] = [{'name':'integration','bucket':'pass'}]
    write(data)
    assert 'with a link' in loop('ship-gate','--required-check','integration',ok=False).stderr
    data['checks'] = [{'name':'integration','bucket':'pass','link':'https://ci.example.invalid/runs/1'}]
    write(data)
    loop('ship-gate','--required-check','integration')
    assert json.loads(state.read_text())['shipPass']['ci'] == [
        {'name':'integration','link':'https://ci.example.invalid/runs/1','workflow':None}]
    assert '[`integration`](https://ci.example.invalid/runs/1)' in load()['comments']['8'][0]['body']
    assert 'next: report that the PR is ready' in loop('where').stdout
    assert 'set ci.requiredChecks' in loop('ship-gate',ok=False).stderr
    config = json.loads(config_path.read_text())
    config_path.write_text(json.dumps({**config, 'ci':{'requiredChecks':['integration']}}))
    loop('ship-gate')
    assert recorded_state()['shipPass']['requiredChecks'] == ['integration']
    config_path.write_text(json.dumps(config))
    assert 'ready at' in loop('where').stdout
    change_pr(reviewDecision='CHANGES_REQUESTED')
    assert 'live checks or commit evidence differ' in loop('where',ok=False).stdout
    change_pr(**good)
    data = load()
    data['checks'] = [{'name':'integration','bucket':'fail'}]
    write(data)
    assert 'live checks or commit evidence differ' in loop('where',ok=False).stdout
    for _ in range(2):
        assert 'Rerun the failed job once' in loop('ship-gate','--required-check','integration',ok=False).stderr
    assert recorded_state()['failures'] == {'CI':[head]}
    stopped = recorded_state()
    stopped['failures']['CI'].append(base)
    state.write_text(json.dumps(stopped))
    assert 'CI failed on 2 commits' in loop('ship-gate','--required-check','integration',ok=False).stderr
    print('PASS readiness needs pinned evidence, live reviews, CI, and GitHub merge policy')

    loop('allow-retry','--note','CI is fixed')
    data = load()
    data['checks'] = [{'name':'integration','bucket':'pass','link':'https://ci.example.invalid/runs/1'}]
    write(data)
    loop('ship-gate','--required-check','integration')
    print('PASS two failed CI commits stop the run until the user allows more attempts')

    for path, text, message in (
            ('.github/workflows/ci.yml', 'on: push\n',
             'needs human: verification infrastructure changed: .github/workflows/ci.yml'),
            ('tests/report_test.py', '@pytest.mark.skip\ndef test_report():\n    pass\n',
             'undeclared test change: tests/report_test.py adds a skip or focus marker')):
        target = repo/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        change_pr(**dict(good, headRefOid=commit('guarded change', path), baseRefOid=head))
        result = loop('ship-gate','--no-ci',ok=False).stderr
        assert message in result and 'verification guard blocked' in result, result
        run('git','reset','-q','--hard',head)
        change_pr(**good)
    print('PASS the ship gate blocks verification infrastructure and undeclared test changes')

    shallow_repo = root/'shallow-history'
    shallow_repo.mkdir()
    run('git','init','-q',working=shallow_repo)
    tree = run('git','write-tree',working=shallow_repo).stdout.strip()
    def commit_tree(label, *parents):
        parent_args = [arg for parent in parents for arg in ('-p', parent)]
        return run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture',
                   'commit-tree',tree,*parent_args,'-m',label,working=shallow_repo).stdout.strip()
    root_commit = commit_tree('root')
    true_base = commit_tree('true base',root_commit)
    shallow_parent = commit_tree('hidden parent',true_base)
    visible_parent = commit_tree('visible parent',root_commit)
    merge_head = commit_tree('merge',shallow_parent,visible_parent)
    advanced_base = commit_tree('advanced base',true_base)
    assert run('git','merge-base',merge_head,advanced_base,working=shallow_repo).stdout.strip() == true_base
    (shallow_repo/'.git/shallow').write_text(shallow_parent + '\n')
    assert run('git','merge-base',merge_head,advanced_base,working=shallow_repo).stdout.strip() == root_commit
    common = entry.parent/'lib/common.sh'
    shallow_result = run('bash','-c','source "$1"; pr_merge_base "$2" "$3"','loop-test',
                         str(common),merge_head,json.dumps({'baseRefOid':advanced_base}),
                         working=shallow_repo,ok=False)
    assert 'shallow' in shallow_result.stderr
    (shallow_repo/'.git/shallow').unlink()
    run('git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture',
        'replace','--graft',merge_head,advanced_base,working=shallow_repo)
    assert run('git','merge-base',merge_head,advanced_base,working=shallow_repo).stdout.strip() == advanced_base
    altered = run('bash','-c','source "$1"; pr_merge_base "$2" "$3"','loop-test',
                  str(common),merge_head,json.dumps({'baseRefOid':advanced_base}),
                  working=shallow_repo,ok=False)
    assert 'replacement' in altered.stderr
    run('git','replace','-d',merge_head,working=shallow_repo)
    grafts = shallow_repo/'.git/info/grafts'
    grafts.write_text(f'{merge_head} {advanced_base}\n')
    altered = run('bash','-c','source "$1"; pr_merge_base "$2" "$3"','loop-test',
                  str(common),merge_head,json.dumps({'baseRefOid':advanced_base}),
                  working=shallow_repo,ok=False)
    assert 'graft' in altered.stderr
    print('PASS shallow, replacement and graft histories cannot supply a misleading merge base')

    guard_repo = root/'guard'
    (guard_repo/'.circleci').mkdir(parents=True)
    run('git','init','-q',working=guard_repo)
    guarded = {'app.go':'package app\n',
               'app_test.go':'package app\nfunc TestA(t *testing.T) {}\nfunc TestB(t *testing.T) {}\n',
               'old_test.go':'package app\n', '.circleci/config.yml':'jobs: {}\n'}
    for name, text in guarded.items():
        (guard_repo/name).write_text(text)
    guard_base = commit('base', *guarded, working=guard_repo)
    (guard_repo/'app_test.go').write_text('package app\nfunc TestA(t *testing.T) {}\n')
    (guard_repo/'old_test.go').unlink()
    (guard_repo/'.circleci/config.yml').write_text('jobs: {none: {}}\n')
    guard_head = commit('change', 'app_test.go', 'old_test.go', '.circleci/config.yml', working=guard_repo)
    guard_spec = root/'guard-spec.md'
    def helper(command, *args, ok=True, working=guard_repo):
        return run(sys.executable, str(entry.parent/'lib/verify.py'), command, '--spec', str(guard_spec),
                   *args, working=working, ok=ok).stderr
    def guard(ok):
        return helper('guard', '--base', guard_base, '--head', guard_head, ok=ok)
    guard_spec.write_text(design_spec('Guard.'))
    result = guard(False)
    assert 'verification infrastructure changed: .circleci/config.yml' in result, result
    assert 'app_test.go removes 1 test definition(s)' in result and 'old_test.go deletes a test file' in result
    run('git','checkout',guard_base,'--','.circleci/config.yml',working=guard_repo)
    guard_head = commit('restore the CI config', '.circleci/config.yml', working=guard_repo)
    guard_spec.write_text(design_spec('Guard.') + '  - **Test changes** `app_test.go`, `old_test.go` The old checks moved.\n')
    assert 'declared test change: old_test.go' in guard(True)
    (guard_repo/'billing').mkdir()
    (guard_repo/'billing/mise.toml').write_text(tasks(test_unit='true'))
    guard_head = commit('change the tasks', 'billing/mise.toml', working=guard_repo)
    assert 'infrastructure changed: billing/mise.toml' in guard(False)
    print('PASS the guard flags protected paths and lost tests unless the approved plan declares them')

    modules = root/'modules'
    files = {'billing/mise.toml': '[_.suites]\nresilience = "test/faults"\n' +
                                  tasks(test_unit='true', test_resilience='true', test_contract='true'),
             'search/mise.toml': tasks(test_unit='true'),
             'search/tools/mise.toml': '[tools]\nnode = "24"\n',
             'search/tools/gen_test.py': 'def test_generates_an_index():\n    pass\n',
             'billing/test/faults/StoreTests.kt': 'fun `store recovers`() {}\n',
             'billing/test/contract/api.http': '# lists prices\n',
             'billing/src/PriceTests.cs': 'public void Price_IsRounded() {}\n',
             'search/index_test.py': 'def test_index_is_sorted():\n    pass\n'}
    for name, text in files.items():
        (modules/name).parent.mkdir(parents=True, exist_ok=True)
        (modules/name).write_text(text)
    run('git','init','-q',working=modules)
    modules_base = commit('modules', *files, working=modules)
    def plan_for(suite, test):
        guard_spec.write_text(design_spec('Modules.').replace('**Suite** integration', f'**Suite** {suite}')
                              .replace('`export returns a report`', test))
    def named_tests(ok=True, revision=modules_base):
        return helper('tests','--base',modules_base,'--head',revision,ok=ok,working=modules)
    for suite, test in (('billing/resilience','`` `store recovers` ``'), ('billing/unit','`Price_IsRounded`'),
                        ('billing/contract','`lists prices`'), ('search/unit','`test_generates_an_index`'),
                        ('search/unit','`test_index_is_sorted`'), ('search/unit','None, because a person checks it')):
        plan_for(suite, test)
        named_tests()
    for suite, test, message in (('billing/unit','`store recovers`','store recovers is not in the billing/unit suite'),
                                 ('search/unit','`Price_IsRounded`','is not in the search/unit suite'),
                                 ('search/unit','`test_index`','test_index is not in the search/unit suite'),
                                 ('unit','`Price_IsRounded`','name the module too, such as billing/unit'),
                                 ('search/resilience','`x`','suite search/resilience has no task test:resilience in search/mise.toml')):
        plan_for(suite, test)
        assert message in named_tests(False), message
    plan_for('search/resilience','`x`')
    helper('suites',working=modules)
    plan_for('search/smoke','`x`')
    assert 'or use unit, contract' in helper('suites',ok=False,working=modules)
    plan_for('missing/unit','`x`')
    assert 'missing/mise.toml' in helper('suites',ok=False,working=modules)
    plan_for('search/unit','`test_index_is_sorted`')
    slow_tests = {'search/wait_test.go':'time.Sleep(time.Second)\n', 'search/test_wait.py':'time.sleep(1)\n',
                  'search/WaitTests.cs':'await Task.Delay(100);\n', 'search/WaitTest.kt':'Thread.sleep(100)\n',
                  'search/wait.test.ts':'await new Promise((resolve) => setTimeout(resolve, 100));\n'}
    fake_clock = {'search/clock_test.go':'synctest.Test(t, func(t *testing.T) {\ntime.Sleep(time.Second)\n})\n'}
    for name, text in {**slow_tests, **fake_clock}.items():
        (modules/name).write_text(text)
    modules_head = commit('sleeps', *slow_tests, *fake_clock, working=modules)
    result = named_tests(False, modules_head)
    assert all(f'{name} adds a real sleep' in result for name in slow_tests) and 'clock_test.go' not in result, result
    for text, message in (('[tasks', 'is not valid TOML'),
                          ('[_.suites]\nunit = ""\n' + tasks(test_unit='true'), 'must map a suite name to its folder'),
                          ('[_.suites]\nresilience = "faults"\n', 'there is no task test:resilience'),
                          (tasks(test_unit='true') + 'sources = ["**"]\n', 'remove sources from the task test:unit'),
                          (tasks(test='true') + 'sources = ["**"]\n', 'remove sources from the task test;')):
        (modules/'search/mise.toml').write_text(text)
        broken = commit('bad tasks','search/mise.toml',working=modules)
        assert message in named_tests(False, broken), message
    print('PASS each module has its own suites, and a named test must be in its suite')

    nested = repo / 'nested'
    nested.mkdir()
    run('git','init','-qb','main',working=nested)
    assert 'no worktree-local' in loop('where',ok=False,working=nested).stderr
    run('git','switch','-qc','feat/run')
    loop('start')
    path_one = loop('state-path').stdout.strip()
    approve(repo)
    run('git','switch','-qc','feat__run')
    loop('start')
    path_two = loop('state-path').stdout.strip()
    assert path_one != path_two
    run('git','branch','-D','feat/run')
    run('git','switch','-qc','feat/run')
    assert 'No active loop run' in loop('where').stdout
    assert loop('start').stdout.strip() != Path(path_one).stem
    print('PASS nested repositories and recreated branches cannot reuse approvals')

    scope_file.write_text('{"jira":{"epic":"ENG-17"},"subissues":[]}')
    run('git','switch','-qc','draft/another')
    loop('start')
    before = event_count('github-create')
    with ThreadPoolExecutor(max_workers=2) as pool:
        numbers = list(pool.map(lambda _:push('Another report').stdout.strip(), range(2)))
    assert numbers[0] == numbers[1] and event_count('github-create') == before + 1
    print('PASS two genuinely concurrent first drafts produce one issue')

    run('git','switch','-qc','draft/unconfirmed')
    push('Unconfirmed report',ok=False,mode='reject-before-create')
    before = event_count('github-create')
    blocked = push('Unconfirmed report',ok=False).stderr
    import re
    match = re.search(r'create ([a-z0-9]+) is unresolved',blocked)
    assert match is not None, blocked
    ident = match.group(1)
    assert event_count('github-create') == before
    loop('sync','clear-unconfirmed','--operation',ident)
    push('Unconfirmed report')
    assert event_count('github-create') == before + 1
    print('PASS an unresolved create requires reconciliation before another request')

    run('git','switch','-qc','draft/adopt')
    data = load()
    data['github']['500'] = {'number':500,'node_id':'500','title':'Adopt report','body':'Existing\r\ncontent','labels':[],'state':'open'}
    data['github']['900'] = {'number':900,'node_id':'900','title':'Use existing','body':'Existing child','labels':[],'state':'open'}
    write(data)
    loop('draft','pull','--gh','500','--body-file','.loop/adopted.md')
    assert (repo/'.loop/adopted.md').read_bytes() == b'Existing\ncontent\n'
    config_path.write_text(json.dumps(optional))
    scope_file.write_text('{"jira":null,"subissues":["Use existing"]}')
    spec_file.write_bytes(design_spec('Approved replacement spec.','`docs/report.md`').replace('\n','\r\n').encode())
    tickets = event_count('jira-create')
    approve(repo,'Adopt report')
    data = load()
    data['children']['500'] = ['900']
    write(data)
    assert 'not the result of the approved child create' in loop('publish',ok=False).stderr
    scope_file.write_text('{"jira":null,"subissues":[{"title":"Use existing","issue":900}]}')
    loop(*approval)
    assert loop('publish').stdout.strip() == '500-adopt-report'
    assert event_count('jira-create') == tickets and 'loop-operation' not in load()['github']['500']['body']
    assert 'jira: none' in loop('where').stdout
    change_pr(number=9,state='OPEN',title='feat: adopt the report',headRefName='500-adopt-report',headRefOid=head,
              baseRefOid=base,closingIssuesReferences=[{'number':500,'url':'https://github.com/org/test/issues/500'}])
    open_pr = ('open-pr','--title','feat: adopt the report','--body-file','.loop/pr.md','--base','main')
    assert 'set gh.base' in loop('review',ok=False).stderr
    # GitHub does not link an issue to a PR for another branch, so the PR only refers to it.
    result = loop(*open_pr[:-1],'develop',ok=False,mode='lose-pr').stderr
    assert 'only from its default branch' in result, result
    assert load()['created']['500-adopt-report']['body'].endswith('\nRefs #500\n')
    created = event_count('pr-create')
    assert 'run loop open-pr again' in loop(*open_pr,ok=False,mode='lose-pr').stderr
    assert loop(*open_pr).stdout.strip() == '#9' and event_count('pr-create') == created + 1
    pull = load()['created']['500-adopt-report']
    assert pull['title'] == 'feat: adopt the report' and pull['body'].endswith('\nCloses #500\n')
    # One command runs the missing checks and finds the merge base of the bound PR.
    shutil.rmtree(nested)
    assert 'did not update the docs that the plan lists: docs/report.md' in loop('review',ok=False).stderr
    (repo/'docs').mkdir()
    (repo/'docs/report.md').write_text('The exporter retries after a timeout.\n')
    commit('docs','docs/report.md')
    request = Path(loop('review').stdout.strip())
    assert '+++ b/feature.txt' in (request.parent/'change.diff').read_text()
    assert 'next: run loop review' in loop('where').stdout
    spec_file.write_text(design_spec('A new plan.'))
    assert 'plan: STALE' in loop('where',ok=False).stdout
    assert 'no passing design review' in loop(*approval,ok=False).stderr
    config_path.write_text(saved_config)
    print('PASS an adopted issue keeps its identity, and loop open-pr and loop review find their own inputs')

    draft = root / 'draft.md'
    fence = chr(96) * 3
    template = f"""## Product spec
Operators need to export their reports.
### Functional requirements
- Export reports as CSV.
### Non-functional requirements
- A failed export creates no file.
## Behaviour criteria
- [ ] BC-1: Given an empty report, when the operator exports it,
  then the app shows an error and creates no file.
## Technical spec
### Decisions
No decisions. The route reuses the existing exporter.
### Architecture decision
| Seam added | Report export service |
| Composes by | The exporter wraps the existing file store |
| Call sites touched | One route invokes the exporter |
| Invariant and owner | One file per request, owned by the exporter |
| Input validation | The service validates the report ID |
| Rejected | A new generic repository, because it has one caller |
| Fits because | Existing exports use the same file store |
| Costs | The export depends on the store contract |
### Data models
No changes.
### Interfaces
No changes.
### Folder structure
{fence}text
export.go MOD
{fence}
### Workflows
{fence}mermaid
sequenceDiagram
    Operator->>Exporter: Export report
{fence}
## Plan
- [ ] Update export handling.
  - **Verify** Run the integration test.
  - **Run** `mise run test:integration`
  - **Covers** BC-1
  - **Suite** integration
  - **Test** `TestEmptyReportCreatesNoFile`
  - **Expected** Empty reports create no file.
  - **Docs** `docs/export.md`
"""
    draft.write_text(template)
    analyze = ('analyze','--body-file',str(draft),'--require-plan-evidence','--json')
    assert not json.loads(loop(*analyze).stdout)['findings']
    for command in ('STRESS_RUNS=5 mise run stress', 'mise run //billing:test:unit', 'mise -C billing run test:unit -- -run TestX'):
        draft.write_text(template.replace('mise run test:integration', command))
        assert not json.loads(loop(*analyze).stdout)['findings'], command
    for broken, message in ((template.replace('BC-1: Given', 'Given'), 'needs an ID'),
                            (template.replace(' The route reuses the existing exporter.', ''), 'No decisions. and the reason'),
                            (template.replace('**Covers** BC-1', '**Covers** BC-9'), 'unknown criterion BC-9'),
                            (template.replace('  - **Run** `mise run test:integration`\n', ''), 'Covers needs a Run command'),
                            (template.replace('`mise run test:integration`', 'mise run test:integration'), 'in backticks'),
                            (template.replace('  - **Run** `mise run test:integration`\n',
                                              '  <!-- - **Run** `mise run test:integration` -->\n'), 'Covers needs a Run command')):
        draft.write_text(broken)
        findings = json.loads(loop(*analyze,ok=False).stdout)['findings']
        assert any(message in item['message'] for item in findings), (message, findings)

    legacy_architecture = template.split('### Architecture decision\n', 1)[1].split('### Data models\n', 1)[0]
    prose_architecture = f'''#### How a request flows
The route sends the request to the existing exporter.
For example, an operator requests a CSV file.
#### How errors are handled
The exporter checks its inputs before writing.
For example, an empty report returns an error.
#### Where the output goes
The file store saves the rendered CSV.
{fence}python
store.write("report.csv", data)
{fence}
'''
    prose_template = template.replace(legacy_architecture, prose_architecture, 1)
    draft.write_text(prose_template)
    assert not json.loads(loop(*analyze).stdout)['findings']
    for example in ('Example:', 'Examples:', 'e.g.,'):
        draft.write_text(prose_template.replace('For example,', example, 1))
        assert not json.loads(loop(*analyze).stdout)['findings']
    heading_example = prose_template.replace('#### How a request flows', '#### Example: How a request flows')
    draft.write_text(heading_example.replace('For example, an operator requests a CSV file.',
                                             'An operator requests a CSV file.'))
    assert not json.loads(loop(*analyze).stdout)['findings']

    draft.write_text(prose_template.replace('For example, an empty report returns an error.\n', ''))
    findings = json.loads(loop(*analyze,ok=False).stdout)['findings']
    assert any(item['check'] == 'architecture' and 'How errors are handled' in item['message']
               for item in findings)
    draft.write_text(prose_template.replace('The file store saves the rendered CSV.\n', ''))
    findings = json.loads(loop(*analyze,ok=False).stdout)['findings']
    assert any(item['check'] == 'architecture' and 'Where the output goes' in item['message']
               and 'explanation' in item['message'] for item in findings)

    short_prose = 'The exporter uses the existing store. For example, it writes a CSV file.\n'
    draft.write_text(template.replace(legacy_architecture, short_prose, 1))
    assert not json.loads(loop(*analyze).stdout)['findings']
    draft.write_text(template.replace(legacy_architecture, 'The exporter uses the existing store.\n', 1))
    assert any(item['check'] == 'architecture' for item in json.loads(loop(*analyze,ok=False).stdout)['findings'])
    print('PASS the analyzer accepts prose examples and retains the legacy table')

    malformed = (template.replace('Operators need to export their reports.', '')
                 .replace('- Export reports as CSV.', '')
                 .replace('- A failed export creates no file.', '')
                 .replace('| Seam added | Report export service |', '')
                 .replace('| Invariant and owner | One file per request, owned by the exporter |', '')
                 .replace('| Input validation | The service validates the report ID |', '')
                 .replace('| Rejected | A new generic repository, because it has one caller |', '')
                 .replace('  then the app shows an error and creates no file.', '')
                 .replace('sequenceDiagram', 'sequenceDiagram is not a valid opening'))
    draft.write_text(malformed)
    findings = json.loads(loop(*analyze,ok=False).stdout)['findings']
    assert {'product','architecture','behaviours','workflows'} <= {item['check'] for item in findings}
    print('PASS the analyzer catches missing fields, incomplete criteria, and malformed diagram structure')

    setup_repo = root/'setup-repo'
    setup_repo.mkdir()
    run('git','init','-q',working=setup_repo)
    setup = subprocess.run([str(entry),'setup'],cwd=setup_repo,env=env,input='org/test\ndevelop\n\nENG\nn\nmake test ARGS="-v"\n',
                           text=True,capture_output=True,timeout=25)
    assert setup.returncode == 0, setup.stderr
    setup_config = json.loads((setup_repo/'.loop/config.json').read_text())
    assert setup_config['jira'] == {'site':'trusted.example.invalid','project':'ENG','required':False}
    assert setup_config['gh'] == {'repo':'org/test','base':'develop'}
    assert (setup_repo/'.gitignore').read_text().find('.loop/') >= 0
    created = setup_repo/'mise.toml'
    assert tomllib.loads(created.read_text())['tasks']['test:unit']['run'] == 'make test ARGS="-v"'
    plain = subprocess.run([str(entry),'setup'],cwd=setup_repo,env=env,input='org/test\n\nn\n',
                           text=True,capture_output=True,timeout=25)
    assert plain.returncode == 0, plain.stderr
    assert json.loads((setup_repo/'.loop/config.json').read_text()) == {'gh':{'repo':'org/test','base':'main'}}
    assert 'make test' in created.read_text(), 'setup must keep an existing mise.toml'
    created.unlink()
    bare = subprocess.run([str(entry),'setup'],cwd=setup_repo,env=env,input='org/test\n\nn\n',
                          text=True,capture_output=True,timeout=25)
    assert bare.returncode == 0 and 'no mise.toml' in bare.stderr and not created.exists()
    rejected_repo = root/'rejected-setup'
    rejected_repo.mkdir()
    run('git','init','-q',working=rejected_repo)
    rejected = subprocess.run([str(entry),'setup','--site','other.example.invalid'],cwd=rejected_repo,
                              env=env,input='org/test\n\n\n',text=True,capture_output=True,timeout=25)
    assert rejected.returncode != 0 and not (rejected_repo/'.loop/config.json').exists()
    print('PASS setup uses MCP site discovery without Jira credentials')
