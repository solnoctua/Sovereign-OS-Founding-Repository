"""Re-run frozen reviewer cases with corrected expectations and bounded edges.

No compiler implementation is edited; fixtures are disposable real Git repos.
"""
from pathlib import Path
import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from devcontext.common import Refused
import devcontext

workspace=Path.cwd()
original=workspace/'work/milestone/review-builder/independent_hostile_probes.py'
fixtures=original.read_text().split("with tempfile.TemporaryDirectory(prefix='reviewer-builder-')",1)[0]
exec(compile(fixtures,'<frozen-reviewer-fixtures>','exec'),globals())
results=[]
def record(case,**values):results.append(dict(case=case,**values))
def commit_all(repo,message):git(repo,'add','-A');git(repo,'commit','-qm',message);return git(repo,'rev-parse','HEAD')
with tempfile.TemporaryDirectory(prefix='reviewer-builder-delta-') as temp:
    scratch=Path(temp)
    repo,base=make(scratch,'modified')
    (repo/'src/example.py').write_text('def solve():\n    return "CANDIDATE_NEW_SENTINEL"\n')
    candidate=commit_all(repo,'modified candidate')
    result=compile(repo,base,'solve() in src/example.py',candidate)
    p=result['package'];sources={s['id']:s for s in p['sources']}
    items=[i for i in p['items'] if sources[i['source']]['path']=='src/example.py']
    assert items and all(sources[i['source']]['commit']==candidate for i in items)
    assert all('TARGET_OLD_SENTINEL' not in i['excerpt'] for i in items)
    record('F1_original_modified_path',candidate_only=True)
    for operation in ('delete','symlink','binary','oversized','removed_symbol'):
        repo,base=make(scratch,operation);path=repo/'src/example.py'
        if operation=='removed_symbol':path.write_text('def replacement():\n    return 1\n')
        else:
            path.unlink()
            if operation=='symlink':path.symlink_to('/synthetic/not-readable')
            elif operation=='binary':path.write_bytes(b'\0synthetic')
            elif operation=='oversized':path.write_text('x'*(262144+1))
        candidate=commit_all(repo,'candidate '+operation)
        task='solve()' if operation=='removed_symbol' else 'src/example.py'
        code,stdout,stderr=cli(repo,base,task,candidate)
        if operation=='removed_symbol':
            assert code==0 and not stderr
            p=json.loads(stdout)['package'];anchor=next(a for a in p['task']['anchors'] if a['value']=='solve()')
            assert anchor['resolution']=='unresolved' and anchor['target_count']==0
        else:assert code==4 and not stdout and stderr=='An anchored path is unreadable.\n'
        p=compile(repo,base,'Explain changes',candidate)['package']
        if operation!='removed_symbol':assert not any(s['path']=='src/example.py' for s in p['sources'])
        record('F1_'+operation,exit=code,no_obsolete_fallback=True)
    repo,base=make(scratch,'governance')
    (repo/'AGENTS.md').write_text('# Candidate\n## Read before consequential work\nCANDIDATE_GOVERNANCE_SENTINEL\n')
    (repo/'.github/CODEOWNERS').write_text('* @candidate-owner\n')
    (repo/'src/example.py').write_text('def solve():\n    return "candidate-code"\n')
    candidate=commit_all(repo,'governance plus code')
    p=compile(repo,base,'solve() in src/example.py AGENTS.md',candidate)['package'];sources={s['id']:s for s in p['sources']}
    for i in p['items']:
        source=sources[i['source']]
        if source['path'] in ('AGENTS.md','.github/CODEOWNERS'):assert source['commit']==base
    assert 'CANDIDATE_GOVERNANCE_SENTINEL' not in json.dumps(p)
    assert '@candidate-owner' not in json.dumps(p)
    record('candidate_governance_and_codeowners_target_pinned',passed=True)
    repo,base=make(scratch,'candidate_test_commands')
    tests=repo/'tests';tests.mkdir()
    (tests/'test_example.py').write_text('from example import solve\ndef test_solve_old():\n    assert solve()\n')
    base=commit_all(repo,'old tests')
    (tests/'test_example.py').write_text('from example import solve\ndef test_solve_new():\n    assert solve()\n')
    (repo/'src/example.py').write_text('def solve():\n    return "candidate-code"\n')
    candidate=commit_all(repo,'candidate tests')
    p=compile(repo,base,'solve() in src/example.py',candidate)['package']
    assert p['tests'] and any('test_solve_new' in t['names'] for t in p['tests'])
    assert not any('test_solve_old' in t['names'] for t in p['tests'])
    record('candidate_suggested_tests_use_effective_view',passed=True)
    for filler,extra,expected_exit in ((2500,False,5),(2495,False,0),(2495,True,5)):
        repo,base=make(scratch,'tree_'+str(filler)+'_'+str(extra));bulk=repo/'bulk';bulk.mkdir()
        for i in range(filler):(bulk/f'f{i:04d}.txt').write_text('x\n')
        base=commit_all(repo,'bulk baseline')
        (repo/'src/example.py').write_text('def solve():\n    return "candidate"\n')
        if extra:(bulk/'extra.txt').write_text('x\n')
        candidate=commit_all(repo,'candidate tree')
        g=Git(repo);g.preflight();g.tree(base);count=g.tree_entries
        g.tree(base);assert g.tree_entries==count
        code,stdout,stderr=cli(repo,base,'Explain',candidate)
        assert code==expected_exit
        if code:assert not stdout and stderr=='Tree entry limit reached.\n'
        total=(filler+5)*2+int(extra)
        record('aggregate_tree_boundary_'+str(total),listed_entries=total,exit=code,cache_not_recounted=True)
    repo,base=make(scratch,'directory_owner','* @synthetic\n/src @special\n')
    try:compile(repo,base,'src/example.py',max_items=4)
    except Refused as exc:assert exc.code==4
    else:raise AssertionError('Missing mandatory CODEOWNERS evidence accepted')
    p=compile(repo,base,'src/example.py',max_items=5)['package'];sources={s['id']:s for s in p['sources']}
    owners=[i for i in p['items'] if sources[i['source']]['path']=='.github/CODEOWNERS']
    assert [i['excerpt'] for i in owners]==['* @synthetic','/src @special']
    assert all(i['role']=='core' and i['obligations'] for i in owners)
    record('F3_original_directory_owner',both_rules_mandatory=True,tight_budget_refused=True)
    patterns=[('/src','src/example.py'),('/src','src2/example.py'),('/src/ex*.py','src/example.py'),('/src/ex*.py','src/sub/example.py'),('/src/**/example.py','src/example.py'),('/src/**/example.py','src/sub/example.py'),('*.py','src/example.py'),('src/','other/src/example.py'),('/src/example.py','src/example.py.extra'),('docs/*','docs/a/b.txt'),('docs/*','other/docs/a/b.txt')]
    for pattern,path in patterns:
        target=repo/path;target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():target.write_text('synthetic\n')
        (repo/'.gitignore').write_text(pattern+'\n')
        native=subprocess.run(['/usr/bin/git','-C',str(repo),'check-ignore','--no-index',path],env=SAFE_ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
        assert owner_matches(pattern,path)==native,(pattern,path,native)
    record('owner_patterns_vs_local_Git',cases=len(patterns),passed=True)
    source_root=Path(devcontext.__file__).resolve().parent.parent
    for columns in ('40','80','120'):
        env=dict(SAFE_ENV,PYTHONPATH=str(source_root),COLUMNS=columns)
        completed=subprocess.run([sys.executable,'-m','devcontext','--help'],cwd=source_root,env=env,capture_output=True)
        assert completed.returncode==0 and not completed.stderr
        text=' '.join(completed.stdout.decode().split())
        for code in range(7):assert re.search(r'(?<![0-9])'+str(code)+r'\s+[A-Za-z]',text)
    record('F4_help_widths',column_widths=[40,80,120],exit_codes_0_through_6_present=True)
print(json.dumps({'head_commit':'706a43ed11886452dbc5873b8a45c5343d8fdd04','original_probe_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),'scope':'independent real-Git synthetic fixtures only; original cases reversed plus candidate/governance/test, exact cap, pattern and help-width edges','cases':results,'provider_calls':0,'actual_agents':0,'vaults_opened':0},indent=2))
