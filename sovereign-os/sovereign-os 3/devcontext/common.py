"""Fixed limits, content-free errors and disclosure backstop."""
import hashlib
import json
import re

PARAMETERS = dict(max_output_bytes=49152, observation_bytes=512, reserve_bytes=8192,
                  core_bytes=8192, source_percent=35, test_percent=15, docs_percent=25,
                  per_file_windows=3, max_items=40, max_item_bytes=2048, max_file_bytes=262144,
                  max_candidate_paths=100, max_anchor_matches=4, max_outline_entries=200)
STOPWORDS = frozenset('about after all also and any are been before being but can could did does each for from had has have how into its may must not only our out over per should such than that the their them then there these they this those under use using via was were what when where which while who why will with would you your'.split())
STOPWORDS_HASH = hashlib.sha256(('\n'.join(sorted(STOPWORDS))+'\n').encode()).hexdigest()
CLASSES = ['constitution_candidate','binding_decision','proposed_or_historical','adr','governance_doc','registry_fact','recorded_findings','builder_record','source','test','other']
SECRET = re.compile(r'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_|sk-|AKIA|xox[abpr]-)[A-Za-z0-9_-]{16,}|\b(?:password|secret|token)\s*=\s*[\'"][^\'"\n]*[\'"]', re.I)
ISSUE = re.compile(r'(?:(?<=^)|(?<=[\s(\[]))#(\d+)(?![\w-])')
BAD = re.compile('[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')

class Refused(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)

def compact(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)

def cut(text, size):
    raw = text.encode('utf-8')
    return raw[:size].decode('utf-8', errors='ignore'), len(raw)>size

def terms(text):
    return sorted(set(re.findall('[a-z0-9]{3,}', re.sub('[^\x00-\x7f]', ' ', text).lower()))-STOPWORDS)

def name_terms(text):
    return terms(re.sub(r'([a-z])([A-Z])',r'\1 \2',text))

def name_matches(wanted, name):
    return sorted({a for a in wanted for b in name_terms(name) if len(a)>=5 and len(b)>=5 and (a==b or len(a)>=6 and len(b)>=6 and a[:6]==b[:6])})

def issue_refs(text):
    text = re.sub(r'https?://\S+|\]\([^)]*\)', ' ', text)
    return {'#'+m.group(1) for m in ISSUE.finditer(text)}

def forbidden(path):
    # Frozen copy of scripts/check_repository_hygiene.py at implementation baseline.
    # Never import target code or a target-controlled predicate.
    from pathlib import PurePosixPath
    p=PurePosixPath(path); name=p.name.lower()
    return (any(x in {'__pycache__','.pytest_cache','.venv'} for x in p.parts)
        or name in {'.env','.ds_store'} or name.startswith('.env.') and name!='.env.example'
        or name.endswith(('.pyc','.pyo','.pem','.key','.p12','.pfx'))
        or any(name.endswith(ext) or ext+'-' in name for ext in ('.db','.sqlite','.sqlite3'))
        or any(x in {'private-exports','private-backups','vault-backups'} for x in p.parts))
