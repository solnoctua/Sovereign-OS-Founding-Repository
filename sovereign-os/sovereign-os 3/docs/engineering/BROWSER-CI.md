# Executable browser and native visualization checks

Milestone candidate change, based on `6334010`. Independent review and actual remote execution remain required before claiming this CI increment verified on GitHub. No required check names, permissions or branch settings change.

The `full-test-suite` job installs the optional `browser` dependency (Playwright 1.65.2, the version used for the existing local verification), its Chromium build and system dependencies. It runs the six native visualization tests with Node 22 and then the complete Python suite, including all four existing browser modules, on disposable port 18765. All provider output remains mocked. No credential or paid request is required.

`scripts/check_browser_evidence.py` reads the generated JUnit report and rejects a missing, empty, failed or skipped required browser module. Missing Playwright may still skip local browser collection; that is not successful browser evidence. A missing Chromium binary fails the browser fixture. The guard tests cover missing modules and collection/test skips. It is a completeness check, not an independent audit or a fixed-count guarantee for future suites.

Local reproduction from the canonical project:

```sh
python -m pip install -e '.[dev,browser]'
python -m playwright install chromium
node --test tests/visuals-unit.cjs
SOVEREIGN_TEST_PORT=18765 PYTHONPATH=src python -m pytest -q --junitxml=/tmp/sovereign-tests.xml
python scripts/check_browser_evidence.py /tmp/sovereign-tests.xml
```

Choose a free test port; never stop the primary application to free it. Browser tests create synthetic temporary databases. The script verifies execution, not live model quality, numerical suitability of generated answers, or Security Gate completion. No CI-generated image, log or database is committed. Rollback reverts the workflow, browser extra and evidence guard; it changes no application storage.
