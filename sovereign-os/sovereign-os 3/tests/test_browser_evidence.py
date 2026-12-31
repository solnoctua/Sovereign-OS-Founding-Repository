"""CI must not treat unavailable or skipped browser coverage as successful execution."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("browser_evidence", Path(__file__).parents[1] / "scripts/check_browser_evidence.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


@pytest.mark.parametrize("bad", ["absent", "skipped", "failure", "error", "module_skip"])
def test_refuses_incomplete_browser_evidence(tmp_path, bad):
    modules = sorted(guard.REQUIRED)
    cases = [f'<testcase classname="tests.browser.{m}" name="test_example" />' for m in modules[1:]]
    if bad == "module_skip":
        cases.append(f'<testcase name="tests/browser/{modules[0]}.py"><skipped /></testcase>')
    elif bad != "absent":
        cases.append(f'<testcase classname="tests.browser.{modules[0]}" name="test_example"><{bad} /></testcase>')
    path = tmp_path / "result.xml"
    path.write_text('<testsuites><testsuite>' + ''.join(cases) + '</testsuite></testsuites>')
    with pytest.raises(ValueError):
        guard.verify(path)


def test_accepts_all_executed_modules(tmp_path):
    path = tmp_path / "result.xml"
    path.write_text('<testsuite>' + ''.join(f'<testcase classname="tests.browser.{m}" name="test_example" />'
                                          for m in guard.REQUIRED) + '</testsuite>')
    assert sum(guard.verify(path).values()) == len(guard.REQUIRED)
