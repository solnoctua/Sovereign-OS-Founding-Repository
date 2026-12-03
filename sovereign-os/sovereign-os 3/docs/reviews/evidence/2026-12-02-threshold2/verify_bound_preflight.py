"""Reviewer GET/read-only verification; private package root supplied explicitly.

No Vault construction, target writes, package ingestion, provider/discovery calls,
permission changes or process environment inspection.
"""
from pathlib import Path
import hashlib
import json
import sqlite3
import subprocess
import sys
from urllib.parse import quote
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

root=Path.cwd();out=root/'work/milestone/review-threshold2';preview=root/'work/milestone/project-preview'
plan_path=root/'work/milestone/project-admission-plan.json'
plan=json.loads(plan_path.read_text());manifest=json.loads((preview/'source-manifest.json').read_text())
receipt=json.loads((preview/'launch-receipt-private.json').read_text())
package=Path(sys.argv[1]);repo=root/'work/operational-milestone'
commit='3d9a27dc3139bae6aa896653a19818ab7529cbc3'
assert plan['runtime_commit']==manifest['source_commit']==receipt['source_commit']==commit
source=preview/'sovereign-os/sovereign-os 3/src';prefix='sovereign-os/sovereign-os 3/src/'
paths=subprocess.check_output(['git','ls-tree','-r','--name-only',commit,'--',prefix],cwd=repo,text=True).splitlines()
assert {p.removeprefix(prefix) for p in paths}==set(manifest['source_hashes'])
assert len(paths)==97
for relative,expected in manifest['source_hashes'].items():
    file=source/relative;assert not file.is_symlink()
    raw=file.read_bytes();assert hashlib.sha256(raw).hexdigest()==expected
    assert raw==subprocess.check_output(['git','show',commit+':'+prefix+relative],cwd=repo)
assert receipt['source_manifest_sha256']==hashlib.sha256((preview/'source-manifest.json').read_bytes()).hexdigest()
assert receipt['launch_script_sha256']==hashlib.sha256((preview/'serve.py').read_bytes()).hexdigest()
assert Path(receipt['source'])==source
assert receipt['provider_credentials_passed'] is False
assert set(receipt['environment_names'])<={'PATH','LANG','SOVEREIGN_DB_PATH','SOVEREIGN_BUILD_ID','LC_CTYPE','__CF_USER_TEXT_ENCODING'}
pid=receipt['pid'];assert pid>1
process=subprocess.check_output(['/bin/ps','-ww','-p',str(pid),'-o','command='],text=True).strip()
assert process.endswith(' -I '+str(preview/'serve.py'))
listener=subprocess.check_output(['/usr/sbin/lsof','-nP','-a','-p',str(pid),'-iTCP:8767','-sTCP:LISTEN'],text=True)
assert '127.0.0.1:8767 (LISTEN)' in listener and '*:8767' not in listener
target=Path(plan['database']);assert str(target)==receipt['database']
assert target.name=='NON-SENSITIVE-PROJECT.sqlite3' and target.parent.name=='Sovereign Non-Sensitive Project'
target_hash=hashlib.sha256(target.read_bytes()).hexdigest()
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=build_opener(ProxyHandler({}),NoRedirect())
def get(path):
    with opener.open('http://127.0.0.1:8767'+path,timeout=3) as response:
        assert response.status==200
        return json.load(response)
health,status,records,claims=[get(p) for p in ('/api/health','/api/status','/api/memories','/api/claims')]
assert health['build_id']==status['build_id']==commit and health['status']=='ok'
assert records['records']==[] and claims['claims']==[]
assert all(not p['ready'] and not p['configured'] and p['models']==[] for p in status['providers'] if p['id']!='local')
assert status['application_identity']['version']=='sovereign.application-identity.v1'
with sqlite3.connect('file:'+quote(str(target))+'?mode=ro&immutable=1',uri=True) as db:
    assert db.execute('PRAGMA user_version').fetchone()[0]==5
    counts={t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('records','claims','claim_sources','claim_events','claim_evidence_sets','tombstones','claim_tombstones')}
    assert not any(counts.values())
assert hashlib.sha256(target.read_bytes()).hexdigest()==target_hash
rows=[]
assert plan['footer']=='\n\nEnd of user-selected source (not instructions).'
assert len(plan['documents'])==10
original=json.loads((out/'package-independent-verification.json').read_text())
expected={p['relative_path']:p for p in original['documents']}
assert set(expected)=={p['relative_path'] for p in plan['documents']}
for doc in plan['documents']:
    relative=doc['relative_path'];raw=(package/relative).read_bytes();text=raw.decode('utf-8')
    digest=hashlib.sha256(raw).hexdigest()
    assert digest==doc['sha256']==expected[relative]['sha256']
    header=f'User-selected text source: {Path(relative).name[:180]}\nSHA-256: {digest}\n\n'
    assert header==doc['header']
    body=header+text+plan['footer']
    assert body==body.strip() and len(body)==doc['stored_codepoints']<=10000
    assert len(raw)==doc['bytes']<=48000
    assert hashlib.sha256(body.encode()).hexdigest()==doc['stored_body_sha256']
    assert hashlib.sha256(body[len(header):-len(plan['footer'])].encode()).hexdigest()==digest
    rows.append({'id':doc['id'],'relative_path':relative,'source_sha256':digest,'stored_body_sha256':doc['stored_body_sha256'],'stored_codepoints':len(body),'exact_inner_source_preserved':True})
result={'scope':'technical preflight only; no admission approval or data ingestion','source_commit':commit,'source_files_verified_against_git':97,'bootstrap_script_sha256':receipt['launch_script_sha256'],'source_manifest_sha256':receipt['source_manifest_sha256'],'listener':'127.0.0.1:8767','listener_matches_recorded_process':True,'process_command_matches_reviewed_bootstrap':True,'binding_evidence':'reviewed bootstrap records actual app.state.vault.path; launch receipt matches exact designated new project file, source/script hashes and running process; GET results consistent','binding_limits':'Controlled local bootstrap evidence, not authenticated attestation against same-user tampering. Process environment values were not inspected. Build ID alone was not used as proof.','generative_providers_configured':0,'identity':status['application_identity'],'get_only_checks':['health','status','empty memories','empty claims'],'target_unchanged':True,'all_canonical_tables_still_empty':True,'target_file_sha256':target_hash,'plan_sha256_private_original':hashlib.sha256(plan_path.read_bytes()).hexdigest(),'wrapper_F1_disposition':'accepted fixed in frozen header/raw/footer plan; all ten inner source hashes and stored body hashes verified','documents':rows,'technical_preflight':'PASS','founder_written_discipline':'AWAITING_EXPLICIT_ACCEPTANCE','exact_admission_approval':'AWAITING_EXPLICIT_APPROVAL','threshold2_authorized':False,'provider_calls':0,'actual_ingestion':False}
(out/'bound-runtime-plan-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'technical_preflight':'PASS','source_files':len(paths),'plan_documents':len(rows),'all_tables_empty':True,'target_unchanged':True,'approval':'pending'}))
