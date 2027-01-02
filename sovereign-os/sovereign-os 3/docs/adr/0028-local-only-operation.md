# ADR-0028 — Local-only operation

- Status: **PROPOSED.** A provider contract and a disclosure boundary (Tier 2: needs an independent review and founder approval).
- Date: 2026-12-31.
- Decision owner: founder. Directive of 2026-12-30 §5: "Local-only operation must never silently fall back to external services."

## Context

The Ollama route (ADR-0012) spoke to a program on this computer, but three things kept it from being dependable or local:

1. **It could reach the cloud.** Ollama can run a model on ollama.com under any name. The route recognised such models by name, so one renamed and listed in `OLLAMA_MODEL` would have been sent out. Every cloud route also stayed one click away.
2. **It could answer from part of the prompt.** Ollama holds 4,096 tokens by default on a Mac with little memory and drops the start of a longer prompt without saying so. The compatible API it was called through cannot change either.
3. **It could cut long answers.** Streams stopped at 8,192 events, which is one event per token.

With default settings Ollama itself also contacts ollama.com when it starts, before any cloud model is used (observed, below).

## Decision

1. `SOVEREIGN_LOCAL_ONLY=1` at launch turns the mode on for the life of the process. Any value except empty and `0` turns it on, so a typing mistake cannot leave it off. There is no switch in the interface.
2. Three layers (`local.py`): cloud routes are refused when a plan is prepared, when a catalog is read and again at dispatch; cloud credentials are removed from the process; and a Python audit hook, which cannot be removed, refuses connections and lookups that are not loopback and child programs that are not part of the operating system or Sovereign's own file reader. The hook is a backstop, not a sandbox.
3. Every Ollama request, in any mode, names the model as `<name>:local`. Ollama then refuses a model that runs elsewhere, whatever it is called. A reply that names a remote host is rejected.
4. In local-only mode Sovereign asks Ollama, before each message, whether its own cloud features are off, and refuses to send if they are on or unknown.
5. The route uses Ollama's own `/api/chat` with an explicit context size and with silent shortening turned off. A prompt that does not fit fails with a fixed message. The context size (`SOVEREIGN_LOCAL_CONTEXT`, 32,768 by default, never above the model's limit) and the model's digest are part of the approved plan, and the digest is checked again just before sending, so replacing the weights needs a new approval. A model for which Ollama reports no digest cannot be approved or used.
6. The list of installed models refreshes itself from this computer. No other catalog does.
7. `scripts/local_model.py` sets up Ollama, checks it, and runs the network test in THRESHOLD3-READINESS §6.
8. A paired phone (ADR-0032) is refused on every path while the mode is on, even if Tailscale Serve is still running: what it shows would leave this computer.

Unchanged on purpose: a local model still counts as a disclosure target. The preview, the approval and the exclusion of sensitive records stay until the Security Gate accepts evidence for a named runtime and version.

## Alternatives considered

- **A switch in the interface.** Convenient, but a running process that held cloud keys a moment ago is weaker than one that never had them.
- **Shipping llama.cpp inside Sovereign.** Fewer programs to trust, but Sovereign would own model formats and Apple GPU builds. The adapter is small enough to change later.
- **macOS `sandbox-exec`.** Enforced by the kernel and covers child programs. Apple marks it deprecated, and it could not be tested here. A candidate for the next step.

## Consequences and risks

- **Ollama is a separate program.** Sovereign can require its settings but cannot contain it. The Mac app also downloads its own updates. The network test samples connections, so a very short one can be missed; run it again after each update.
- Another program of the same user could listen on port 11434 in Ollama's place (R11).
- The audit hook covers Python in this process. A system program that uses the network, such as a shell or curl, would not be stopped; nothing in the application starts one. `uvloop` would bypass the hook, so the mode refuses to start with it.
- The network test does not watch the separate process macOS uses for an app's web views. Close Ollama's window during the test.
- `python -m sovereign.chatgpt login` is a separate command and is not covered.
- Local models are weaker than frontier models. No quality comparison has been run.

## Migration and reversibility

No stored data changes. Unset the variable and restart to leave the mode. Plans approved before this change need a new approval. Reverting removes `local.py`, the script and the Ollama branch in `providers.py`.

## Validation

`tests/test_local_only.py`, one browser test (all suites on 2026-12-31: 1,379 passed), and a run on 2026-12-31 against real Ollama 0.40.26 on Linux, inside a network namespace with loopback only, using SmolLM2 360M and invented data:

- Sovereign answered from a saved note, streamed and not streamed. A system-call trace of Sovereign showed no attempt to reach another address.
- With its cloud features off, a trace of Ollama showed none either. With default settings it tried to reach ollama.com at startup.
- A cloud model renamed `sneaky:8b` was refused under `:local`.
- A prompt over the limit, a stopped Ollama and every cloud route each failed with their own message.

**Founder's Mac, 2026-12-31** (MacBook Pro, Apple M4, 16 GB, macOS 15.2, `qwen3.5:9b`, invented data, Ollama cloud features off):

- First full network test: 304 samples, no connection beyond loopback and no file holding the prompt, but NOT PASSED because neither prompt was recorded as answered. The likely cause is that the model spent its whole token allowance on hidden reasoning; the test now turns reasoning off for its prompts.
- Second full network test, after that change: the founder reported that it passed with no connection leaving the computer. The report file has not been attached here, so this rests on the founder's statement.
- Sovereign with Wi-Fi off: the founder reported that it answered, and that speed and quality are good for now. This shows it works offline; it does not by itself show that nothing tries to connect when Wi-Fi is on.

The test samples `lsof`, so it can miss a very short connection. It is not a packet capture.

**Not yet done:** a connection trace of Sovereign's own process on the Mac, and any measured speed or quality comparison.
