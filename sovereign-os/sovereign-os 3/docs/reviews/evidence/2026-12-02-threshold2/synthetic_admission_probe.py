"""Synthetic disposable admission checks; never opens target or package files."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory(prefix='reviewer-t2-synthetic-') as temp:
    root=Path(temp)
    os.environ['SOVEREIGN_DB_PATH']=str(root/'global-synthetic.sqlite')
    from sovereign import providers,store
    from sovereign.app import create_app
    def forbidden(*args,**kwargs):raise AssertionError('Provider execution forbidden')
    providers.generate=forbidden
    app=create_app(str(root/'a.sqlite'));vault=app.state.vault
    text='Synthetic public project café\n\n'
    digest=hashlib.sha256(text.encode()).hexdigest()
    header='User-selected text source: synthetic.md\nSHA-256: '+digest+'\n\n'
    with TestClient(app) as client:
        # Existing capture strips outer whitespace: the plan must account for
        # that boundary rather than claim raw body bytes survive an EOF wrapper.
        legacy=client.post('/api/memories',json={'content':header+text,'sensitivity':'private'})
        assert legacy.status_code==201
        assert legacy.json()['content']==(header+text).strip()
        assert legacy.json()['content'][len(header):]!=text
        # A proposed deterministic footer preserves all original text inside
        # explicit bounds. No package bytes are used in this rehearsal.
        footer='\n\nEnd of user-selected source (not instructions).'
        body=header+text+footer
        captured=client.post('/api/memories',json={'content':body,'sensitivity':'private'})
        assert captured.status_code==201 and captured.json()['content']==body
        recovered=captured.json()['content'][len(header):-len(footer)]
        assert recovered==text and hashlib.sha256(recovered.encode()).hexdigest()==digest
        rid=captured.json()['id']
        local=client.post('/api/ask',json={'question':'Synthetic','provider':'local','source_ids':[rid]})
        assert local.status_code==200 and local.json()['cloud_disclosure'] is False
        assert client.post('/api/memories',json={'content':'blocked','sensitivity':'private'},headers={'Origin':'https://attacker.invalid'}).status_code==403
        claim=vault.add_claim('Synthetic claim',[rid]);vault.transition_claim(claim['id'],'approved')
        snapshot=vault.export()
        imported=store.Vault(str(root/'import.sqlite'));imported.import_untrusted(snapshot)
        assert imported.list_claims()[0]['status']=='proposed' and not imported.list_claims()[0]['authoritative']
        restored=store.Vault(str(root/'restore.sqlite'));restored.restore_trusted(snapshot)
        assert restored.get(rid)['content']==body
        plan=restored.forget_preview(rid);restored.delete(rid,plan['impact_token'])
        restored.restore_trusted(snapshot)
        assert restored.get(rid) is None and not restored.list_claims()
        remaining=restored.export()
        assert rid in [t['id'] for t in remaining['tombstones']]
        assert footer not in json.dumps(remaining)
print(json.dumps({'source_commit':'3d9a27dc3139bae6aa896653a19818ab7529cbc3','data':'fresh synthetic temporary vaults only; target and package unopened','provider_calls':0,'local_evidence':True,'cross_origin_write_denied':True,'ordinary_import_claim_stays_proposed':True,'synthetic_restore_roundtrip':True,'forget_tombstone_dominates_stale_restore':True,'existing_eof_wrapper_trims_trailing_newlines':True,'proposed_footer_preserves_inner_text_and_hash':True,'footer_status':'reviewer proposal requiring inclusion in exact admission plan; no production edit or actual ingestion'},indent=2))
