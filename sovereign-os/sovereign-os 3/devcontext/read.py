"""Read inert pinned blobs and derive contiguous line/symbol windows."""
import ast
from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
from .common import BAD, CLASSES, Refused, cut, forbidden

@dataclass
class Window:
    source: object
    first: int
    last: int
    symbol: str|None
    span: tuple
    cls: str
    role: str='optional'
    obligations: list=field(default_factory=list)
    reasons: list=field(default_factory=list)
    tier: str|None=None
    score: int=0
    links: list=field(default_factory=list)
    @property
    def text(self): return '\n'.join(self.source.lines[self.first-1:self.last])
    @property
    def size(self): return len(self.text.encode())

@dataclass
class Source:
    path: str
    commit: str
    blob: str
    text: str
    root: str
    order: int=0
    anchored: bool=False
    def __post_init__(self):
        self.rel=self.path[len(self.root):] if self.path.startswith(self.root) else self.path
        self.lines=self.text.split('\n')
        if self.lines and self.lines[-1]=='': self.lines.pop()
        self.status=None; self.status_truncated=False
        front=False
        for i,line in enumerate(self.lines[:10]):
            if i==0 and line=='---': front=True; continue
            if front:
                if line=='---': front=False
                continue
            plain=re.sub('[*_`]','',line.removeprefix('- '))
            if plain.startswith('Status:'):
                self.status,self.status_truncated=cut(line,512);break
        self.tree=None
        if self.rel.endswith('.py'):
            try: self.tree=ast.parse(self.text,feature_version=(3,11))
            except (SyntaxError,ValueError,RecursionError,MemoryError): pass
        self.chunks=[]; self.definitions=[]
        if self.tree is not None: self.python_chunks()
        elif self.rel.endswith('.md'): self.markdown_chunks()
        elif self.rel.endswith('.toml'):
            starts=[i+1 for i,line in enumerate(self.lines) if re.match(r'^\[.+\]',line)]
            self.sections(starts)
        else:
            for i in range(1,len(self.lines)+1,60): self.add(i,min(i+59,len(self.lines)),None)
        self.windows=[]
        for first,last,symbol,cls in self.chunks:
            start=first; size=0
            for n in range(first,last+1):
                length=len(self.lines[n-1].encode())+(1 if n>start else 0)
                if size and size+length>2048:
                    self.windows.append(Window(self,start,n-1,symbol,(first,last),cls));start=n;size=0
                    length=len(self.lines[n-1].encode())
                size+=length
            if start<=last:self.windows.append(Window(self,start,last,symbol,(first,last),cls))

    def classify(self,line):
        p=self.rel
        if p=='CONSTITUTION.md':return CLASSES[0]
        if p=='docs/FOUNDER-DECISIONS.md':
            if self.lines[line-1].startswith('|') and not re.match(r'^\|[ -]+\|',self.lines[line-1]) and not self.lines[line-1].startswith('| Date |') and not self.lines[line-1].startswith('| Proposal |'):
                section=''
                for text in self.lines[:line]:
                    if text.startswith('## '):section=text[3:].strip()
                return 'binding_decision' if section=='Approved' else 'proposed_or_historical'
            return 'governance_doc'
        if p.startswith('docs/adr/'):return 'adr'
        if re.fullmatch(r'docs/reviews/[^/]+-findings\.json',p):return 'recorded_findings'
        if p.startswith('docs/reviews/'):return 'builder_record'
        if p=='docs/architecture/systems-registry.toml':return 'registry_fact'
        if p in {'AGENTS.md','CLAUDE.md','ARCHITECTURE.md','ROADMAP.md','docs/SECURITY-GATE.md','docs/DEVELOPMENT.md'} or re.fullmatch(r'docs/engineering/[^/]+\.md',p):return 'governance_doc'
        if self.status and re.sub('[*_`]','',self.status.removeprefix('- ')).split(':',1)[-1].strip().lower().startswith('proposed'):return 'proposed_or_historical'
        if p.startswith(('src/','evaluation/')):return 'source'
        if p.startswith('tests/'):return 'test'
        return 'other'

    def add(self,first,last,symbol=None):
        while first<=last and not self.lines[first-1].strip():first+=1
        while last>=first and not self.lines[last-1].strip():last-=1
        if first<=last:self.chunks.append((first,last,symbol,self.classify(first)))

    def python_chunks(self):
        def begin(n):return min([n.lineno]+[d.lineno for d in getattr(n,'decorator_list',[])])
        cursor=1
        for n in self.tree.body:
            if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):continue
            start,end=begin(n),n.end_lineno
            self.add(cursor,start-1);cursor=end+1
            self.definitions.append((n.name,start,end))
            if isinstance(n,ast.ClassDef):
                members=[x for x in n.body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
                pos=start
                for member in members:
                    a,b=begin(member),member.end_lineno
                    self.add(pos,a-1,n.name);self.add(a,b,n.name+'.'+member.name)
                    self.definitions.append((n.name+'.'+member.name,a,b));pos=b+1
                self.add(pos,end,n.name)
            else:self.add(start,end,n.name)
        self.add(cursor,len(self.lines))

    def sections(self,starts):
        points=sorted(set([1]+starts))
        for a,b in zip(points,points[1:]+[len(self.lines)+1]):
            name=self.lines[a-1] if a in starts else None
            self.add(a,b-1,name)

    def markdown_chunks(self):
        starts=[]; fenced=None
        for i,line in enumerate(self.lines,1):
            m=re.match(r'^ {0,3}(`{3,}|~{3,})',line)
            if m:
                run=m.group(1)
                if fenced is None:fenced=run
                elif run[0]==fenced[0] and len(run)>=len(fenced):fenced=None
                continue
            if fenced is None and re.match(r'^#{1,6} ',line):starts.append(i)
            if self.rel=='docs/FOUNDER-DECISIONS.md' and line.startswith('|'):starts.extend([i,i+1])
        points=sorted(set([1]+[n for n in starts if n<=len(self.lines)]))
        for a,b in zip(points,points[1:]+[len(self.lines)+1]):
            name=re.sub(r'^#{1,6} ','',self.lines[a-1]) if re.match(r'^#{1,6} ',self.lines[a-1]) else None
            self.add(a,b-1,name)

    def outline(self):
        entries=self.definitions if self.tree is not None else [(s,a,b) for a,b,s,_ in self.chunks if s]
        shown=[];trunc=0
        for name,a,b in entries[:200]:
            name,t=cut(name,256);trunc+=t;shown.append([name,a,b])
        return dict(entries=shown,omitted=max(0,len(entries)-200),names_truncated=trunc)

    def span_windows(self,first,last):
        # Required line spans preserve exact user-selected boundaries.
        result=[];pos=first;size=0
        for n in range(first,last+1):
            length=len(self.lines[n-1].encode())+(1 if n>pos else 0)
            if size and size+length>2048:
                result.append(Window(self,pos,n-1,None,(first,last),self.classify(pos)));pos=n;size=0
            size+=len(self.lines[n-1].encode())+(1 if n>pos else 0)
        if pos<=last:result.append(Window(self,pos,last,None,(first,last),self.classify(pos)))
        return result

class Reader:
    def __init__(self,git,target,candidate=None):
        self.git=git;self.sources=[];self.all_paths={};self.excluded={k:0 for k in ('symlink_or_submodule','unsafe_path','forbidden_path','oversized','binary','possible_secret')}
        self.bytes=0;self.blobs={}
        tree=git.tree(target)
        names={x[0] for x in tree}
        roots=[p[:-len('AGENTS.md')] for p in names if p.endswith('AGENTS.md') and p[:-len('AGENTS.md')]+'docs/SECURITY-GATE.md' in names]
        if len(roots)!=1:raise Refused(3,'A unique project root is required.')
        self.root=roots[0]
        self.load(target,tree,0)
        self.target=target;self.candidate=candidate;self.changes=[];self.merge_base=None
        if candidate:
            bases=git.text('merge-base','--all',target,candidate).splitlines()
            if len(bases)!=1:raise Refused(3,'A unique merge base is required.')
            self.merge_base=bases[0]
            def changed(a,b):
                raw=git.run('diff-tree','-r','-z','--no-renames','--name-status','--no-textconv','--no-ext-diff',a,b)[0].split(b'\0')
                return [(raw[i].decode(),raw[i+1].decode('utf-8',errors='surrogateescape')) for i in range(0,len(raw)-1,2)]
            modifications=changed(self.merge_base,candidate)
            if len(modifications)>100:raise Refused(4,'Candidate path limit exceeded.')
            theirs={p for _,p in changed(self.merge_base,target)}
            candidate_tree=git.tree(candidate)
            self.load(candidate,[e for e in candidate_tree if e[0] in {p for _,p in modifications}],1)
            from difflib import SequenceMatcher
            old={p:(mode,blob,size) for p,mode,blob,size in git.tree(self.merge_base)}
            for status,p in modifications:
                if self.unsafe(p) or forbidden(p):raise Refused(6,'Candidate change metadata failed disclosure.')
                new=self.find(p,candidate);lines=new.lines if new else []
                before=[]
                if p in old and old[p][0] in ('100644','100755') and old[p][2]<=262144:
                    try:before=self.blob(old[p][1]).decode().split('\n');before=before[:-1] if before and before[-1]=='' else before
                    except UnicodeError:pass
                ranges=[[j+1,k] for op,_,_,j,k in SequenceMatcher(None,before,lines,autojunk=False).get_opcodes() if op in ('replace','insert')]
                self.changes.append(dict(path=p,status=status,changed=ranges[:20],ranges_omitted=max(0,len(ranges)-20),both_changed=p in theirs))
        self.history=set(git.text('rev-list',target,*([candidate] if candidate else [])).splitlines())

    def unsafe(self,path):
        try:return len(path.encode('utf-8'))>512 or bool(BAD.search(path))
        except UnicodeError:return True

    def blob(self,oid):
        if oid not in self.blobs:
            raw=self.git.run('cat-file','blob',oid,limit=300*1024)[0]
            self.bytes+=len(raw)
            if self.bytes>64*1024*1024:raise Refused(5,'Blob byte limit reached.')
            self.blobs[oid]=raw
        return self.blobs[oid]

    def load(self,commit,entries,order):
        for path,mode,oid,size in entries:
            self.all_paths[(commit,path)]=True
            reason=None
            if mode not in ('100644','100755'):reason='symlink_or_submodule'
            elif self.unsafe(path):reason='unsafe_path'
            elif forbidden(path):reason='forbidden_path'
            elif size>262144:reason='oversized'
            if reason:self.excluded[reason]+=1;continue
            raw=self.blob(oid)
            try:
                text=raw.decode('utf-8')
                if '\0' in text:raise UnicodeError
            except UnicodeError:self.excluded['binary']+=1;continue
            self.sources.append(Source(path,commit,oid,text,self.root,order))

    def find(self,path,commit=None):
        return next((s for s in self.sources if s.path==path and (commit is None or s.commit==commit)),None)

    def project(self,path,commit=None):return self.find(self.root+path,commit or self.target)

    def governance_path(self,path):
        """Governance/core are always target-pinned, even in candidate mode."""
        rel=path[len(self.root):] if path.startswith(self.root) else path
        return (path in {'AGENTS.md','CLAUDE.md','.github/CODEOWNERS'}
                or rel in {'AGENTS.md','CLAUDE.md','CONSTITUTION.md','ARCHITECTURE.md','ROADMAP.md',
                           'docs/FOUNDER-DECISIONS.md','docs/SECURITY-GATE.md','docs/DEVELOPMENT.md',
                           'docs/architecture/systems-registry.toml'}
                or rel.startswith('docs/adr/') or bool(re.fullmatch(r'docs/engineering/[^/]+\.md',rel)))

    def item_source(self,path):
        # A deleted, symlinked or otherwise unreadable candidate path has no
        # item source. Never resurrect its target version as a fallback.
        changed=self.candidate and any(c['path']==path for c in self.changes)
        commit=self.candidate if changed and not self.governance_path(path) else self.target
        return self.find(path,commit)

    def item_sources(self):
        return [s for s in self.sources if self.item_source(s.path) is s]
