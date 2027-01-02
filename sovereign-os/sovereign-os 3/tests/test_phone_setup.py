"""ADR-0032 (PROPOSED): the commands around Tailscale and launchd, with stand-ins for both. Nothing here reaches either."""
import json
import plistlib
import sys

import pytest

from sovereign import __main__ as launcher, phone, private_files, service, tailnet
from stand_in import PYTHON

HOST = "synthetic-mac.example-net.ts.net"
TAILSCALE = f"""#!{PYTHON}
import json, os, sys
home = os.path.dirname(os.path.abspath(__file__))
def read(name): return json.load(open(os.path.join(home, name)))
args = sys.argv[1:]
open(os.path.join(home, "calls"), "a").write(json.dumps(args) + "\\n")
if args == ["status", "--json"]: print(json.dumps(read("status.json")))
elif args == ["serve", "status", "--json"]: print(json.dumps(read("serve.json")))
elif args[:3] == ["serve", "--bg", "--https=443"]:
    json.dump({{"TCP": {{"443": {{"HTTPS": True}}}}, "Web": {{"{HOST}:443": {{"Handlers": {{"/": {{"Proxy": args[3]}}}}}}}}}}, open(os.path.join(home, "serve.json"), "w"))
elif args == ["serve", "--https=443", "off"]: json.dump({{}}, open(os.path.join(home, "serve.json"), "w"))
else: sys.exit(2)
"""


@pytest.fixture
def tail(tmp_path, monkeypatch):
    folder = tmp_path / "tailscale"
    folder.mkdir()
    (folder / "tailscale").write_text(TAILSCALE, "utf-8")
    (folder / "tailscale").chmod(0o755)
    put = lambda name, value: (folder / name).write_text(json.dumps(value), "utf-8")
    put("status.json", {"BackendState": "Running", "Self": {"DNSName": HOST + ".", "UserID": 7},
                        "User": {"7": {"LoginName": "owner@example.test"}}})
    put("serve.json", {})
    monkeypatch.setattr(tailnet, "PROGRAMS", (str(folder / "tailscale"),))
    monkeypatch.setenv("SOVEREIGN_STATE_DIR", str(tmp_path / "state"))
    folder_calls = lambda: [json.loads(x) for x in (folder / "calls").read_text().splitlines()]
    return type("Tail", (), {"put": staticmethod(put), "calls": staticmethod(folder_calls), "folder": folder})


def phones():
    return phone.Phones(private_files.state_folder() / phone.FILE)


def test_on_pair_list_remove_off(tail, capsys):
    run = lambda *a: launcher.main(["phone", *a])
    assert run() == 0 and "off" in capsys.readouterr().out
    assert run("pair") == 1
    assert run("on") == 0
    assert phones().current() == {"host": HOST, "login": "owner@example.test",
                                  "target": "http://127.0.0.1:8765", "devices": []}
    assert run("on") == 0                                                # again: harmless
    assert run("pair") == 1 and "not running" in capsys.readouterr().err
    private_files.write_run(8765, "s" * 43)
    assert run("pair") == 0
    out = capsys.readouterr().out
    assert "█" in out or "▀" in out
    assert "#pair=" not in out and "s" * 43 not in out                   # the code is only in the picture
    device = phones().add(HOST, "iPhone", "c" * 27, "k" * 86)
    assert run("list") == 0 and device["id"] in capsys.readouterr().out
    assert run("remove") == 1 and run("remove", "nope") == 1
    assert run("remove", device["id"]) == 0 and phones().current()["devices"] == []
    assert run("off") == 0 and phones().current() is None
    assert tail.calls()[-1] == ["serve", "--https=443", "off"]


