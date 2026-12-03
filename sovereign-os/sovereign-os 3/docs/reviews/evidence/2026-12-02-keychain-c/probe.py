"""Independent native wire probes. Compile production; execute only fake target."""
from pathlib import Path
import subprocess, json, hashlib, tempfile, random, sys
source=Path(sys.argv[1]).resolve()
out=Path(__file__).parent
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin'}
flags=['/usr/bin/xcrun','clang','-std=c11','-fno-modules','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations','-framework','Security','-framework','CoreFoundation']
H=b'SOVEREIGN-KEYCHAIN/1\n'
results=[]
with tempfile.TemporaryDirectory(prefix='sovereign-independent-native-') as folder:
    prod=Path(folder)/'production'; fake=Path(folder)/'fake'
    for target,extra in ((prod,[]),(fake,['-DSOVEREIGN_PROTOCOL_TESTING'])):
        r=subprocess.run(flags+extra+[str(source),'-o',str(target)],capture_output=True,env=ENV,timeout=30)
        assert r.returncode==0,'compile failed'
        results.append({'check':target.name+'_compile','sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'executed':target==fake})
    symbols=subprocess.run(['/usr/bin/nm','-u',str(fake)],capture_output=True,env=ENV,check=True,timeout=5).stdout
    assert not any(prefix in symbols for prefix in (b'_SecItem',b'_SecAccess',b'_SecKeychain',b'_SecACL'))
    results.append({'check':'fake_excludes_keychain_operations','pass':True})
    # Distinct corpus: every forbidden secret byte, every invalid provider byte,
    # byte-for-byte short reads through the real pipe, and one coalesced second request.
    invalid=[H+b'STORE\nopenai\nleft'+bytes([i])+b'right\n' for i in [*range(33),*range(127,256)]]
    invalid += [H+b'LOAD\nopenai'+bytes([i])+b'\n' for i in range(256)]
    invalid += [H+b'LOAD\nopenai\n'+H+b'LOAD\nopenai\n', H+b'STORE\nopenai\n'+b'x'*8192+b'\n']
    for index, request in enumerate(invalid):
        (out/"progress.json").write_text(json.dumps({"case_index":index,"request_bytes":len(request)}))
        r=subprocess.run([str(fake)],input=request,capture_output=True,env=ENV,timeout=10)
        assert (r.returncode,r.stdout,r.stderr)==(1,H+b'ERROR\ninvalid_request\n',b''),'invalid accepted'
    results.append({'check':'independent_invalid_corpus','cases':len(invalid),'pass':True})
    p=subprocess.Popen([str(fake)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=ENV)
    try:
        for b in H+b'STORE\nopenai\nsynthetic-fragmented\n':
            p.stdin.write(bytes([b]));p.stdin.flush()
        p.stdin.close(); p.wait(timeout=2)
        assert (p.returncode,p.stdout.read(),p.stderr.read())==(0,H+b'STORED\n',b'')
        results.append({'check':'fragmented_pipe_request','pass':True})
    finally:
        if p.poll() is None:p.kill();p.wait()
        p.stdout.close();p.stderr.close()
record={'head':'2faf5bf4cf1558081720f0a0707de9fbcd5d897c','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'results':results,'limitations':['Only native fake execution; no actual Security.framework calls or persisted ACL, prompt, cancellation or custody verification.','Production binary compiled and hashed only, never executed.']}
(out/'results.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({'checks':len(results),'invalid_cases':len(invalid),'production_executed':False,'pass':True}))
