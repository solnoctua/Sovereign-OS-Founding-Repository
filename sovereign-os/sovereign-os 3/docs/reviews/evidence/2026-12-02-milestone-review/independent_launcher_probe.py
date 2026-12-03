"""Review exact launcher preflight without signalling or binding any application."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import socket
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'milestone-launch-review/sovereign-os/sovereign-os 3/scripts/sovereign-dev.py'
spec = importlib.util.spec_from_file_location('review_launcher', SCRIPT)
launch = importlib.util.module_from_spec(spec); spec.loader.exec_module(launch)
results = []
with tempfile.TemporaryDirectory(prefix='reviewer-launcher-') as temp:
    for index, key in enumerate(['', 'invalid key', 'synthetic\x00key', 'synthetic-valid-key']):
        state = Path(temp) / str(index); state.mkdir(mode=0o700)
        events = []
        launch.getpass.getpass = lambda _: key
        launch.sys.stdin = type('SyntheticTerminal',(),{'isatty': lambda self: True})()
        launch.stop = lambda _: events.append('stop_called')
        def start(options, directory, prepared):
            events.append('start_called')
            try:
                # Real subprocess environment encoding, harmless executable, no network.
                subprocess.run(['/usr/bin/true'],env=prepared[2],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            except ValueError:
                events.append('subprocess_environment_rejected')
                raise
        launch.start = start
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = launch.main(['restart','--state-dir',str(state),'--python',sys.executable,'--prompt-keys','openai'])
        assert key not in (out.getvalue()+err.getvalue()) if key else True
        results.append({'case': ['empty','whitespace','embedded_nul','valid'][index], 'status':status, 'events':events})
assert results[0]['events'] == results[1]['events'] == []
assert results[2]['events'] == ['stop_called','start_called','subprocess_environment_rejected']
assert results[2]['status'] == 1
assert results[3]['status'] == 0
spec.loader.exec_module(launch)
with tempfile.TemporaryDirectory(prefix='reviewer-launcher-child-') as temp:
    root = Path(temp)
    child = root / 'synthetic_child.py'
    child.write_text('''import argparse,http.server,json,os,socket
p=argparse.ArgumentParser();p.add_argument("command");p.add_argument("token");p.add_argument("--fd",type=int);p.add_argument("--port",type=int);a=p.parse_args()
class Handler(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  body=json.dumps({"status":"ok","build_id":os.environ["SOVEREIGN_BUILD_ID"]}).encode();self.send_response(200);self.end_headers();self.wfile.write(body)
 def log_message(self,*args):pass
s=http.server.HTTPServer(("127.0.0.1",a.port),Handler,bind_and_activate=False);s.socket=socket.socket(fileno=a.fd);s.serve_forever()
''')
    launch.SCRIPT = child
    with socket.socket() as free:
        free.bind(('127.0.0.1',0)); launch.PORT = free.getsockname()[1]
    launch.sys.stdin = type('SyntheticTerminal',(),{'isatty': lambda self: True})()
    launch.getpass.getpass = lambda _: 'synthetic\x00key'
    state = root / 'state'
    options = ['--state-dir',str(state),'--python',sys.executable,'--port',str(launch.PORT)]
    out,err = io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
        assert launch.main(['start',*options]) == 0
        first = launch.read_process(state)
        assert launch.is_managed(first) and launch.ready(first)
        try:
            status = launch.main(['restart',*options,'--prompt-keys','openai'])
            assert status == 1
            stopped = not launch.is_managed(first)
            assert stopped and launch.read_process(state) is None
        finally:
            if launch.is_managed(first): launch.stop(state)
    assert 'synthetic' not in out.getvalue()+err.getvalue()
    real = {'synthetic_child_initially_ready':True,'restart_status':status,'original_managed_child_stopped':stopped,'replacement_process_record_absent':True,'port':launch.PORT}
print(json.dumps({'source':'sovereign-os/sovereign-os 3/scripts/sovereign-dev.py @e9926d97e070ec5b158db7a663cfa64e27e070f3','results':results,'real_disposable_child':real,'conclusion':'Embedded NUL passes prepare_start; restart terminates the previously ready synthetic child, then subprocess environment encoding rejects replacement launch.'},indent=2))
