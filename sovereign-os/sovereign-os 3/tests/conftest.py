import os
import tempfile

# `sovereign.app` builds a module-level app on import; keep it away from the
# repository's ./data vault so a test run never migrates or writes to it.
os.environ.setdefault("SOVEREIGN_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="sovereign-test-"), "vault.db"))
# Conversation recall uses words only unless a test turns the local model on (ADR-0022), so results do not depend on
# whether the person running the tests has installed it.
INSTALLED_RECALL_MODEL = os.environ.get("SOVEREIGN_RECALL_MODEL") or os.path.expanduser("~/.sovereign/recall-model")
os.environ["SOVEREIGN_RECALL_MODEL"] = ""
