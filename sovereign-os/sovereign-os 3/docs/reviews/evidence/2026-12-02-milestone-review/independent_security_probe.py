"""Reviewer-authored synthetic probes, independent of candidate tests."""
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from fastapi.testclient import TestClient
from sovereign import store
from sovereign.app import create_app

CANARY = b'REVIEWER_SYNTHETIC_TEXT_15'
PROJECT = Path(store.__file__).resolve().parents[2]
RESULT = {'source': 'sovereign-os/sovereign-os 3/src/sovereign/store.py @74e380f77808a1cba368385fa34c20231a498876', 'sqlite': sqlite3.sqlite_version, 'cases': []}

def snapshot(path):
    with sqlite3.connect(path) as db:
        db.text_factory = bytes
        return {table: db.execute(f'SELECT * FROM {table} ORDER BY 1').fetchall()
                for table in ('records', 'claims', 'claim_sources', 'claim_events', 'tombstones', 'claim_tombstones', 'claim_evidence_sets')}

def poison(path, invalid):
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO records(id,content,source,sensitivity,status,created_at) VALUES('bad',CAST(? AS TEXT),'synthetic','private','active','2026-12-01T00:00:00Z')", (CANARY + invalid,))

with tempfile.TemporaryDirectory(prefix='reviewer-issue15-') as temp:
    root = Path(temp)
    for index, invalid in enumerate((b'\xff', b'\xc0\xaf', b'\xed\xa0\x80', b'\xf4\x90\x80\x80', b'\xe2\x82')):
        vault = store.Vault(str(root / f'case-{index}.sqlite'))
        poison(vault.path, invalid)
        before = snapshot(vault.path)
        try:
            with vault.connection(write=True) as db:
                db.execute("INSERT INTO tombstones VALUES('must-rollback','synthetic')")
                db.execute('SELECT content FROM records').fetchone()
        except store.VaultTextUnreadable as exc:
            assert str(exc) == store.UNREADABLE_TEXT
            assert exc.__context__ is None and exc.__cause__ is None
            assert CANARY.decode() not in ''.join(traceback.format_exception(exc))
        else:
            raise AssertionError('decoder accepted malformed UTF-8')
        app = create_app(vault.path)
        with TestClient(app) as client:
            for method, path, body in [('GET','/api/memories',None), ('GET','/api/memories/bad/forget-preview',None), ('DELETE','/api/memories/bad',None), ('POST','/api/context/compile',{'provider':'local','question':'synthetic'}), ('GET','/api/export',None)]:
                response = client.request(method,path,json=body) if body else client.request(method,path)
                assert response.status_code == 409, (path, response.status_code)
                assert CANARY.decode() not in response.text
                assert response.headers['cache-control'] == 'no-store'
        assert snapshot(vault.path) == before
        RESULT['cases'].append({'invalid_suffix_hex': invalid.hex(), 'direct_exception': 'content-free', 'rollback': True, 'http_409_routes': 5})
    v4 = root / 'v4.sqlite'
    with sqlite3.connect(v4) as db:
        db.executescript((PROJECT / 'tests/fixtures/v4/v4_clean.sql').read_text())
    poison(v4, b'\xff')
    original = v4.read_bytes()
    try:
        store.Vault(str(v4))
    except store.VaultStateInvalid as exc:
        assert exc.findings == {'unreadable_rows': 1}
        assert CANARY.decode() not in ''.join(traceback.format_exception(exc))
    else:
        raise AssertionError('migration accepted invalid text')
    assert original == v4.read_bytes()
    RESULT['migration_refusal_unchanged'] = True
    clean = store.Vault(str(root / 'clean.sqlite'))
    content = 'Exact Unicode café e\u0301 中文 👩🏽‍💻'
    record = clean.add(content)
    payload = clean.export()
    restored = store.Vault(str(root / 'restore.sqlite'))
    restored.restore_trusted(payload)
    assert restored.get(record['id'])['content'] == content
    assert clean.export()['records'] == restored.export()['records']
    plan = restored.forget_preview(record['id'])
    assert restored.delete(record['id'],plan['impact_token'])['records_forgotten'] == 1
    RESULT['valid_unicode_backup_restore_forget'] = True
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0)); listener.listen()
        port = listener.getsockname()[1]
        with tempfile.TemporaryFile(mode='w+') as log:
            env = {'PATH': os.defpath, 'PYTHONPATH':str(PROJECT/'src'), 'SOVEREIGN_DB_PATH':vault.path}
            process = subprocess.Popen([sys.executable,'-m','uvicorn','sovereign.app:app','--fd',str(listener.fileno())], env=env, cwd=root, stdin=subprocess.DEVNULL, stdout=log,stderr=log,pass_fds=(listener.fileno(),))
            try:
                for _ in range(200):
                    assert process.poll() is None
                    try:
                        with urlopen(f'http://127.0.0.1:{port}/',timeout=.2) as response:
                            assert response.status == 200
                        break
                    except (URLError,TimeoutError): time.sleep(.02)
                else: raise AssertionError('server readiness timed out')
                for method,path in [('GET','/api/memories'),('GET','/api/export'),('DELETE','/api/memories/bad'),('GET','/api/health')]:
                    try: urlopen(Request(f'http://127.0.0.1:{port}{path}',method=method),timeout=2)
                    except HTTPError as exc:
                        assert exc.code == 409
                        assert CANARY not in exc.read()
                    else: raise AssertionError('HTTP failed open')
            finally:
                process.terminate(); process.wait(timeout=5)
            log.seek(0); text = log.read()
            assert CANARY.decode() not in text and 'Traceback' not in text and 'Could not decode' not in text
            RESULT['real_uvicorn_default_access_log'] = {'http_409':4,'canary_absent':True,'traceback_absent':True,'port':port}
print(json.dumps(RESULT,indent=2))