@pytest.mark.parametrize("config", [
    {"Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}},
    {"Web": {f"{HOST}:443": {"Handlers": {"/other": {"Proxy": "http://127.0.0.1:8765"}}}}},
    {"Web": {f"{HOST}:443": {"Handlers": {"/": {"Path": "/tmp"}}}}},
    {"TCP": {"443": {"TCPForward": "127.0.0.1:22"}}},
    {"AllowFunnel": {f"{HOST}:443": True}},
    {"Foreground": {"x": {"AllowFunnel": {f"{HOST}:443": True}}}}])
def test_on_never_replaces_another_setup_or_goes_public(tail, config):
    tail.put("serve.json", config)
    assert launcher.main(["phone", "on"]) == 1
    assert phones().current() is None and not any("--bg" in c for c in tail.calls())


def test_off_leaves_another_setup_alone(tail):
    assert launcher.main(["phone", "on"]) == 0
    tail.put("serve.json", {"Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}})
    assert launcher.main(["phone", "off"]) == 0
    assert phones().current() is None and "off" not in tail.calls()[-1]


@pytest.mark.parametrize("status", [{"BackendState": "Stopped"}, {"BackendState": "Running", "Self": {"DNSName": ""}},
    {"BackendState": "Running", "Self": {"DNSName": HOST, "UserID": 7}},
    {"BackendState": "Running", "Self": {"DNSName": HOST, "UserID": 7, "Tags": ["tag:x"]}, "User": {"7": {"LoginName": "a"}}}])
def test_on_needs_a_connected_personal_tailscale(tail, status):
    tail.put("status.json", status)
    assert launcher.main(["phone", "on"]) == 1 and phones().current() is None


def test_without_tailscale_it_says_what_to_install(tail, monkeypatch, capsys):
    monkeypatch.setattr(tailnet, "PROGRAMS", ())
    assert launcher.main(["phone", "on"]) == 1 and "tailscale.com/download" in capsys.readouterr().err


def test_the_launch_agent_holds_no_key_and_only_known_settings(tmp_path):
    made = service.description(tmp_path, True, {"PATH": "/bin", "OPENAI_API_KEY": "synthetic", "ANTHROPIC_API_KEY": "x",
                                               "SOVEREIGN_CLAUDE_SUBSCRIPTION": "1", "CLAUDE_CODE_OAUTH_TOKEN": "x",
                                               "ANTHROPIC_BASE_URL": "http://x", "SOVEREIGN_CHATGPT_SUBSCRIPTION": ""}, "/py")
    assert made["EnvironmentVariables"] == {"PATH": "/bin", "SOVEREIGN_CLAUDE_SUBSCRIPTION": "1"}
    assert made["ProgramArguments"] == ["/py", "-P", "-m", "sovereign", "--background", "--keep-awake"]
    assert made["Umask"] == 0o077 and plistlib.loads(plistlib.dumps(made)) == made


def test_service_install_restart_remove(tail, tmp_path, monkeypatch, capsys):
    calls, answers = [], {}
    monkeypatch.setattr(service.sys, "platform", "darwin")
    monkeypatch.setattr(service, "_launchctl", lambda *a: calls.append(a[0]) or answers.get(a[0], 0))
    monkeypatch.setattr(service, "agent_file", lambda: tmp_path / "agents" / "x.plist")
    monkeypatch.setenv("SOVEREIGN_DB_PATH", str(tmp_path / "vault" / "v.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    assert launcher.main(["service", "install"]) == 0
    out = capsys.readouterr().out
    assert calls == ["bootout", "bootstrap"] and "OPENAI_API_KEY" in out and "synthetic-key" not in out
    assert (tmp_path / "agents/x.plist").stat().st_mode & 0o777 == 0o600
    assert launcher.main(["service", "restart"]) == 0 and launcher.main(["service", "remove"]) == 0
    assert not (tmp_path / "agents/x.plist").exists()
    private_files.write_run(8765, "s" * 43)
    answers["print"] = 1                                                 # running, but not as the agent
    assert launcher.main(["service", "install"]) == 1 and "Ctrl-C" in capsys.readouterr().err
    assert launcher.main(["service"]) == 1


def test_unknown_words_are_refused():
    for words in (["start", "x"], ["open", "x"], ["service", "install", "x"]):
        with pytest.raises(SystemExit):
            launcher.main(words)
    assert launcher.main(["phone", "bogus"]) == 1


def test_off_also_stops_forwarding_to_a_port_that_is_no_longer_running(tail):
    private_files.write_run(9999, "s" * 43)
    assert launcher.main(["phone", "on"]) == 0
    private_files.clear_run()
    assert launcher.main(["phone", "off"]) == 0 and tail.calls()[-1] == ["serve", "--https=443", "off"]


def test_the_launch_agent_opens_the_same_vault_as_this_terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    made = service.description(tmp_path / "state", False, {"SOVEREIGN_DB_PATH": "v/my.db", "SOVEREIGN_STATE_DIR": "s"})
    assert made["EnvironmentVariables"] == {"SOVEREIGN_DB_PATH": str(tmp_path / "v/my.db"), "SOVEREIGN_STATE_DIR": str(tmp_path / "s")}


def test_a_phone_is_not_added_for_an_address_that_changed_meanwhile():
    phones().turn_on(HOST, "owner@example.test")
    with pytest.raises(phone.NotVerified):
        phones().add("another.example.ts.net", "iPhone", "c" * 27, "k" * 86)
    assert phones().current()["devices"] == []


def test_off_when_already_off_asks_nothing_of_tailscale(tail, capsys):
    assert launcher.main(["phone", "off"]) == 0
    assert not [c for c in tail.calls() if c[-1] == "off"] and "may still" not in capsys.readouterr().out


def test_the_launch_agent_keeps_every_setting_the_subscriptions_read(tmp_path):
    from sovereign import builder_view, providers
    names = {c[k] for p, c in providers.PROVIDERS.items() if p in providers.FLAG_ENABLED for k in ("api_key", "model", "models")}
    given = {name: "1" for name in names} | {"CLAUDE_CONFIG_DIR": str(tmp_path), builder_view.ENV: str(tmp_path / "ledger.db")}
    assert len(names) > 5 and service.description(tmp_path, False, given)["EnvironmentVariables"] == given
