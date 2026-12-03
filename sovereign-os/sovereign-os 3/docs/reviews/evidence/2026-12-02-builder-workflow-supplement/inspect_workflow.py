"""Offline review of the separate CI configuration and its exact JUnit guard."""
from pathlib import Path
import hashlib,json,subprocess,tempfile,textwrap
root=Path.cwd();repo=root/'work/milestone-builder';sha='89b75d4f2d590bac17c7249d2a2f6578eba412b1';path='.github/workflows/builder-compiler.yml'
raw=subprocess.check_output(['git','show',sha+':'+path],cwd=repo);text=raw.decode()
assert 'os: [ubuntu-latest, macos-latest]' in text and 'python: ["3.11", "3.12", "3.13"]' in text
assert 'persist-credentials: false' in text and 'contents: read' in text
assert '--confcutdir=tests/devcontext' in text and 'PYTEST_DISABLE_PLUGIN_AUTOLOAD: "1"' in text
assert "python -m pip install pytest 'jsonschema==4.23.0' 'markdown-it-py==3.0.0'" in text
assert "pip install -e" not in text and "push:" not in text
script=text.split("          python - <<'PY'\n",1)[1].split('\n          PY\n',1)[0]
script=textwrap.dedent(script)
fixtures=[('valid','<testsuites><testsuite tests="1" skipped="0" failures="0" errors="0"><testcase name="ok"/></testsuite></testsuites>',0),('empty','<testsuites><testsuite tests="0"/></testsuites>',1),('skipped_count','<testsuites><testsuite tests="1" skipped="1"><testcase name="skip"/></testsuite></testsuites>',1),('skipped_node','<testsuite tests="1"><testcase name="skip"><skipped/></testcase></testsuite>',1),('failure_node','<testsuite tests="1"><testcase name="bad"><failure/></testcase></testsuite>',1),('error_node','<testsuite tests="1"><testcase name="bad"><error/></testcase></testsuite>',1),('wrong_count','<testsuite tests="2"><testcase name="ok"/></testsuite>',1),('missing',None,1)]
results=[]
with tempfile.TemporaryDirectory(prefix='reviewer-ci-guard-') as temp:
 directory=Path(temp)
 for name,xml,expected in fixtures:
  report=directory/'builder-compiler-results.xml';report.unlink(missing_ok=True)
  if xml:report.write_text(xml)
  p=subprocess.run(['/usr/bin/env', 'python3','-c',script],cwd=directory,env={'PATH':'/usr/bin:/bin'},stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  assert (p.returncode==0)==(expected==0),(name,p.returncode)
  results.append({'fixture':name,'accepted':p.returncode==0})
unchanged=subprocess.check_output(['git','diff','--name-only','706a43ed11886452dbc5873b8a45c5343d8fdd04',sha,'--','sovereign-os/sovereign-os 3/devcontext','sovereign-os/sovereign-os 3/tests/devcontext'],cwd=repo,text=True)
assert not unchanged.strip()
record={'subject':'Separate CI configuration inspection; not a remote execution result','workflow_commit':sha,'workflow_path':path,'workflow_sha256':hashlib.sha256(raw).hexdigest(),'runtime_test_commit':'706a43ed11886452dbc5873b8a45c5343d8fdd04','runtime_tests_unchanged':True,'configured_jobs':6,'matrix':{'os':['ubuntu-latest','macos-latest'],'python':['3.11','3.12','3.13']},'triggers':'pull_request (including drafts), workflow_dispatch; no duplicate push trigger','permissions':'contents:read; checkout credentials not persisted','installed_dependencies':'test-only pytest, jsonschema4.23.0, markdown-it-py3.0.0; no production installation','vault_fixture_conftest_excluded':True,'automatic_third_party_pytest_plugins_disabled':True,'exact_junit_guard_fixtures':results,'remote_runs_executed':False,'verdict':'PASS for narrow configuration/guard inspection only; actual six-cell CI execution remains pending'}
(root/'work/milestone/review-builder-delta/workflow-inspection.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({'configured_jobs':6,'guard_fixtures':len(results),'actual_remote_runs':False}))
