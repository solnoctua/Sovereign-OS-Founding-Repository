"""Freeze separately attributed, bounded reviews of two factual documentation deltas."""
from pathlib import Path
import hashlib,json,re,shutil,subprocess,urllib.parse

root=Path.cwd();out=root/'work/milestone/review-canonical-status';pub=root/'work/milestone/review-canonical-status-public'
prefix='sovereign-os/sovereign-os 3/'
app=root/'work/operational-milestone';builder=root/'work/milestone-builder'
appbase='d41826e57c3b60a4348aeda5e43990364e35049c';builderbase='2922fb9a599e24f637c07dd1549d0ce60092b05a'
reviewer='Independent Codex reviewer session; requested gpt-6.1-sol/high override only; backend identity/model diversity not independently attested'
sha=lambda b:hashlib.sha256(b).hexdigest()
def git(repo,*args):return subprocess.check_output(['git','-C',str(repo),*args])
def write(path,value):path.write_text(json.dumps(value,indent=2)+'\n')
appdocs=[prefix+x for x in ['ARCHITECTURE.md','README.md','ROADMAP.md','docs/engineering/BUILDER-CAPABILITY-MATRIX.md','docs/engineering/OPERATIONAL-MILESTONE.md','docs/engineering/SECURITY-COMPLETION-REGISTER.md']]
builderdocs=[prefix+'devcontext/README.md']
evidence='docs/reviews/evidence/'
jsons=[evidence+'2026-12-02-'+x+'.json' for x in ['milestone-github-ci','builder-matrix-ci','builder-removal']]
supp=prefix+evidence+'2026-12-02-builder-workflow-supplement/'
snapshots={};local_links=[]
for label,repo,base,docs,extra in [('application',app,appbase,appdocs,[prefix+x for x in jsons]),('builder',builder,builderbase,builderdocs,[prefix+x for x in jsons[1:]]+[str(p.relative_to(builder)) for p in sorted((builder/supp).iterdir()) if p.is_file()])]:
    assert git(repo,'rev-parse','HEAD').decode().strip()==base
    changed=git(repo,'diff','--name-only',base).decode().splitlines();assert set(changed)==set(docs),(label,changed)
    git(repo,'diff','--check',base)
    patch=git(repo,'diff','--binary',base,'--',*docs);(out/(label+'-tracked-doc-diff.patch')).write_bytes(patch)
    files={name:sha((repo/name).read_bytes()) for name in sorted(docs+extra)}
    for name in docs:
        diff=git(repo,'diff','--unified=0',base,'--',name).decode()
        added=[line[1:] for line in diff.splitlines() if line.startswith('+') and not line.startswith('+++')]
        for line in added:
            for target in re.findall(r'\]\(([^)]+)\)',line):
                if not target.startswith(('https:','http:','#')):
                    destination=(repo/name).parent/urllib.parse.unquote(target.split('#')[0])
                    assert destination.exists(),(name,target)
                    local_links.append({'source':label+'/'+name,'target':target,'exists':True})
    digest=sha(json.dumps(files,sort_keys=True,separators=(',',':')).encode())
    snapshots[label]={'base_commit':base,'head_label':base+'+working-tree-sha256:'+digest,'file_set_sha256':digest,'tracked_diff_sha256':sha(patch),'files':files}
road=git(app,'diff','--unified=0',appbase,'--',prefix+'ROADMAP.md').decode()
changedrows=[v[1:] for v in road.splitlines() if v.startswith('+') and not v.startswith('+++')]
assert len(changedrows)==1 and '**Builder 1 specification/context proof**' in changedrows[0]
for name in jsons[1:]:assert (app/prefix/name).read_bytes()==(builder/prefix/name).read_bytes()
frozen=root/'work/milestone/review-builder-workflow-public'
manifest=json.loads((frozen/'artifact-hashes.json').read_text())
for name,expected in manifest.items():assert sha((builder/supp/name).read_bytes())==expected,name
assert (builder/supp/'artifact-hashes.json').read_bytes()==(frozen/'artifact-hashes.json').read_bytes()
known=json.loads((root/'work/milestone/review-builder-delta/reviewed-source-hashes.json').read_text())
for name,expected in known['files'].items():
    if name.endswith('.py') and '/devcontext/' in name:assert sha((builder/name).read_bytes())==expected,name
