"""Independent synthetic pipe-only review; never loads Security.framework."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

module_path = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location("reviewed_custody", module_path)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
cases = []
with tempfile.TemporaryDirectory(prefix="synthetic-custody-review-") as directory:
    directory = Path(directory).resolve()
    os.environ["ANTHROPIC_API_KEY"] = "synthetic-not-to-be-inherited"
    for number, (body, expected) in enumerate([
        ("sys.stdin.buffer.read();sys.stdout.buffer.write(b'SOVEREIGN-KEYCHAIN/1\\nOK\\nsynthetic-truncated')", "invalid_protocol"),
        ("sys.stdin.buffer.read();sys.stdout.buffer.write(b'SOVEREIGN-KEYCHAIN/1\\nERROR\\nsecret-looking-untrusted-message\\n');sys.exit(1)", "helper_failed"),
        ("sys.stdin.buffer.read();sys.stdout.buffer.write(b'SOVEREIGN-KEYCHAIN/1\\nOK\\nsynthetic-key\\n');sys.stderr.write('synthetic-error-content')", "invalid_protocol"),
    ]):
        file = directory / f"fake-{number}"
        with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700), "w") as f:
            f.write(f"#!{Path(sys.executable).resolve()}\nimport os,sys\nassert 'ANTHROPIC_API_KEY' not in os.environ\n" + body)
        client = c.CustodyClient(file, hashlib.sha256(file.read_bytes()).hexdigest(), timeout=2)
        try:
            client.load_selected(["openai"])
            raise AssertionError("unsafe frame accepted")
        except c.CustodyError as error:
            assert str(error) == expected
            cases.append(expected)
    class PartialClient(c.CustodyClient):
        def _invoke(self, operation, provider, **kwargs):
            if provider == "openai": return "synthetic-partial-secret"
            raise c.CustodyError("denied")
    try:
        PartialClient(directory / "unused", "0" * 64).load_selected(["openai", "kimi"])
        raise AssertionError("partial dictionary returned")
    except c.CustodyError as error:
        assert str(error) == "denied"
        cases.append("partial_failure_returns_no_dictionary")
print(json.dumps({"independent_synthetic_cases": cases, "passed": len(cases), "real_keychain_operations": 0}))
