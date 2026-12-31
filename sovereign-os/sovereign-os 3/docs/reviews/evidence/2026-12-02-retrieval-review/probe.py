import hashlib, json, sys, tempfile
from pathlib import Path
from evaluation.retrieval import harness
from evaluation.retrieval.__main__ import main
from sovereign import providers
providers.generate=lambda *a,**k: (_ for _ in ()).throw(AssertionError('unexpected provider'))
corpus={'records':[{'id':'a','at':'2026-01-01','text':'Aster engine has four synthetic cycles.'}], 'claims':[], 'families':[]}
queries={'queries':[
 {'id':'known','question':'Aster engine cycles','tags':['fact'],'expected':[{'id':'a','local':'evidence'}],'acceptable':[]},
 {'id':'absent','question':'Aster orbit launch date','tags':['absent'],'expected':[],'acceptable':[],'no_relevant_source':True}]}
raw=tuple(json.dumps(x).encode() for x in (corpus,queries,{'groups':[]}))
i=harness.Inputs(raw); r=harness.evaluate(i); s=r['retrievers']['baseline']['summary']
assert s['mrr']==1 and s['ranking_queries']==1
for b in ('local','cloud'):
 assert s[b]['no_relevant_source']['false_admission_items']==1
 assert s[b]['no_relevant_source']['false_admission_rate']==1
assert r['inputs_sha256']==i.fingerprint()
# Input records remain immutable and no evaluation query was copied into the corpus.
assert json.loads(raw[0])==corpus and r['corpus']['records']==1
with tempfile.TemporaryDirectory() as d:
 p=Path(d).resolve(); files=[]
 for name,b in zip(harness.INPUT_NAMES,raw):
  f=p/name;f.write_bytes(b);files.append(f)
 out=p/'out'; a=['--corpus',str(files[0]),'--queries',str(files[1]),'--aliases',str(files[2]),'--output-dir',str(out)]
 assert main(a)==0
 before={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in out.iterdir()}
 assert main(a+['--check'])==0
 assert main(a)==2
 assert before=={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in out.iterdir()}
 assert out.stat().st_mode & 0o077 ==0
 assert all(f.stat().st_mode&0o077==0 for f in out.iterdir())
print('PASS: independent two-case mixed oracle, false admissions, frozen hashes, no ingestion/provider call, readonly check, no overwrite, private output modes')
