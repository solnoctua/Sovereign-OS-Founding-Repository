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
