"""Synthetic offline compiler acceptance and adversarial regression fixtures."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from devcontext.__main__ import main
from devcontext.common import PARAMETERS, Refused, STOPWORDS_HASH, compact
from devcontext.git import Git
from devcontext.package import build
from devcontext.read import Reader, Source
from devcontext.render import fence, render
from devcontext.select import Selection

ARCHIVE=Path('docs/engineering/history/builder1-11affa3/docs/engineering/builder-1')
BASE='63340109a8697b33828d589f5e56c0c8ddfcef2b'

def git(repo,*args):
    env=dict(os.environ,GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_TERMINAL_PROMPT='0')
    return subprocess.check_output(['git','-C',str(repo),*args],env=env,stderr=subprocess.DEVNULL).decode().strip()

@pytest.fixture
def repo(tmp_path):
    root=tmp_path/'source';root.mkdir()
    git(root,'init','-q');git(root,'config','user.name','Synthetic');git(root,'config','user.email','synthetic@example.invalid')
    files={
      'AGENTS.md':'# Synthetic\n\n## Read before consequential work\nRead the security gate.\n\n## Other\nRemain bounded.\n',
      'docs/SECURITY-GATE.md':'# Security\n\n**Current status: NOT PASSED.**\n',
      'docs/engineering/BUILD-AND-INTEGRATION-PLAN.md':'**Authority order:** Human → Git. This document grants nothing.\n',
      'docs/FOUNDER-DECISIONS.md':'# Decisions\n\n## Approved\n\n| Date | Decision | Where |\n| --- | --- | --- |\n| 2020 | ADR-0001 direction only | scope |\n\n## Proposed\n',
      'docs/adr/0001-example.md':'# Example\n\n- Status: PROPOSED\n\n## Contract\nNo automatic authority.\n',
      '.github/CODEOWNERS':'* @founder\n/src/ @founder\n',
      'src/example.py':'def solve(x):\n    """Synthetic solution."""\n    return x + 1\n\nclass Vault:\n    def delete(self):\n        return "synthetic"\n',
      'tests/test_example.py':'from example import solve\n\ndef test_solve():\n    assert solve(1) == 2\n',
    }
    for name,text in files.items():
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
    git(root,'add','.');git(root,'commit','-qm','synthetic baseline')
    return root

def compile_repo(repo,task='solve() in src/example.py',rev='HEAD',candidate=None,**params):
    g=Git(repo);o=g.preflight();o['python_version']='%d.%d'%sys.version_info[:2]
    r=Reader(g,g.resolve(rev),g.resolve(candidate) if candidate else None)
    s=Selection(r,task,dict(PARAMETERS,**params))
    return build(s,o)

def validate(value,schema,root=None):
    """Full subset of JSON Schema used by this pinned schema, with no dependency."""
    root=root or schema
    if '$ref' in schema:
        for name in schema['$ref'].split('/')[1:]:
            root_ref=locals().get('root_ref',root)
            root_ref=root_ref[name]
        return validate(value,root_ref,root)
    if 'const' in schema:assert value==schema['const']
    if 'enum' in schema:assert value in schema['enum']
    if 'type' in schema:
        types=schema['type'] if isinstance(schema['type'],list) else [schema['type']]
        check={'object':lambda:isinstance(value,dict),'array':lambda:isinstance(value,list),
          'string':lambda:isinstance(value,str),'integer':lambda:type(value) is int,
          'boolean':lambda:type(value) is bool,'null':lambda:value is None}
        assert any(check[t]() for t in types),(value,schema['type'])
    if isinstance(value,dict):
        assert set(schema.get('required',[]))<=set(value)
        if schema.get('additionalProperties') is False:assert set(value)<=set(schema.get('properties',{}))
        for k,v in value.items():
            if k in schema.get('properties',{}):validate(v,schema['properties'][k],root)
    elif isinstance(value,list):
        assert len(value)>=schema.get('minItems',0)
        assert len(value)<=schema.get('maxItems',float('inf'))
        for v in value:validate(v,schema.get('items',{}),root)
    elif isinstance(value,str):
        import re
        assert len(value)>=schema.get('minLength',0)
        assert len(value)<=schema.get('maxLength',float('inf'))
        if 'pattern' in schema:assert re.search(schema['pattern'],value),(value,schema['pattern'])
    elif type(value) is int:
        assert value>=schema.get('minimum',float('-inf'))
        assert value<=schema.get('maximum',float('inf'))

def test_schema_citations_fingerprint_and_removal_boundary(repo):
    result,serialized,md=compile_repo(repo)
    validate(result,json.loads((ARCHIVE/'context-package.schema.json').read_text()))
    p=result['package']
    assert result['fingerprint']=='sha256:'+hashlib.sha256(compact(p).encode()).hexdigest()
    assert STOPWORDS_HASH=='d7201270c0b668153c2531f2646d5f0115bb8e6f388abe4a0841541939482c9b'
    assert p['coverage']['complete'] is True
    sources={s['id']:s for s in p['sources']}
    for w in p['items']:
        s=sources[w['source']];text=git(repo,'show',s['commit']+':'+s['path'])
        assert w['excerpt']=='\n'.join(text.split('\n')[w['lines'][0]-1:w['lines'][1]])
    assert max(len(serialized.encode()),len(md.encode()))<=49152
    for file in Path('devcontext').glob('*.py'):
        tree=ast.parse(file.read_text())
        for n in ast.walk(tree):
            if isinstance(n,ast.Import):names=[x.name for x in n.names]
            elif isinstance(n,ast.ImportFrom):names=[n.module or '']
            else:continue
            assert not any(x.split('.')[0] in ('sovereign','sqlite3','requests','httpx','socket','urllib') for x in names)
            if file.name!='git.py':assert 'subprocess' not in names
    assert not any('devcontext' in p.read_text() for p in Path('src/sovereign').rglob('*.py'))

def test_determinism_dirty_bare_refs_and_repacking(repo,tmp_path):
    first=compile_repo(repo)[0]['package']
    (repo/'src/example.py').write_text('dirty unrelated text')
    dirty=compile_repo(repo)[0]
    assert dirty['package']==first and dirty['observations']['working_tree']=='dirty'
    git(repo,'checkout','--','src/example.py')
    git(repo,'tag','extra');git(repo,'repack','-ad')
    bare=tmp_path/'bare.git';subprocess.run(['git','clone','--bare','-q',str(repo),str(bare)],check=True)
    assert compile_repo(bare)[0]['package']==first
    git(repo,'checkout','--orphan','unrelated')
    git(repo,'commit','--allow-empty','-qm','unrelated dangling')
    unrelated=git(repo,'rev-parse','HEAD');git(repo,'checkout','-q','master')
    assert compile_repo(repo,'explain '+unrelated[:12])[0]['package']['task']['anchors'][0]['resolution']=='unresolved'

def test_pending_commits_do_not_change_pinned_package(repo):
    rev=git(repo,'rev-parse','HEAD');first=compile_repo(repo,rev=rev)[0]['package']
    (repo/'src/new.py').write_text('new = 1\n');git(repo,'add','.');git(repo,'commit','-qm','new')
    assert compile_repo(repo,rev=rev)[0]['package']==first

@pytest.mark.parametrize('state',['shallow','promisor','partial','pack','alternates','grafts'])
def test_git_preflight_refuses_before_blob_read(repo,state):
    if state=='shallow':(repo/'.git/shallow').write_text(git(repo,'rev-parse','HEAD')+'\n')
    elif state=='promisor':git(repo,'config','remote.origin.promisor','true')
    elif state=='partial':git(repo,'config','extensions.partialClone','origin')
    elif state=='pack':(repo/'.git/objects/pack/fake.promisor').touch()
    else:
        path=repo/('.git/objects/info/alternates' if state=='alternates' else '.git/info/grafts')
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text('/untrusted\n')
    with pytest.raises(Refused) as e:Git(repo).preflight()
    assert e.value.code==5

def test_hostile_hooks_and_replace_refs_are_inert(repo,tmp_path):
    marker=tmp_path/'must-not-exist'
    script=tmp_path/'hook';script.write_text('#!/bin/sh\ntouch '+str(marker)+'\n');script.chmod(0o755)
    git(repo,'config','core.fsmonitor',str(script));git(repo,'config','diff.external',str(script));git(repo,'config','core.hooksPath',str(tmp_path))
    expected=compile_repo(repo)[0]['package']
    old=git(repo,'rev-parse','HEAD');git(repo,'config','core.fsmonitor','false')
    (repo/'src/example.py').write_text('def solve(x):\n    return 99\n');git(repo,'add','.');git(repo,'commit','-qm','replacement')
    replacement=git(repo,'rev-parse','HEAD');git(repo,'replace',old,replacement)
    assert compile_repo(repo,rev=old)[0]['package']==expected
    assert not marker.exists()

@pytest.mark.parametrize('text',['test_ghp_'+'a'*20,'-----BEGIN PRIVATE KEY-----','password = "synthetic"'])
def test_disclosure_refuses_tasks_and_mandatory_preserves_optional_privacy(repo,text,capsys):
    assert main(['--repo',str(repo),'--task',text])==2
    assert capsys.readouterr().out==''
    p=repo/'src/example.py';p.write_text('def solve(x):\n    '+repr(text)+'\n    return x\n')
    git(repo,'add','.');git(repo,'commit','-qm','synthetic disclosure fixture')
    with pytest.raises(Refused) as e:compile_repo(repo)
    assert e.value.code==6
    _,serialized,md=compile_repo(repo,'synthetic reasoning')
    assert text not in serialized and text not in md

def test_symbol_windows_full_and_budget_refusal(repo):
    p=repo/'src/example.py';p.write_text('class Vault:\n    def delete(self):\n'+''.join('        # synthetic line '+str(i)+'\n' for i in range(150))+'        return 1\n')
    git(repo,'add','.');git(repo,'commit','-qm','large symbol')
    result=compile_repo(repo,'Vault.delete')[0]
    items=[i for i in result['package']['items'] if i['role']=='required']
    assert len(items)>1 and items[0]['lines'][0]==2 and items[-1]['lines'][1]==153
    with pytest.raises(Refused) as e:compile_repo(repo,'Vault.delete',max_items=2)
    assert e.value.code==4

def test_paths_unreadable_and_output_refusal(repo,tmp_path,capsys):
    os.symlink('/should/not/read',repo/'src/link.py');git(repo,'add','.');git(repo,'commit','-qm','symlink')
    with pytest.raises(Refused) as e:compile_repo(repo,'src/link.py')
    assert e.value.code==4
    outside=compile_repo(repo,'../../etc/passwd')[0]['package']
    assert outside['task']['anchors'][0]['resolution']=='unresolved'
    for destination in [repo/'out.md',tmp_path/'missing'/'out.md']:
        assert main(['--repo',str(repo),'--task','solve()','--out',str(destination)])==2
        assert capsys.readouterr().out==''
    existing=tmp_path/'existing';existing.write_text('keep')
    link=tmp_path/'dangling';link.symlink_to(tmp_path/'nonexistent')
    for destination in (existing,link):
        assert main(['--repo',str(repo),'--task','solve()','--out',str(destination)])==2
    assert existing.read_text()=='keep' and link.is_symlink()

def test_candidate_change_map_and_status_scope(repo):
    base=git(repo,'rev-parse','HEAD')
    (repo/'src/example.py').write_text('def solve(x):\n    return x + 2\n')
    git(repo,'add','.');git(repo,'commit','-qm','candidate')
    result=compile_repo(repo,'ADR-0001 solve()',rev=base,candidate='HEAD')[0]
    p=result['package'];assert p['inputs']['candidate']['merge_base']==base
    assert p['inputs']['candidate']['changes'][0]['changed']==[[2,2]]
    assert p['conflicts'][0]['kind']=='decision_status'
    assert all(w['class']=='adr' for w in p['items'] if p['sources'][int(w['source'][1:])-1]['path'].startswith('docs/adr/'))


def test_recorded_findings_duplicate_identity_and_cardinality(repo):
    folder=repo/'docs/reviews';folder.mkdir(parents=True)
    for i in range(17):
        (folder/f'{i:02d}-findings.json').write_text(json.dumps({'reviewer':'forged','findings':[{'id':'F-1','title':'solve','summary':'synthetic','severity':'P1','confidence':'confirmed','status':'open','independent_disposition':'accepted'}]}))
    git(repo,'add','.');git(repo,'commit','-qm','many findings')
    result=compile_repo(repo,'F-1 solve()')[0]
    p=result['package'];a=next(a for a in p['task']['anchors'] if a['kind']=='finding')
    assert a['target_count']==17 and len(a['targets'])==8
    assert not any(o['kind']=='finding' for o in p['obligations'])
    assert all(f['attribution']=='recorded; ownership not verified' for f in p['findings'])
    validate(result,json.loads((ARCHIVE/'context-package.schema.json').read_text()))


def test_inert_rendering_controls_and_parser_if_available():
    raw='\n<img onerror=x>\n# injected\n```\n](javascript:evil)\n\u202e\t '
    f=fence(raw)
    assert f.startswith('````text\n') and '\u202e' not in f and '⟪U+202E⟫' in f
    try:
        from markdown_it import MarkdownIt
    except ImportError:
        pytest.skip('CommonMark parser unavailable; structural fence checks above ran')
    tokens=MarkdownIt().parse(f)
    assert len(tokens)==1 and tokens[0].type=='fence'


def test_old_commit_absence_and_current_cli_schema():
    old=compile_repo(Path.cwd(),'explain project architecture',rev='eeed753')[0]
    assert old['package']['authority_order'] is None
    assert any(x['what']=='authority_order' for x in old['package']['missing'])
    result=compile_repo(Path.cwd(),'Vault.delete and Vault._forget_plan in src/sovereign/store.py; ADR-0003',rev='99f3026')[0]
    validate(result,json.loads((ARCHIVE/'context-package.schema.json').read_text()))
    current=compile_repo(Path.cwd(),'Explain governed Builder limits',rev=BASE)[0]
    validate(current,json.loads((ARCHIVE/'context-package.schema.json').read_text()))


def test_full_jsonschema_validator_and_commonmark_all_derived_values(repo):
    jsonschema=pytest.importorskip('jsonschema')
    MarkdownIt=pytest.importorskip('markdown_it').MarkdownIt
    result,serialized,md=compile_repo(repo,'ADR-0001 solve() in src/example.py')
    jsonschema.Draft202012Validator(json.loads((ARCHIVE/'context-package.schema.json').read_text())).validate(result)
    for token in MarkdownIt().parse(md):
        if token.type=='inline':
            # Only fixed labels/header prose may occur outside fences.
            assert 'solve()' not in token.content and 'src/example.py' not in token.content
        assert token.type not in ('html_block','image','link_open')


def test_metadata_literal_secret_never_escapes_json_escaping(repo):
    p=repo/'src/example.py';p.write_text('# synthetic\ndef solve(x):\n    return x\n')
    status=repo/'docs/adr/0001-example.md'
    status.write_text('# Example\n- Status: PROPOSED token = "synthetic"\n')
    git(repo,'add','.');git(repo,'commit','-qm','metadata disclosure fixture')
    with pytest.raises(Refused) as e:compile_repo(repo,'docs/adr/0001-example.md')
    assert e.value.code==6


def test_historical_all_adr_statuses_issue_recognition_and_exact_candidate():
    result=compile_repo(Path.cwd(),' '.join('ADR-%04d'%i for i in range(1,8)),rev='99f3026')[0]
    assert {c['summary'].rsplit(' ',1)[-1] for c in result['package']['conflicts']}=={'ADR-0003','ADR-0004'}
    g=Git('.');g.preflight();r=Reader(g,g.resolve('99f3026'))
    from devcontext.common import issue_refs
    references=[(s.rel,i) for s in r.sources for i,line in enumerate(s.lines,1) if '#15' in issue_refs(line)]
    assert references==[('docs/adr/0006-rowid-free-canonical-tables.md',60),('docs/architecture/systems-registry.toml',57),('docs/reviews/2026-10-22-pr10-audit-remediation.md',116)]
    result=compile_repo(Path.cwd(),'Integrate provenance navigation',rev='99f3026',candidate='59272b8')[0]
    candidate=result['package']['inputs']['candidate']
    assert candidate['merge_base'].startswith('8ea54b5') and len(candidate['changes'])==11
    assert [c['path'].rsplit('/',1)[-1] for c in candidate['changes'] if c['both_changed']]==['SECOND-BRAIN-VALIDATION.md']
    candidate_sources=[s for s in result['package']['sources'] if s['path'].endswith('/provenance.py')]
    assert candidate_sources and all(s['commit'].startswith('59272b8') for s in candidate_sources)


def test_cardinality_decides_before_display_and_canonical_pruning(repo):
    for i in range(17):
        (repo/f'src/member{i:02d}.py').write_text('def shared():\n    return "synthetic"\n')
    git(repo,'add','.');git(repo,'commit','-qm','ambiguous symbols')
    result,_,_=compile_repo(repo,'shared()',max_output_bytes=16384)
    a=result['package']['task']['anchors'][0]
    assert a['target_count']==17 and len(a['targets'])==8
    assert not any(o['kind']=='symbol' for o in result['package']['obligations'])
    g=Git(repo);o=g.preflight();o['python_version']='3.12'
    r=Reader(g,g.resolve('HEAD'));s=Selection(r,'explain synthetic member',dict(PARAMETERS,max_output_bytes=16384))
    first=build(s,o)[0]['package']
    o=dict(o,git_version='x'*64,working_tree='dirty')
    assert build(s,o)[0]['package']==first


def test_cli_output_and_reachable_argument_failures(repo,tmp_path,capsys):
    destination=tmp_path/'result.json'
    assert main(['--repo',str(repo),'--task','solve()','--format','json','--out',str(destination)])==0
    validate(json.loads(destination.read_text()),json.loads((ARCHIVE/'context-package.schema.json').read_text()))
    assert capsys.readouterr().out==''
    assert main(['--repo',str(repo),'--task','solve()','--max-items','0'])==2
    assert main(['--repo',str(repo),'--task','solve()','--rev','does-not-exist'])==3
    assert main(['--repo',str(repo),'--task',' '.join('src/nonexistent%d'%i for i in range(33))])==2
    assert capsys.readouterr().out==''


def test_outlines_status_frontmatter_and_long_required_line():
    s=Source('file.md','a'*40,'b'*40,'---\nStatus: accepted\n---\n- Status: PROPOSED\n\n## Header\ntext\n','')
    assert s.status=='- Status: PROPOSED'
    assert s.outline()['entries'][-1][0]=='Header'
    text='def long():\n    '+repr('x'*3000)+'\n'
    s=Source('src/test.py','a'*40,'b'*40,text,'')
    assert len(s.windows)==2 and s.windows[1].size>2048
    assert s.windows[1].text==text.split('\n')[1]


def test_git_resource_limits_sanitise_stderr(repo,monkeypatch):
    g=Git(repo)
    with pytest.raises(Refused) as e:g.run('ls-tree','-r','HEAD',limit=1)
    assert e.value.code==5
    g=Git(repo);g.deadline=0
    with pytest.raises(Refused) as e:g.preflight()
    assert e.value.code==5
    with pytest.raises(Refused) as e:Git(repo).resolve('secret-derived-missing-revision')
    assert 'secret-derived' not in e.value.message


@pytest.mark.parametrize('count',[17,1000])
def test_real_thousand_definition_resolution_is_not_display_limited(repo,count):
    (repo/'src/many.py').write_text(''.join(f'class Member{i:04d}:\n    def shared(self):\n        return 1\n\n' for i in range(count)))
    git(repo,'add','.');git(repo,'commit','-qm','definition cardinality fixture')
    result=compile_repo(repo,'shared()')[0]
    a=result['package']['task']['anchors'][0]
    assert a['target_count']==count and len(a['targets'])==8 and a['resolution']=='ambiguous'
    assert not any(o['kind']=='symbol' for o in result['package']['obligations'])
    validate(result,json.loads((ARCHIVE/'context-package.schema.json').read_text()))


@pytest.mark.parametrize('count',[9,1000])
def test_actual_finalization_bounds_full_reason_count(repo,count):
    # Intake has <=32 anchors. Like archived F15, stress the downstream reason
    # boundary directly; do not claim a 1000-anchor user task is admissible.
    g=Git(repo);o=g.preflight();o['python_version']='3.12'
    r=Reader(g,g.resolve('HEAD'));s=Selection(r,'synthetic solution',dict(PARAMETERS))
    w=next(w for w in s.selected if w.role=='optional')
    w.reasons=[f'anchor:F-{i}' for i in range(1,count+1)]+['terms:synthetic']
    result=build(s,o)[0]
    item=next(i for i in result['package']['items'] if i['source']==next(x['id'] for x in result['package']['sources'] if x['path']==w.source.path) and i['lines']==[w.first,w.last])
    assert len(item['reasons'])==8 and item['reasons_total']==count+1
    validate(result,json.loads((ARCHIVE/'context-package.schema.json').read_text()))


def test_exact_window_bound_and_source_line_fidelity():
    # Precisely 2048 UTF-8 bytes including the joining newline, then overflow.
    a='a'*1024;b='b'*1023
    source=Source('data.txt','a'*40,'b'*40,a+'\n'+b+'\n'+'c\n','')
    assert source.windows[0].size==2048
    assert source.windows[0].text==a+'\n'+b
    assert source.windows[1].text=='c'
    unicode=Source('data.txt','a'*40,'b'*40,'é'*1024+'\n'+'z\n','')
    assert unicode.windows[0].size==2048 and unicode.windows[1].text=='z'
    lines=Source('data.txt','a'*40,'b'*40,'a\rb\fc\u2028d\nlast\n','')
    assert len(lines.lines)==2 and lines.lines[0]=='a\rb\fc\u2028d'


def test_canonical_bound_pruning_and_exact_final_measurement(repo):
    text='\n'.join('# synthetic solution '+str(i)+' '+'x'*170 for i in range(240))+'\n'
    (repo/'src/large.py').write_text(text);git(repo,'add','.');git(repo,'commit','-qm','pruning boundary')
    outputs=[]
    for budget in (16384,16385,49152,49158):
        g=Git(repo);o=g.preflight();o['python_version']='3.12'
        r=Reader(g,g.resolve('HEAD'));s=Selection(r,'synthetic solution',dict(PARAMETERS,max_output_bytes=budget))
        result,serialized,md=build(s,o)
        canonical=dict(result);canonical.pop('observations')
        assert len(compact(canonical).encode())<=budget-512
        assert len(render(canonical,canonical=True).encode())<=budget-512
        assert max(len(serialized.encode()),len(md.encode()))<=budget
        before=result['package']
        for git_version in ('git version 2.43.0','g'*64):
            for kind,dirty in (('bare','none'),('work_tree','clean'),('work_tree','dirty')):
                other=dict(o,git_version=git_version,repository_kind=kind,working_tree=dirty)
                assert build(s,other)[0]['package']==before
        assert result['package']['omitted']['count']>0
        outputs.append(result)
    assert outputs[0]['package']['usage']['items']<outputs[-1]['package']['usage']['items']


def test_external_cli_all_failure_codes_and_empty_error_stdout(repo,tmp_path):
    command=[sys.executable,'-m','devcontext','--repo',str(repo),'--task','solve()','--format','json']
    def run(extra=(),env=None):
        return subprocess.run(command+list(extra),cwd=Path.cwd(),env=env,capture_output=True)
    assert run().returncode==0
    for extra,code in [(['--max-items','0'],2),(['--rev','does-not-exist'],3),(['--max-items','1'],4)]:
        result=run(extra)
        assert result.returncode==code and result.stdout==b''
    (repo/'src/example.py').write_text('def solve(x, token="synthetic"):\n    return x\n')
    git(repo,'add','.');git(repo,'commit','-qm','mandatory disclosure fixture')
    result=run();assert result.returncode==6 and result.stdout==b''
    git(repo,'config','remote.origin.promisor','true')
    result=run();assert result.returncode==5 and result.stdout==b''
    git(repo,'config','--unset','remote.origin.promisor')
    # An unexpected decoder exception from an operator-selected malformed Git
    # executable must produce bounded code1 without traceback or content.
    shim=tmp_path/'bin';shim.mkdir();fake=shim/'git'
    fake.write_text('#!/bin/sh\nprintf "\\377"\n');fake.chmod(0o755)
    env=dict(os.environ,PATH=str(shim)+':/usr/bin:/bin')
    result=run(env=env)
    assert result.returncode==1 and result.stdout==b''
    assert b'Traceback' not in result.stderr and len(result.stderr)<100


def test_forbidden_blobs_never_read_and_tree_entry_cap(repo,monkeypatch):
    (repo/'.env').write_text('PRIVATE CONTENT NOT TO READ')
    (repo/'private-exports').mkdir();(repo/'private-exports/note.md').write_text('DO NOT READ')
    git(repo,'add','-f','.env','private-exports/note.md');git(repo,'commit','-qm','forbidden path fixtures')
    excluded={git(repo,'rev-parse','HEAD:.env'),git(repo,'rev-parse','HEAD:private-exports/note.md')}
    g=Git(repo);g.preflight();original=g.run;seen=[]
    def traced(*args,**kwargs):
        if args[:2]==('cat-file','blob'):seen.append(args[2])
        return original(*args,**kwargs)
    monkeypatch.setattr(g,'run',traced)
    reader=Reader(g,g.resolve('HEAD'))
    assert not excluded.intersection(seen) and reader.excluded['forbidden_path']==2
    # The real parser must refuse a 5001-entry listing before attempting blobs.
    raw=b''.join(f'100644 blob {"a"*40}       1\tf{i}\0'.encode() for i in range(5001))
    monkeypatch.setattr(g,'run',lambda *a,**kw:(raw,0))
    with pytest.raises(Refused) as e:g.tree('a'*40)
    assert e.value.code==5


def test_real_partial_clone_transport_is_refused_even_without_preflight(repo,tmp_path):
    git(repo,'config','uploadpack.allowFilter','true')
    clone=tmp_path/'partial'
    subprocess.run(['git','clone','-q','--filter=blob:none','--no-checkout',repo.as_uri(),str(clone)],check=True,capture_output=True)
    blob=git(repo,'rev-parse','HEAD:src/example.py')
    g=Git(clone)
    with pytest.raises(Refused) as e:g.preflight()
    assert e.value.code==5
    # Bypass only the preflight test seam, not transport controls; disable the
    # optional version-dependent safety net to exercise protocol.allow itself.
    g.env.pop('GIT_NO_LAZY_FETCH',None)
    with pytest.raises(Refused):g.run('cat-file','blob',blob)
    assert not (clone/'.git/objects'/blob[:2]/blob[2:]).exists()


def test_minimum_git_version_and_unicode_clone_path(repo,tmp_path):
    first=compile_repo(repo)[0]['package']
    clone=tmp_path/'space é project'
    subprocess.run(['git','clone','-q',str(repo),str(clone)],check=True,capture_output=True)
    assert compile_repo(clone)[0]['package']==first
    g=Git(repo);original=g.text
    def old(*args,**kwargs):
        return 'git version 2.23.9' if args==('--version',) else original(*args,**kwargs)
    g.text=old
    with pytest.raises(Refused) as e:g.preflight()
    assert e.value.code==5


def test_atomic_output_cleanup_and_invalid_task_precedes_repository(repo,tmp_path,monkeypatch,capsys):
    taskfile=tmp_path/'invalid-task';taskfile.write_bytes(b'\xff')
    assert main(['--repo',str(tmp_path/'not-a-repository'),'--task-file',str(taskfile)])==2
    from devcontext import __main__ as cli
    original=cli.os.fdopen
    class Broken:
        def __init__(self,f):self.f=f
        def __enter__(self):return self
        def write(self,text):self.f.write('partial');raise OSError('synthetic write failure')
        def __exit__(self,*args):self.f.close()
    monkeypatch.setattr(cli.os,'fdopen',lambda *args,**kwargs:Broken(original(*args,**kwargs)))
    destination=tmp_path/'partial-output'
    assert main(['--repo',str(repo),'--task','solve()','--out',str(destination)])==2
    assert not destination.exists() and capsys.readouterr().out==''


def test_blob_size_and_cumulative_byte_limit_without_reading_excluded_blob(repo,monkeypatch):
    path=repo/'src/oversized.py';path.write_bytes(b'x'*262145)
    git(repo,'add','.');git(repo,'commit','-qm','oversized blob')
    excluded=git(repo,'rev-parse','HEAD:src/oversized.py')
    g=Git(repo);g.preflight();original=g.run;seen=[]
    def traced(*args,**kwargs):
        if args[:2]==('cat-file','blob'):seen.append(args[2])
        return original(*args,**kwargs)
    monkeypatch.setattr(g,'run',traced)
    reader=Reader(g,g.resolve('HEAD'))
    assert excluded not in seen and reader.excluded['oversized']==1
    reader.bytes=64*1024*1024
    monkeypatch.setattr(g,'run',lambda *a,**kw:(b'x',0))
    with pytest.raises(Refused) as e:reader.blob('f'*40)
    assert e.value.code==5


@pytest.mark.parametrize('task,expected',[
    ('Improve schema migration validation and test schema version five.',{'store.py','test_schema_v5_migration.py','0006-rowid-free-canonical-tables.md'}),
    ('Check Context Compiler invariants for disclosure token validation and adversarial history.',{'context.py','0004-governed-retrieval-context-compiler.md'}),
    ('Inspect provenance navigation and handling of dot and parent IDs.',{'provenance.py','test_provenance.py'}),
    ('Plan SB-2b Obsidian snapshot export.',{'OBSIDIAN-PROJECTION.md'}),
    ('Strengthen import bounds against oversized records.',{'store.py','app.py'}),
    ('Document the server address and loopback security requirements.',{'SECURITY-GATE.md','app.py'}),
    ('Explain the scope of ADR-0005.',{'0005-governed-second-brain-architecture.md'}),
])
def test_new_labeled_lexical_cases_against_historical_source(task,expected):
    # Newly authored regression statements; not reconstructed original AT15 or
    # independent/held-out gold, and never evidence of productivity gain.
    result=compile_repo(Path.cwd(),task,rev='3740119')[0]
    paths={s['path'].rsplit('/',1)[-1] for s in result['package']['sources']}
    assert expected<=paths


def test_exact_49152_49158_clone_boundary_cannot_change_pruning(repo,tmp_path):
    # Construct the historical six-byte observation difference with real source
    # bytes, not a mocked serializer. Wide-bound outputs land exactly at the
    # original failure sizes; default-bound runs must prune identically.
    notes=repo/'docs/notes';notes.mkdir()
    for i in range(10):(notes/f'solve{i}.md').write_text('# Solve\nsolve '+str(i)+' '+('y'*990)+'\n')
    length=30000
    def commit_body(n):
        (repo/'src/example.py').write_text('def solve():\n    # '+('x'*n)+'\n    return 1\n')
        git(repo,'add','.');git(repo,'commit','-qm','exact serialized byte fixture')
    commit_body(length)
    result,j,_=compile_repo(repo,'solve()',max_output_bytes=262144,max_items=200)
    length+=49158-len(j.encode())
    assert length>2048
    commit_body(length)
    result,j,_=compile_repo(repo,'solve()',max_output_bytes=262144,max_items=200)
    assert len(j.encode())==49158
    bare=tmp_path/'exact-bare.git';subprocess.run(['git','clone','--bare','-q',str(repo),str(bare)],check=True,capture_output=True)
    other,bare_json,_=compile_repo(bare,'solve()',max_output_bytes=262144,max_items=200)
    assert len(bare_json.encode())==49152 and result['package']==other['package']
    normal=compile_repo(repo,'solve()')[0]
    bare_normal=compile_repo(bare,'solve()')[0]
    assert normal['package']==bare_normal['package']
    assert normal['package']['omitted']['count']>0


def test_unresolved_obligation_path_outline_and_internal_core_threshold(repo):
    result=compile_repo(repo,'Vault.not_yet_created')[0]
    assert result['package']['coverage']['task_obligations']==0
    assert any(m['reason']=='unresolved' for m in result['package']['missing'])
    result=compile_repo(repo,'src/example.py')[0]
    path=next(o for o in result['package']['obligations'] if o['kind']=='path')
    assert path['items']==[] and path['sources']
    source=next(s for s in result['package']['sources'] if s['id']==path['sources'][0])
    assert any(e[0]=='Vault.delete' for e in source['outline']['entries'])
    g=Git(repo);g.preflight();r=Reader(g,g.resolve('HEAD'))
    with pytest.raises(Refused) as e:Selection(r,'synthetic',dict(PARAMETERS,core_bytes=1))
    assert e.value.code==4


def test_ambiguous_merge_base_and_candidate_path_limit(repo):
    root=git(repo,'rev-parse','HEAD');tree=git(repo,'rev-parse','HEAD^{tree}')
    left=git(repo,'commit-tree',tree,'-p',root,'-m','left')
    right=git(repo,'commit-tree',tree,'-p',root,'-m','right')
    first=git(repo,'commit-tree',tree,'-p',left,'-p',right,'-m','first merge')
    second=git(repo,'commit-tree',tree,'-p',right,'-p',left,'-m','second merge')
    with pytest.raises(Refused) as e:compile_repo(repo,rev=first,candidate=second)
    assert e.value.code==3
    for i in range(101):(repo/f'file{i:03d}.txt').write_text('synthetic\n')
    git(repo,'add','.');git(repo,'commit','-qm','candidate path overflow')
    with pytest.raises(Refused) as e:compile_repo(repo,rev=root,candidate='HEAD')
    assert e.value.code==4


def test_invalid_record_types_and_duplicate_ids_are_unreadable_not_rewritten(repo):
    folder=repo/'docs/reviews';folder.mkdir(parents=True)
    (folder/'invalid-findings.json').write_text(json.dumps({'findings':[{'id':'F-1','severity':{'invented':'P1'},'confidence':'confirmed','status':'open'}]}))
    item={'id':'F-2','severity':'P1','confidence':'confirmed','status':'open'}
    (folder/'duplicate-findings.json').write_text(json.dumps({'findings':[item,item]}))
    git(repo,'add','.');git(repo,'commit','-qm','invalid review metadata')
    result=compile_repo(repo,'F-1 F-2')[0]
    assert not result['package']['findings']
    assert sum(m['reason']=='unreadable' for m in result['package']['missing'])==2


def test_packed_and_loose_replace_ref_is_counted_once(repo):
    old=git(repo,'rev-parse','HEAD')
    (repo/'src/new.py').write_text('synthetic = 1\n');git(repo,'add','.');git(repo,'commit','-qm','new tree')
    new=git(repo,'rev-parse','HEAD');git(repo,'replace',old,new);git(repo,'pack-refs','--all')
    path=repo/'.git/refs/replace'/old;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(new+'\n')
    assert Git(repo).preflight()['replace_refs_ignored']==1


def test_external_help_names_all_arguments_parameter_limits_and_exit_codes():
    result=subprocess.run([sys.executable,'-m','devcontext','--help'],capture_output=True,cwd=Path.cwd())
    assert result.returncode==0 and not result.stderr
    text=result.stdout.decode()
    for arg in ('--task','--task-file','--repo','--rev','--candidate','--max-output-bytes','--max-items','--format','--out'):
        assert arg in text
    for name,value in PARAMETERS.items():assert name+'='+str(value) in text
    import re
    normalized=' '.join(text.split())
    for code in range(7):assert re.search(r'(?<![0-9])'+str(code)+r'\s+[A-Za-z]',normalized)


def test_candidate_items_exclude_obsolete_target_and_keep_target_governance(repo):
    base=git(repo,'rev-parse','HEAD')
    (repo/'src/example.py').write_text('def solve(x):\n    return "candidate-only"\n')
    (repo/'AGENTS.md').write_text('# Candidate\n## Read before consequential work\nCANDIDATE_GOVERNANCE\n')
    git(repo,'add','.');git(repo,'commit','-qm','candidate source and governance')
    candidate=git(repo,'rev-parse','HEAD')
    result=compile_repo(repo,rev=base,candidate=candidate)[0]['package']
    sources={s['id']:s for s in result['sources']}
    code=[i for i in result['items'] if sources[i['source']]['path']=='src/example.py']
    assert code and all(sources[i['source']]['commit']==candidate for i in code)
    assert all('return x + 1' not in i['excerpt'] for i in code)
    governance=[i for i in result['items'] if sources[i['source']]['path']=='AGENTS.md']
    assert governance and all(sources[i['source']]['commit']==base for i in governance)
    assert 'CANDIDATE_GOVERNANCE' not in json.dumps(result)


@pytest.mark.parametrize('operation',['delete','symlink','binary'])
def test_unreadable_candidate_anchor_never_falls_back_to_target(repo,operation,capsys):
    base=git(repo,'rev-parse','HEAD');path=repo/'src/example.py';path.unlink()
    if operation=='symlink':path.symlink_to('/synthetic/nonexistent')
    elif operation=='binary':path.write_bytes(b'\x00synthetic')
    git(repo,'add','-A');git(repo,'commit','-qm','candidate unreadable source')
    candidate=git(repo,'rev-parse','HEAD')
    code=main(['--repo',str(repo),'--rev',base,'--candidate',candidate,'--task','src/example.py'])
    captured=capsys.readouterr()
    assert code==4 and not captured.out
    assert captured.err=='An anchored path is unreadable.\n'
    # With no anchored file, the mandatory change map can represent deletion;
    # it does not require an invented source body.
    result=compile_repo(repo,'Explain changes',rev=base,candidate=candidate)[0]['package']
    assert not any(s['path']=='src/example.py' for s in result['sources'])


def test_removed_candidate_symbol_is_missing_not_internal_error(repo):
    base=git(repo,'rev-parse','HEAD')
    (repo/'src/example.py').write_text('def replacement():\n    return 1\n')
    git(repo,'add','.');git(repo,'commit','-qm','remove old symbol')
    result=compile_repo(repo,'solve()',rev=base,candidate='HEAD')[0]['package']
    anchor=next(a for a in result['task']['anchors'] if a['value']=='solve()')
    assert anchor['resolution']=='unresolved' and anchor['target_count']==0
    assert {'what':'solve()','reason':'unresolved'} in result['missing']


def test_tree_cap_is_aggregate_and_cached_listing_is_not_counted_twice(repo,monkeypatch):
    g=Git(repo)
    line=b'100644 blob '+b'0'*40+b'       1\tf.txt\0'
    calls=[]
    def listing(*args,**kwargs):
        calls.append(args);return line*2501,0
    monkeypatch.setattr(g,'run',listing)
    assert len(g.tree('a'*40))==2501
    assert len(g.tree('a'*40))==2501 and len(calls)==1
    with pytest.raises(Refused) as exc:g.tree('b'*40)
    assert exc.value.code==5 and g.tree_entries==5002


def test_codeowners_directory_without_slash_is_mandatory_and_bound(repo):
    (repo/'.github/CODEOWNERS').write_text('* @founder\n/src @special\n')
    git(repo,'add','.');git(repo,'commit','-qm','directory owners')
    with pytest.raises(Refused) as exc:compile_repo(repo,'src/example.py',max_items=4)
    assert exc.value.code==4
    result=compile_repo(repo,'src/example.py',max_items=5)[0]['package']
    sources={s['id']:s for s in result['sources']}
    rows=[i['excerpt'] for i in result['items'] if sources[i['source']]['path']=='.github/CODEOWNERS']
    assert rows==['* @founder','/src @special']