removal=root/'work/milestone-builder-removal'
assert git(removal,'rev-parse','HEAD').decode().strip()==builderbase
assert not git(removal,'status','--porcelain').strip()
assert (removal/prefix/'devcontext').is_dir() and (removal/prefix/'tests/devcontext').is_dir()
checks={'only_expected_tracked_docs_changed':True,'new_local_links':local_links,'only_roadmap_builder1_status_row_changed':True,'shared_builder_evidence_identical':True,'workflow_supplement_all_files_match_frozen_reviewer_bundle':True,'compiler_runtime_and_test_python_unchanged_from_706a43e':True,'restored_removal_checkout_observed_clean_at_2922fb9':True,'removal_directories_observed_present':True,'application_and_builder_diff_check_pass':True}
write(out/'reviewed-input-hashes.json',snapshots);write(out/'documentation-checks.json',checks)
commonlimits=['Factual documentation review only; no implementation, authority, ratification, runtime adoption or merge approval.','CI summaries are dated read-only observations of GitHub merge-test runs, not continuing monitoring or proof of all acceptance requirements.','Removal XML and restored clean checkout were independently checked; the running removal sequence was author-run and not independently witnessed.','Historical exact AT15 inputs, minimum Git2.24, final full acceptance and founder adoption remain open.','No real credential, Keychain, provider, private-vault or autonomous execution was performed by this reviewer.']
for label in ('application','builder'):
    summary=['Independently fetched PR32/33/34 metadata and PR32/Builder workflow job logs. Cited draft/unmerged heads, merge-test commits and counts match.','All six Builder cells actually ran the same58 tests with zero skips/failures/errors; Python3.13 warnings and observedGit2.56.1/minimumGit2.24 gap are retained.','Parsed author-run full removal XML:1163 tests including108 browser cases, zero skipped/failure/error nodes; matched receipt hash and independently observed restored directories and clean detached2922fb9 checkout.','Original failure findings, bounded four-fix PASS, historicalAT15 gaps and founder gates remain distinct.']
    if label=='application':summary+=['The only changed ROADMAP status row is Builder1 specification/context proof; prior corrected provider/UI rows are untouched.','Keychain77+420 claims match the separately attributed inactive source/fake-transport findings; actual custody remains incomplete. D15/N2 ratification, Threshold2 admission/discipline and Security Gate remain pending.']
    else:summary+=['Only devcontext/README.md tracked text changed; runtime/testPython matches706a43e.','Both evidenceJSON copies and all11 workflow supplement files match the reviewed frozen originals. The initial published delta snapshot remains unchanged.']
    finding={'reviewer':reviewer,'date':'2026-12-02','subject':('Canonical milestone/security status facts' if label=='application' else 'Builder usage guide status and immutable workflow supplement'),'base_commit':snapshots[label]['base_commit'],'head_commit':snapshots[label]['head_label'],'scope':('Six canonical documentation files plus three new resultJSON files' if label=='application' else 'Two factual README paragraphs, two new resultJSON files and unchanged reviewer workflow supplement'),'verdict':'PASS','findings':[],'verification':summary,'evidence':['reviewed-input-hashes.json',label+'-tracked-doc-diff.patch','independent-ci-observation.json','independent-removal-evidence-check.json','documentation-checks.json'],'limits':commonlimits,'snapshot_rule':'Only the exact listed file bytes and diff hashes are accepted; a later commit must retain these hashes or obtain delta review.'}
    write(out/(label+'-documentation-findings.json'),finding)
(out/'README.txt').write_text('''Independent documentation status reviews, 2026-12-02

PASS for both exact frozen factual deltas: six canonical application docs plus three evidence JSONs based on d41826e, and Builder usage README plus two evidence JSONs and the unchanged reviewer workflow supplement based on 2922fb9. No confirmed defect in these bounded deltas. Findings, tracked patch hashes and all reviewed new-file hashes are separate for the two scopes.

Read-only GitHub checks independently confirmed application CI1251/108+6/734 and six Builder cells with58 cases percell andzero skips/failures/errors. Author-run removal evidence was independently parsed:1163 tests including108 browser cases, no skips/failures/errors. The restored detached checkout was independently observed clean. The reviewer did not witness the removal execution sequence.

These facts do not complete historical AT15, minimumGit2.24, full Builder acceptance, credential custody, private-data readiness or founder adoption. Existing policy/approval gates are preserved. Original reviewer evidence and the published initial snapshot remain unchanged. Requested reviewer override only is recorded; actual backend identity or different-model diversity is not independently attested.

The public bundle excludes raw CI/removal logs and XML, which contain runner/local paths. All source labels are relative; no host/account paths are included. The reviewer made no implementation edit or GitHub mutation. Findings were schema-validated; exact source inputs and artifact hashes bind this result.
''')
pub.mkdir(exist_ok=True)
for p in out.iterdir():
    if p.is_file() and p.name not in ('artifact-hashes.json',):
        assert bytes([47,85,115,101,114,115,47]) not in p.read_bytes(),p.name
        shutil.copyfile(p,pub/p.name)
for folder in (out,pub):write(folder/'artifact-hashes.json',{p.name:sha(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file() and p.name!='artifact-hashes.json'})
print(json.dumps({'application_snapshot':snapshots['application']['file_set_sha256'],'builder_snapshot':snapshots['builder']['file_set_sha256'],'public_manifest_sha256':sha((pub/'artifact-hashes.json').read_bytes()),'new_local_links_checked':len(local_links)}))
