"""Deterministic anchors, evidence obligations and bounded lexical discovery."""
import ast
import fnmatch
import json
from pathlib import PurePosixPath
import re
import shlex
from .common import CLASSES, Refused, SECRET, cut, issue_refs, name_matches, terms

class Selection:
    def __init__(self,reader,task,parameters):
        self.r=reader;self.task=task;self.p=parameters;self.missing=[];self.obligations=[];self.selected=[];self.required=set();self.findings=[];self.test_records=[];self.conflicts=[]
        self.terms_all=terms(task);self.terms=self.terms_all[:64];self.anchors=[]
        self.overflow={k:0 for k in ('findings','conflicts','missing','test_files','test_names')}
        self.records=[]
        for s in reader.sources:
            if s.order==0 and re.fullmatch(r'docs/reviews/[^/]+-findings\.json',s.rel):
                try:
                    data=json.loads(s.text)
                    if not isinstance(data,dict) or not isinstance(data.get('findings'),list):raise ValueError
                    records=data['findings']
                    required=('id','severity','confidence','status')
                    if any(not isinstance(f,dict) or any(not isinstance(f.get(k),str) for k in required) or f.get('independent_disposition') is not None and not isinstance(f['independent_disposition'],str) for f in records):raise ValueError
                    if len({f['id'] for f in records})!=len(records):raise ValueError
                    self.records.extend((s,f) for f in records)
                except (ValueError,TypeError,RecursionError,MemoryError):self.absent(s.path,'unreadable')
        self.resolve_anchors()
        self.core()
        self.anchor_obligations()
        self.codeowners()
        self.discover_findings();self.discover_tests()
        self.optional()
        self.discover_conflicts()

    def absent(self,what,reason):self.missing.append(dict(what=cut(what,512)[0],reason=reason))
    def obligation(self,kind,anchor=None):
        o=dict(id='M'+str(len(self.obligations)+1),kind=kind,anchor=anchor,windows=[],sources=[])
        self.obligations.append(o);return o
    def require(self,o,windows=(),sources=(),core=False):
        for s in sources:
            if s not in o['sources']:o['sources'].append(s)
        for w in windows:
            if SECRET.search(w.text) or SECRET.search(w.source.path) or SECRET.search(w.symbol or '') or SECRET.search(w.source.status or ''):raise Refused(6,'Mandatory evidence failed disclosure.')
            # Deduplicate equal exact windows without losing obligations.
            existing=next((x for x in self.selected if x.source is w.source and x.first==w.first and x.last==w.last),None)
            if existing is None:
                w.role='core' if core else 'required';w.tier=None
                w.reasons=['core:'+o['kind'] if core else 'anchor:'+str(o['anchor'])]
                self.selected.append(w);existing=w
            if core:existing.role='core'
            if o['id'] not in existing.obligations:existing.obligations.append(o['id'])
            if existing not in o['windows']:o['windows'].append(existing)
            if w.source not in o['sources']:o['sources'].append(w.source)
        self.check_mandatory()

    def check_mandatory(self):
        core=sum(w.size for w in self.selected if w.role=='core');total=sum(w.size for w in self.selected)
        if core>self.p['core_bytes'] or total>self.p['max_output_bytes']-8192 or len(self.selected)>self.p['max_items']:
            raise Refused(4,f'Mandatory evidence exceeds limits: {total} bytes, {len(self.selected)} items; core {core} bytes.')

    def path_targets(self,value):
        paths={p for _,p in self.r.all_paths}
        for candidate in (self.r.root+value,value):
            if candidate in paths:return [candidate]
        return sorted(p for p in paths if p.endswith('/'+value))

    def resolve_anchors(self):
        candidates=[]
        tokens=[]
        for m in re.finditer(r'`([^`]+)`|\S+',self.task):
            quoted=m.group(1) is not None
            v=m.group(1) if quoted else m.group(0).lstrip('([{<"\'')
            v=v.rstrip(')]}>"\',;:.!?') if not v.endswith('()') else v
            tokens.append((m.start(),m.end(),v,quoted))
        for a,b,v,quoted in tokens:
            kind=None;targets=[]
            span=re.fullmatch(r'(.+):(\d+)(?:-(\d+))?',v)
            if span and ('/' in span[1] or re.search(r'\.[A-Za-z0-9]{2,10}$',span[1])):
                kind='span';first=int(span[2]);last=int(span[3] or span[2])
                for p in self.path_targets(span[1]):
                    s=self.r.item_source(p)
                    if s and 1<=first<=last<=len(s.lines):targets.append(f'{p}:{first}-{last}')
            elif '/' in v or re.search(r'\.[A-Za-z0-9]{2,10}$',v):
                targets=self.path_targets(v)
                if targets or '/' in v:kind='path'
            if kind is None:
                name=v[:-2] if v.endswith('()') else v
                eligible=bool(re.fullmatch(r'[A-Za-z_]\w*(?:\.\w+)*',name)) and (quoted or v.endswith('()') or re.match(r'[A-Z]\w*\.',v) or '_' in name)
                if eligible:
                    for s in self.r.item_sources():
                        if not s.path.startswith(self.r.root):continue
                        for symbol,_,_ in s.definitions:
                            if symbol==name or '.' not in name and symbol.rsplit('.',1)[-1]==name:targets.append(s.path+':'+symbol)
                    if targets or quoted or v.endswith('()') or re.match(r'[A-Z]\w*\.',v):kind='symbol'
            if kind:candidates.append((a,b,kind,v,sorted(set(targets))))
        for kind,pattern in [('adr',r'(?<![\w-])ADR-\d{4}(?![\w-])'),('finding',r'(?<![\w-])F-\d+(?![\w-])'),('commit',r'(?<![a-z0-9])[a-f0-9]{7,40}(?![a-z0-9])')]:
            for m in re.finditer(pattern,self.task):
                v=m.group();targets=[]
                if kind=='adr':targets=sorted(s.path for s in self.r.sources if s.order==0 and re.match(r'docs/adr/'+v[4:]+r'-[^/]+\.md$',s.rel))
                elif kind=='finding':targets=sorted(set(s.path+':'+v for s,f in self.records if f['id']==v))
                else:
                    if not re.search('[a-f]',v):continue
                    targets=sorted(sha for sha in self.r.history if sha.startswith(v))
                candidates.append((m.start(),m.end(),kind,v,targets))
        blank=re.sub(r'https?://\S+|\]\([^)]*\)',lambda m:' '*len(m.group()),self.task)
        for m in re.finditer(r'(?:(?<=^)|(?<=[\s(\[]))#(\d+)(?![\w-])',blank):
            v='#'+m[1];found=any(v in issue_refs(s.text) for s in self.r.sources)
            candidates.append((m.start(),m.end(),'issue_or_pr',v,[v] if found else []))
        rank={k:i for i,k in enumerate(['span','path','symbol','adr','finding','issue_or_pr','commit'])}
        end=-1
        for a,b,kind,v,targets in sorted(candidates,key=lambda x:(x[0],-(x[1]-x[0]),rank[x[2]])):
            if a<end:continue
            end=b
            if any(z['kind']==kind and z['value']==v for z in self.anchors):continue
            n=len(targets)
            self.anchors.append(dict(kind=kind,value=v,resolution='unresolved' if not n else 'resolved' if n==1 else 'ambiguous',targets=targets[:8],target_count=n))
            if not n:self.absent(v,'unresolved')
            elif n>4:self.absent(v,'ambiguous')
            if kind=='issue_or_pr':self.absent(v,'outside_v1_scope')
        if len(self.anchors)>32:raise Refused(2,'At most 32 anchors are allowed.')

    def core(self):
        s=self.r.project('AGENTS.md')
        if s is None:raise Refused(3,'Project agent instructions are missing.')
        match=next(((a,b) for a,b,name,_ in s.chunks if name=='Read before consequential work'),None)
        if match is None:raise Refused(3,'Required agent instruction section is missing.')
        self.require(self.obligation('agents'),s.span_windows(*match),core=True)
        s=self.r.project('docs/SECURITY-GATE.md')
        n=next((i for i,l in enumerate(s.lines,1) if 'Current status:' in l),None) if s else None
        if n is None:raise Refused(3,'Security Gate status is missing.')
        self.require(self.obligation('security_gate'),s.span_windows(n,n),core=True)
        s=self.r.project('docs/engineering/BUILD-AND-INTEGRATION-PLAN.md')
        n=next((i for i,l in enumerate(s.lines,1) if l.startswith('**Authority order:**')),None) if s else None
        self.authority=None
        if n:
            o=self.obligation('authority_order');self.require(o,s.span_windows(n,n),core=True)
            value=s.lines[n-1].split('**Authority order:**',1)[1].strip().split('. ',1)[0]
            self.authority=(o,[part.strip() for part in value.split(' → ')][:16])
        else:self.absent('authority_order','not_found')

    def register_rows(self,adr):
        s=self.r.project('docs/FOUNDER-DECISIONS.md')
        if not s:return []
        return [(s,i) for i,l in enumerate(s.lines,1) if l.startswith('|') and re.search(r'(?<![\w-])'+re.escape(adr)+r'(?![\w-])',l)]

    def anchor_obligations(self):
        for anchor in self.anchors:
            kind=anchor['kind'];v=anchor['value']
            if kind in ('commit','issue_or_pr') or not 1<=anchor['target_count']<=4:continue
            for target in anchor['targets']:
                o=self.obligation(kind,v)
                if kind=='finding':
                    path,fid=target.rsplit(':',1);s=self.r.find(path,self.r.target)
                    self.require(o,sources=[s]);continue
                if kind=='symbol':path,name=target.rsplit(':',1)
                elif kind=='span':path,line_range=target.rsplit(':',1)
                else:path=target
                s=self.r.item_source(path)
                if s is None:raise Refused(4,'An anchored path is unreadable.')
                self.required.add(s.path)
                if kind=='path':s.anchored=True;self.require(o,sources=[s])
                elif kind=='span':
                    first,last=map(int,line_range.split('-'));self.require(o,s.span_windows(first,last))
                elif kind=='symbol':
                    span=next((a,b) for sym,a,b in s.definitions if sym==name)
                    windows=[w for w in s.windows if w.first>=span[0] and w.last<=span[1]]
                    self.require(o,windows)
                elif kind=='adr':
                    self.require(o,sources=[s])
                    for reg,i in self.register_rows(v):
                        self.require(o,reg.span_windows(i,i),core=True)
                        for w in o['windows']:
                            w.reasons=['core:register_row:'+v]
        if self.r.candidate:
            o=self.obligation('candidate')
            self.required.update(c['path'] for c in self.r.changes)
            for change in self.r.changes:
                s=self.r.item_source(change['path'])
                if s:self.require(o,sources=[s])

    def codeowners(self):
        if not self.required:return
        s=self.r.find('.github/CODEOWNERS',self.r.target)
        if s is None:self.absent('.github/CODEOWNERS','not_found');return
        lines=[]
        for i,line in enumerate(s.lines,1):
            if not line.strip() or line.lstrip().startswith('#'):continue
            pattern=line.split()[0]
            # CODEOWNERS paths can escape spaces. Reassemble before owner tokens.
            pattern=re.split(r'\s+@',line,1)[0].strip().replace('\\ ',' ')
            if pattern.startswith('!') or '[' in pattern:continue # unsupported by GitHub CODEOWNERS
            if any(owner_matches(pattern,p) for p in self.required):lines.append(i)
        if lines:
            o=self.obligation('codeowners')
            for i in lines:self.require(o,s.span_windows(i,i),core=True)

    def discover_findings(self):
        mandatory={a['value'] for a in self.anchors if a['kind']=='finding' and 1<=a['target_count']<=4}
        rows=[]
        for s,f in self.records:
            required=f['id'] in mandatory
            score=len(set(terms(str(f.get('title',''))+' '+str(f.get('summary',''))))&set(self.terms))
            if required or score:rows.append((not required,-score,s.path,f['id'],s,f))
        rows.sort(key=lambda x:x[:4])
        if sum(not x[0] for x in rows)>20:raise Refused(4,'Mandatory finding limit exceeded.')
        for _,_,_,_,s,f in rows:
            required=f['id'] in mandatory
            if SECRET.search(json.dumps(f,ensure_ascii=False)) or SECRET.search(s.path):
                if required:raise Refused(6,'Mandatory finding failed disclosure.')
                self.r.excluded['possible_secret']+=1;continue
            if len(self.findings)>=20:self.overflow['findings']+=1;continue
            record=dict(source=s,attribution='recorded; ownership not verified',mandatory=required,truncated=False)
            for key in ('id','severity','confidence','status','independent_disposition'):
                value=f.get(key)
                if value is None and key=='independent_disposition':record[key]=None
                else:
                    record[key],truncated=cut(str(value if value is not None else ''),256)
                    record['truncated']|=truncated
            self.findings.append(record)

    def discover_tests(self):
        modules={s.rel[4:-3].replace('/','.') for s in self.r.item_sources() if s.path in self.required and s.rel.startswith('src/') and s.rel.endswith('.py')}
        wanted=set(self.terms)
        for a in self.anchors:
            if a['kind']=='symbol':wanted.update(terms(a['value'].removesuffix('()').rsplit('.',1)[-1]))
        results=[]
        for s in self.r.item_sources():
            if not s.rel.startswith('tests/') or s.tree is None:continue
            imports=set()
            for n in ast.walk(s.tree):
                if isinstance(n,ast.Import):imports.update(x.name for x in n.names)
                if isinstance(n,ast.ImportFrom):
                    imports.add(n.module or '');imports.update((n.module+'.' if n.module else '')+x.name for x in n.names)
            if not modules&imports:continue
            names=[name for name,_,_ in s.definitions if re.fullmatch(r'(?:Test\w*\.)?test\w*',name) and set(terms(name))&wanted]
            if names:results.append((s,sorted(names)))
        results.sort(key=lambda x:(-len(x[1]),x[0].path))
        total=0
        for s,names in results:
            if len(self.test_records)>=20:self.overflow['test_files']+=1;self.overflow['test_names']+=len(names);continue
            kept=names[:min(30,60-total)]
            self.overflow['test_names']+=len(names)-len(kept)
            if kept:
                record=dict(source=s,names=[cut(n,256)[0] for n in kept],command='python -m pytest -q '+shlex.quote(s.rel))
                if SECRET.search(json.dumps({k:v for k,v in record.items() if k!='source'},ensure_ascii=False)):self.r.excluded['possible_secret']+=1;continue
                self.test_records.append(record);total+=len(kept)

    def discover_conflicts(self):
        adrs={a['value'] for a in self.anchors if a['kind']=='adr'}
        for w in self.selected:
            adrs.update(re.findall(r'ADR-\d{4}',w.text))
        for adr in sorted(adrs):
            s=next((s for s in self.r.sources if s.order==0 and s.rel.startswith('docs/adr/'+adr[4:]+'-')),None)
            if not s or not s.status:continue
            keyword=re.search(r'\b(proposed|accepted|approved|confirmed|superseded|rejected|deprecated)\b',re.sub('[*_`]','',s.status).lower())
            rows=self.register_rows(adr)
            relevant=[(reg,i) for reg,i in rows if 'amendment' not in reg.lines[i-1].lower()]
            approved=[(reg,i) for reg,i in relevant if reg.classify(i)=='binding_decision']
            others=[(reg,i) for reg,i in relevant if reg.classify(i)!='binding_decision']
            if keyword and (keyword[1]=='proposed' and approved or keyword[1] in ('accepted','approved','confirmed') and others and not approved):
                n=next(i for i,l in enumerate(s.lines,1) if l==s.status or cut(l,512)[0]==s.status)
                sides=[dict(source=s,lines=[n,n])]+[dict(source=reg,lines=[i,i]) for reg,i in relevant]
                self.conflicts.append(dict(kind='decision_status',summary='Recorded status differs for '+adr,sides=sides[:16],sides_total=len(sides),resolution='not reconciled'))
        if len(self.conflicts)>20:self.overflow['conflicts']=len(self.conflicts)-20;self.conflicts=self.conflicts[:20]

    def optional(self):
        selected={(w.source.path,w.source.commit,w.first,w.last) for w in self.selected}
        candidates=[]
        for s in self.r.item_sources():
            for w in s.windows:
                if (s.path,s.commit,w.first,w.last) in selected:continue
                links=[]
                if s.path in self.required:links.append('required_path')
                for a in self.anchors:
                    if not a['target_count']:continue
                    value=a['value'];hit=False
                    if a['kind'] in ('adr','finding'):hit=bool(re.search(r'(?<![\w-])'+re.escape(value)+r'(?![\w-])',w.text))
                    elif a['kind']=='issue_or_pr':hit=value in issue_refs(w.text)
                    elif a['kind']=='symbol':hit=bool(re.search(r'\b'+re.escape(value.removesuffix('()').rsplit('.',1)[-1])+r'\b',w.text))
                    if hit:links.append('anchor:'+value)
                if s.order and any(c['path']==s.path and any(w.first<=b and w.last>=a for a,b in c['changed']) for c in self.r.changes):links.append('candidate_change')
                for term in name_matches(self.terms,PurePosixPath(s.path).stem):links.append('path_term:'+term)
                if s.tree is not None and w.symbol:
                    for term in name_matches(self.terms,w.symbol.rsplit('.',1)[-1]):links.append('name_term:'+term)
                w.links=sorted(set(links));w.score=len(set(terms(w.text+' '+(w.symbol or '')))&set(self.terms))
                if not w.links and not w.score:continue
                w.tier='linked' if w.links else 'related'
                w.reasons=w.links+(['terms:'+','.join(sorted(set(terms(w.text+' '+(w.symbol or '')))&set(self.terms)))] if w.score else [])
                if w.size>2048:continue
                if any(SECRET.search(value or '') for value in (w.text,s.path,w.symbol,s.status)):
                    self.r.excluded['possible_secret']+=1;continue
                candidates.append(w)
        def key(w):return (w.tier!='linked',-len(w.links),-w.score,CLASSES.index(w.cls),w.source.order,w.source.path.encode(),w.first)
        self.candidates=sorted(candidates,key=key);self.optional_accept=[]
        remaining=self.p['max_output_bytes']-8192-sum(w.size for w in self.selected)
        initial=remaining
        chosen=set()
        for group,percent in [({'test'},15),({'source'},35),(set(CLASSES[:8]),25),(set(CLASSES),100)]:
            quota=initial*percent//100;counts={}
            for w in self.candidates:
                identity=id(w)
                if identity in chosen or w.cls not in group or w.size>remaining or w.size>quota or len(self.selected)>=self.p['max_items']:continue
                if percent!=100 and counts.get(w.source.path,0)>=3:continue
                chosen.add(identity);self.selected.append(w);self.optional_accept.append(w);remaining-=w.size;quota-=w.size;counts[w.source.path]=counts.get(w.source.path,0)+1
        # Presentation differs from acceptance order; pruning uses the latter.
        self.selected=[w for w in self.selected if w.role!='optional']+sorted(self.optional_accept,key=key)


def owner_matches(pattern,path):
    if pattern=='*':return True
    anchored=pattern.startswith('/');pattern=pattern.lstrip('/')
    directory=pattern.endswith('/');pattern=pattern.rstrip('/')
    if '/' not in pattern and not anchored:
        return any(fnmatch.fnmatchcase(part,pattern) for part in path.split('/'))
    regex='';i=0
    while i<len(pattern):
        if pattern[i:i+3]=='**/':regex+='(?:.*/)?';i+=3
        elif pattern[i:i+2]=='**':regex+='.*';i+=2
        elif pattern[i]=='*':regex+='[^/]*';i+=1
        elif pattern[i]=='?':regex+='[^/]';i+=1
        else:regex+=re.escape(pattern[i]);i+=1
    # A matching path prefix denotes a directory when descendants follow,
    # including an anchored pattern without a trailing slash such as /src.
    return bool(re.fullmatch(regex+r'(?:/.*)?',path))
