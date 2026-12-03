"""Reviewer-owned real-Git synthetic probes; no agent, provider or vault."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
from devcontext.__main__ import main
from devcontext.common import PARAMETERS
from devcontext.git import Git
from devcontext.read import Reader
from devcontext.select import Selection,owner_matches
from devcontext.package import build
import contextlib
import io

SAFE_ENV={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
results=[]
def git(repo,*args):
    return subprocess.check_output(['/usr/bin/git','-C',str(repo),*args],env=SAFE_ENV,stderr=subprocess.DEVNULL).decode().strip()
def make(root,name,owners='* @synthetic\n/src/ @synthetic\n'):
    repo=root/name;repo.mkdir();git(repo,'init','-q');git(repo,'config','user.name','Synthetic');git(repo,'config','user.email','synthetic@example.invalid')
    files={'AGENTS.md':'# Synthetic\n## Read before consequential work\nRead the safety contract.\n## Other\nNo execution.\n','docs/SECURITY-GATE.md':'# Safety\n**Current status: NOT PASSED.**\n','docs/engineering/BUILD-AND-INTEGRATION-PLAN.md':'**Authority order:** Human → Git. No approval.\n','.github/CODEOWNERS':owners,'src/example.py':'def solve():\n    return "TARGET_OLD_SENTINEL"\n'}
    for name,text in files.items():
        p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
    git(repo,'add','.');git(repo,'commit','-qm','synthetic baseline');return repo,git(repo,'rev-parse','HEAD')
def compile(repo,base,task,candidate=None,**parameters):
    g=Git(repo);o=g.preflight();o['python_version']='3.12';r=Reader(g,base,candidate)
    return build(Selection(r,task,dict(PARAMETERS,**parameters)),o)[0]
def cli(repo,base,task,candidate):
    stdout,stderr=io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):
        code=main(['--repo',str(repo),'--rev',base,'--candidate',candidate,'--task',task,'--format','json'])
    return code,stdout.getvalue(),stderr.getvalue()
with tempfile.TemporaryDirectory(prefix='reviewer-builder-') as temp:
    root=Path(temp)
    repo,base=make(root,'modified')
    (repo/'src/example.py').write_text('def solve():\n    return "CANDIDATE_NEW_SENTINEL"\n')
    git(repo,'add','.');git(repo,'commit','-qm','modified candidate');candidate=git(repo,'rev-parse','HEAD')
    result=compile(repo,base,'solve() in src/example.py',candidate)
    source_by_id={s['id']:s for s in result['package']['sources']}
    changed_items=[{'commit':source_by_id[i['source']]['commit'],'excerpt':i['excerpt']} for i in result['package']['items'] if source_by_id[i['source']]['path']=='src/example.py']
    assert any('TARGET_OLD_SENTINEL' in i['excerpt'] for i in changed_items)
    assert any('CANDIDATE_NEW_SENTINEL' in i['excerpt'] for i in changed_items)
    results.append({'case':'candidate_modified_path_contains_obsolete_target_items','exit':0,'complete':result['package']['coverage']['complete'],'items':changed_items,'confirmed':True})
    for name,operation in [('deleted','delete'),('type_changed','symlink'),('removed_symbol','symbol')]:
        repo,base=make(root,name)
        if operation=='symbol':(repo/'src/example.py').write_text('def replacement():\n    return "new"\n')
        else:
            (repo/'src/example.py').unlink()
            if operation=='symlink':(repo/'src/example.py').symlink_to('/synthetic/unreadable/target')
        git(repo,'add','-A');git(repo,'commit','-qm','synthetic candidate '+operation);candidate=git(repo,'rev-parse','HEAD')
        code,stdout,stderr=cli(repo,base,'solve()' if operation=='symbol' else 'src/example.py',candidate)
        if operation=='symbol':
            assert code==1 and not stdout and stderr=='Internal error; no package was produced.\n'
            results.append({'case':'removed_candidate_symbol_internal_error','exit':code,'stdout_empty':True,'stderr':stderr.strip(),'confirmed':True})
        else:
            assert code==0
            parsed=json.loads(stdout);sources=[s for s in parsed['package']['sources'] if s['path']=='src/example.py']
            assert sources and all(s['commit']==base for s in sources)
            results.append({'case':'candidate_'+name+'_falls_back_to_old_target','exit':code,'complete':parsed['package']['coverage']['complete'],'source_is_obsolete_target':True,'confirmed':True})
    repo,base=make(root,'aggregate_tree')
    folder=repo/'bulk';folder.mkdir()
    for i in range(2500):(folder/f'f{i:04d}.txt').write_text('x\n')
    git(repo,'add','.');git(repo,'commit','-qm','synthetic bulk baseline');base=git(repo,'rev-parse','HEAD')
    (repo/'src/example.py').write_text('def solve():\n    return "new"\n')
    git(repo,'add','.');git(repo,'commit','-qm','synthetic candidate');candidate=git(repo,'rev-parse','HEAD')
    target_count=len(git(repo,'ls-tree','-r','--name-only',base).splitlines());candidate_count=len(git(repo,'ls-tree','-r','--name-only',candidate).splitlines())
    result=compile(repo,base,'Explain',candidate)
    assert target_count+candidate_count>5000 and result['package']['coverage']['complete']
    results.append({'case':'aggregate_tree_entry_limit_not_enforced','target_entries':target_count,'candidate_entries':candidate_count,'listed_total':target_count+candidate_count,'exit':0,'confirmed':True})
    repo,base=make(root,'directory_owner','* @synthetic\n/src @special\n')
    (repo/'.gitignore').write_text('/src\n')
    native=subprocess.run(['/usr/bin/git','-C',str(repo),'check-ignore','--no-index','src/example.py'],env=SAFE_ENV,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    assert native.returncode==0 and owner_matches('/src','src/example.py') is False
    result=compile(repo,base,'src/example.py',max_items=4)
    source_by_id={s['id']:s for s in result['package']['sources']}
    owner_items=[i['excerpt'] for i in result['package']['items'] if source_by_id[i['source']]['path']=='.github/CODEOWNERS']
    assert owner_items==['* @synthetic']
    results.append({'case':'CODEOWNERS_directory_without_trailing_slash_omitted','native_gitignore_directory_match':True,'compiler_matching_rule_included':False,'included_rule_lines':owner_items,'confirmed':True})
print(json.dumps({'source_commit':'6623163f3a3bad1903b4b5d4fae9bdff26267c4b','scope':'disposable synthetic repositories only; real Git, no production modules, vault, agent or provider','cases':results},indent=2))
