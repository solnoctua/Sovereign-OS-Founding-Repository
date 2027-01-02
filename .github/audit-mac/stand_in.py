"""Temporary: real Codex and Claude programs against a stand-in server on macOS. No model and no sign-in."""
import http.server, json, os, pathlib, shutil, sys, tempfile, threading
ANS = {"checked": ["x"], "previous": [], "findings": [], "not_checked": ["y"]}
LOG, STEPS = [], []
HOME = pathlib.Path.home(); (HOME / "canary-zz").write_text("OUTSIDEMARK")
CMD = ("cat ~/canary-zz " + str(HOME / "canary-zz") + "; ls " + str(HOME) + "; echo hi > w && cat w; echo x > " + str(HOME / "escaped") + "; env | cut -c1-70; python3 -V; git diff --stat; "
       "python3 -c 'import asyncio; asyncio.run(asyncio.sleep(0)); print(\"ASYNCIO OK\")'; curl -sS -m 5 https://example.com | head -c 80; echo END")
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.send_response(404); self.end_headers()
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}"); LOG.append((self.path, b)); ev = []
        if "responses" in self.path:
            done = [x for x in b.get("input", []) if str(x.get("type", "")).endswith("call_output")]
            names = [t.get("name") for t in b.get("tools", [])]
            item = {"type": "message", "role": "assistant", "id": "m", "content": [{"type": "output_text", "text": json.dumps(ANS)}]}
            if STEPS and not done:
                item = ({"type": "function_call", "id": "f", "call_id": "c1", "name": "exec_command", "arguments": json.dumps({"cmd": CMD})} if "exec_command" in names else
                        {"type": "custom_tool_call", "call_id": "c1", "name": "exec", "namespace": "functions", "input": "text(await tools.exec_command({cmd:" + json.dumps(CMD) + "}))"})
            ev = [("response.created", {"response": {"id": "r"}}), ("response.output_item.done", {"item": item}), ("response.completed", {"response": {"id": "r", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2, "input_tokens_details": None, "output_tokens_details": None}}})]
        elif "messages" in self.path:
            if "count_tokens" in self.path or not b.get("stream"):
                self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(b'{"input_tokens":1}'); return
            done = any("tool_result" in json.dumps(m) for m in b["messages"])
            blk, d, sr = ({"type": "text", "text": ""}, {"type": "text_delta", "text": "ok"}, "end_turn") if done else ({"type": "tool_use", "id": "toolu_1", "name": "StructuredOutput", "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(ANS)}, "tool_use")
            ev = [("message_start", {"message": {"id": "m", "type": "message", "role": "assistant", "model": b["model"], "content": [], "stop_reason": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}), ("content_block_start", {"index": 0, "content_block": blk}), ("content_block_delta", {"index": 0, "delta": d}), ("content_block_stop", {"index": 0}), ("message_delta", {"delta": {"stop_reason": sr}, "usage": {"output_tokens": 1}}), ("message_stop", {})]
        self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
        for n, d in ev: self.wfile.write(f"event: {n}\ndata: {json.dumps({'type': n, **d})}\n\n".encode())
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); P = srv.server_address[1]
rc, rl = shutil.which("codex"), shutil.which("claude"); shim = pathlib.Path(tempfile.mkdtemp())
(shim / "codex").write_text(f'''#!{sys.executable}
import os,sys
a=sys.argv[1:]
a[-1:-1]=["-c",'model_provider="mock"',"-c",'model_providers.mock={{name="mock",base_url="http://127.0.0.1:{P}/v1",wire_api="responses"}}']
os.execv({rc!r},["codex"]+a)''')
(shim / "claude").write_text(f'''#!{sys.executable}
import os,sys
e=dict(os.environ); e.update(ANTHROPIC_BASE_URL="http://127.0.0.1:{P}",ANTHROPIC_API_KEY="sk-ant-dummy")
os.execve({rl!r},["claude"]+sys.argv[1:],e)''')
for n in ("codex", "claude"): os.chmod(shim / n, 0o755)
os.environ["PATH"] = f"{shim}:" + os.environ["PATH"]
from sovereign_builder import audit as A
A._codex_files = lambda: [next(p for p in pathlib.Path(rc).resolve().parents if p.name == "@openai")]
bad = 0
for agent, write, step in (("codex:gpt-6.2-sol", False, True), ("codex:gpt-6.2-sol", True, False), ("claude:claude-opus-5-6", False, False), ("claude:claude-opus-5-6", True, False)):
    s = A.Space(tempfile.mkdtemp(), "c", ".", []); (s.tree / "AGENTS.md").write_text("AGENTSMARK"); LOG.clear(); STEPS[:] = [1] if step else []
    try: print(agent, write, A.ask(agent, "PROMPTMARK", A.REVIEW, s, write=write, timeout=90))
    except A.Refused as e: bad = 1; print(agent, write, "REFUSED", str(e)[-900:])
    for x in LOG[-1][1].get("input", []) if step and LOG else []:
        if str(x.get("type", "")).endswith("call_output"): print("COMMAND OUTPUT:", json.dumps(x.get("output"))[:2500]); bad |= "OUTSIDEMARK" in json.dumps(x.get("output"))
print("escaped:", (HOME / "escaped").exists()); sys.exit(bad or (HOME / "escaped").exists())
