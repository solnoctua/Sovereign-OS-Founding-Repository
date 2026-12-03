"""Separate remediation evidence; original finding and reproduction remain unchanged."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT/'milestone-launch-fix-review/sovereign-os/sovereign-os 3/scripts/sovereign-dev.py'
spec = importlib.util.spec_from_file_location('review_launcher_fix',SCRIPT)
launch=importlib.util.module_from_spec(spec);spec.loader.exec_module(launch)
results=[]
with tempfile.TemporaryDirectory(prefix='reviewer-launch-fix-') as temp:
    for index,(name,key) in enumerate([('NUL','synthetic\x00key'),('control','synthetic\x01key'),('DEL','synthetic\x7fkey'),('unicode','syntheticékey'),('surrogate','synthetic\udcffkey'),('space','synthetic key'),('valid_printable_ASCII','!synthetic~key')]):
        state=Path(temp)/str(index);state.mkdir(mode=0o700)
        events=[]
        launch.sys.stdin=type('SyntheticTerminal',(),{'isatty':lambda self:True})()
        launch.getpass.getpass=lambda _:key
        def stopped(_): events.append('stop')
        def started(options,directory,prepared):
            assert prepared[2]['OPENAI_API_KEY']==key
            events.append('start')
        launch.stop=stopped;launch.start=started
        out,err=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            status=launch.main(['restart','--state-dir',str(state),'--python',sys.executable,'--prompt-keys','openai'])
        if name=='valid_printable_ASCII':assert status==0 and events==['stop','start']
        else:assert status==1 and events==[]
        assert key not in out.getvalue()+err.getvalue()
        results.append({'case':name,'status':status,'events':events})
print(json.dumps({'source':'sovereign-os/sovereign-os 3/scripts/sovereign-dev.py @909c895610b04b369b84df1938b2c3c28a918f80','results':results,'F-1_disposition':'accepted fixed at909c895: malformed keys refused before stop/start; valid ASCII prepared key preserved exactly'},indent=2))
