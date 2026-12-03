"""The only subprocess boundary: bounded local Git plumbing, never a shell."""
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import time
from .common import Refused

class Git:
    def __init__(self, repo):
        self.repo=Path(repo).resolve(); self.deadline=time.monotonic()+120
        self.tree_cache={}; self.tree_entries=0
        self.env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='', GIT_NO_REPLACE_OBJECTS='1',
            GIT_NO_LAZY_FETCH='1', LC_ALL='C')
        self.prefix=['git','-C',str(self.repo),'--no-pager','--no-replace-objects',
            '-c','protocol.allow=never','-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',
            '-c','diff.external=','-c','core.pager=cat']

    def run(self, *args, limit=8*1024*1024, allow=(0,)):
        remaining=min(30,self.deadline-time.monotonic())
        if remaining<=0: raise Refused(5,'Git run time limit reached.')
        try:
            p=subprocess.Popen(self.prefix+list(args),env=self.env,stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
            buffers={p.stdout:bytearray(),p.stderr:bytearray()}
            sel=selectors.DefaultSelector()
            for pipe in buffers: sel.register(pipe,selectors.EVENT_READ)
            end=time.monotonic()+remaining
            try:
                while sel.get_map():
                    if time.monotonic()>=end: raise Refused(5,'Git call time limit reached.')
                    for key,_ in sel.select(min(.1,max(0,end-time.monotonic()))):
                        data=os.read(key.fd,65536)
                        if not data: sel.unregister(key.fileobj); continue
                        b=buffers[key.fileobj]; b.extend(data)
                        if len(b)>limit: raise Refused(5,'Git output limit reached.')
                code=p.wait(timeout=max(.001,end-time.monotonic()))
            finally:
                sel.close()
                if p.poll() is None:
                    os.killpg(p.pid,signal.SIGKILL); p.wait()
                for pipe in buffers: pipe.close()
            if code not in allow: raise Refused(3,'Git input could not be resolved.')
            return bytes(buffers[p.stdout]),code
        except Refused: raise
        except (OSError,subprocess.SubprocessError): raise Refused(5,'Git invocation failed.') from None

    def text(self,*args,**kw):
        return self.run(*args,**kw)[0].decode('utf-8',errors='strict').strip()

    def preflight(self):
        version=self.text('--version'); match=re.search(r'(\d+)\.(\d+)',version)
        if not match or tuple(map(int,match.groups()))<(2,24): raise Refused(5,'Git 2.24 or later is required.')
        if self.text('rev-parse','--is-shallow-repository')!='false': raise Refused(5,'Shallow repository refused.')
        config=self.text('config','--get-regexp',r'extensions\.partialclone|remote\..*\.promisor|remote\..*\.partialclonefilter',allow=(0,1))
        if config: raise Refused(5,'Promisor or partial repository refused.')
        for name in ('objects/info/alternates','objects/info/http-alternates','info/grafts'):
            p=Path(self.text('rev-parse','--git-path',name))
            if not p.is_absolute(): p=self.repo/p
            if p.exists() and (name=='info/grafts' or p.stat().st_size): raise Refused(5,'Alternate or grafted repository refused.')
        packs=Path(self.text('rev-parse','--git-path','objects/pack'))
        if not packs.is_absolute(): packs=self.repo/packs
        if packs.exists() and any(packs.glob('*.promisor')): raise Refused(5,'Promisor pack refused.')
        bare=self.text('rev-parse','--is-bare-repository')=='true'
        dirty=False
        if not bare:
            _,code=self.run('diff-index','--quiet','--no-ext-diff','--no-textconv','HEAD','--',allow=(0,1))
            dirty=code==1 or bool(self.run('ls-files','--others','--exclude-standard','-z')[0])
        common=Path(self.text('rev-parse','--git-common-dir'))
        if not common.is_absolute(): common=self.repo/common
        # Only names/counts of replace refs are observations, never object content.
        replace_names={'refs/replace/'+p.name for p in (common/'refs/replace').glob('*') if p.is_file()}
        packed=common/'packed-refs'
        if packed.is_file():
            if packed.stat().st_size>8*1024*1024: raise Refused(5,'Git metadata limit reached.')
            replace_names.update(line.split(b' ',1)[1].decode('ascii',errors='replace') for line in packed.read_bytes().splitlines() if b' refs/replace/' in line)
        return dict(working_tree='none' if bare else 'dirty' if dirty else 'clean',
            repository_kind='bare' if bare else 'work_tree',
            git_version=re.sub(r'[^ !#-\[\]-_a-~]','?',version)[:64],
            replace_refs_ignored=min(len(replace_names),999999),preflight='passed')

    def resolve(self,rev):
        sha=self.text('rev-parse','--verify','--end-of-options',rev+'^{commit}')
        if not re.fullmatch('[a-f0-9]{40}',sha): raise Refused(3,'A full SHA-1 commit is required.')
        return sha

    def tree(self,commit):
        if commit in self.tree_cache:return self.tree_cache[commit]
        raw=self.run('ls-tree','-r','-z','-l','--full-tree',commit)[0]
        entries=[x for x in raw.split(b'\0') if x]
        self.tree_entries += len(entries)
        if self.tree_entries>5000: raise Refused(5,'Tree entry limit reached.')
        result=[]
        for entry in entries:
            meta,path=entry.split(b'\t',1); mode,kind,oid,size=meta.split()
            result.append((path.decode('utf-8',errors='surrogateescape'),mode.decode(),oid.decode(),None if size==b'-' else int(size)))
        self.tree_cache[commit]=result
        return result
