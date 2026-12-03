"""Reviewer paper-model checks. No application imports, database, network or source edits.

This transcribes only the normative rules into disposable in-memory examples; it
does not implement D15/A2 or validate an absent production implementation.
"""
import json

L=1000
checks=[]
def expect(name,actual,expected):
    assert actual==expected,(name,actual,expected)
    checks.append({'case':name,'result':actual})

def resolve(start,rows,kind='record'):
    # rows: id -> (own_private, predecessor, status). Claim own_private is
    # assumed to have already evaluated evidence AND commitment integrity.
    incoming={p for key,(_,p,_) in rows.items() if isinstance(p,str) and key!=p}
    def anomalous(key):return kind=='record' and rows[key][2]=='active' and key in incoming
    if not rows[start][0]:return ('sensitive','own' if kind=='record' else 'evidence')
    if anomalous(start):return ('sensitive','active_with_correction')
    visited={start};walked=[];current=start;unresolved=False
    while rows[current][1] is not None:
        p=rows[current][1]
        if not isinstance(p,str) or len(walked)==L or p not in rows or p in visited:
            unresolved=True;break
        visited.add(p);walked.append(p);current=p
    if any(not rows[p][0] or anomalous(p) for p in walked):return ('sensitive','lineage')
    return ('sensitive','lineage_unresolved') if unresolved else ('private',None)

for length in (999,1000,1001):
    rows={str(i):(True,str(i+1) if i<length else None,'superseded') for i in range(length+1)}
    rows['0']=(True,'1','active')
    expect(f'{length}_predecessors',resolve('0',rows),('private',None) if length<=L else ('sensitive','lineage_unresolved'))
rows={'A':(True,None,'active'),'B':(True,'A','superseded'),'C':(True,'B','active')}
for key,basis in [('A','active_with_correction'),('B','lineage'),('C','lineage')]:
    expect('active_correction_'+key,resolve(key,rows),('sensitive',basis))
expect('claims_have_no_active_correction_rule',resolve('C',rows,'claim'),('private',None))
rows['A']=(True,None,'superseded');rows['C']=(False,'B','active')
expect('no_backward_from_sensitive_successor',resolve('A',rows),('private',None))
for shape in ({'A':(True,'A','active')},{'A':(True,'B','superseded'),'B':(True,'A','superseded')},{'A':(True,'missing','active')},{'A':(True,7,'active')}):
    expect('malformed_or_unresolved_'+str(len(checks)),resolve('A',shape),('sensitive','lineage_unresolved'))
expect('own_precedence',resolve('A',{'A':(False,'missing','active')}),('sensitive','own'))
expect('reached_restriction_precedes_unresolved',resolve('A',{'A':(True,'B','active'),'B':(False,'missing','superseded')}),('sensitive','lineage'))
for integrity in ('unconfirmed','mismatch','committed'):
    rows={'A':(True,'B','active'),'B':(integrity=='committed',None,'superseded')}
    expect('claim_ancestor_integrity_'+integrity,resolve('A',rows,'claim'),('private',None) if integrity=='committed' else ('sensitive','lineage'))
for live_status,has_other_successor,skip in [('approved',False,True),('superseded',False,False),(None,True,True),(None,False,False)]:
    expect('import_conflict_'+str(len(checks)),(live_status is not None and live_status!='superseded') or has_other_successor,skip)

def select(exchanges,budget):
    # Each exchange is (id, effectively_private, size, cloud). Local turns do
    # not form cloud-history gaps (explicit S3); cloud failures stop the walk.
    result=[]
    for key,eligible,size,cloud in reversed(exchanges):
        if not cloud:continue
        if not eligible or size>budget:break
        result.insert(0,key);budget-=size
    return result
cloud=[(i,True,1,True) for i in range(1,6)]
expect('N2_S2_continuation',select(cloud,5),[1,2,3,4,5])
expect('N2_S3_local_turn_excluded',select(cloud+[(6,False,1,False)],5),[1,2,3,4,5])
expect('N2_S4_latest_dependency_restricted',select([(i,i<3,1,True) for i in range(1,9)],9),[])
expect('N2_stop_at_middle_ineligible',select([(1,True,1,True),(2,False,1,True),(3,True,1,True)],9),[3])
expect('N2_budget_suffix',select(cloud,2),[4,5])
expect('N2_newest_over_budget_blocks_older',select([(1,True,1,True),(2,True,5,True)],4),[])
def labels(message_times,events):
    values=[None]*len(message_times);thread=None
    for at,value in events:
        if thread=='sensitive' and value=='private':raise ValueError('D16 required')
        thread=value
        for i,written in enumerate(message_times):
            if value=='sensitive' or written>=at:values[i]=value
    return values
expect('N2_first_private_is_forward_only',labels([1,2,3,4],[(3,'private')]),[None,None,'private','private'])
expect('N2_stricter_thread_covers_earlier',labels([1,2,3,4],[(3,'private'),(4,'sensitive')]),['sensitive']*4)
try:labels([1,2],[(1,'sensitive'),(2,'private')])
except ValueError:expect('N2_no_ordinary_sensitive_to_private',True,True)
else:raise AssertionError('ordinary declassification permitted')
print(json.dumps({'scope':'Paper-model specification checks only; no production implementation tested','passed':len(checks),'checks':checks},indent=2))
