# Run Sovereign with a local model only

Decision and limits: [ADR-0028](../adr/0028-local-only-operation.md). The Security Gate is **NOT PASSED**: use invented or approved non-sensitive content only.

1. Install [Ollama](https://ollama.com/download) and open it once.
2. From `sovereign-os/sovereign-os 3/`, turn off its cloud features and download a model that suits this computer's memory:

   ```sh
   python3 scripts/local_model.py setup --pull
   ```

3. Quit Ollama and open it again.
4. Check everything. The last line printed is the command that starts Sovereign:

   ```sh
   python3 scripts/local_model.py check
   ```

Downloading needs the internet. Everything after step 4 works without it. A **Local only** label shows in the conversation header while the mode is on. To use cloud models again, restart without `SOVEREIGN_LOCAL_ONLY`.

| Mac memory | Suggested model | Download | Context |
| --- | --- | --- | --- |
| 8 GB | `qwen3.5:4b` | 3.3 GB | 8,192 |
| 16 GB | `qwen3.5:9b` | 6.6 GB | 16,384 |
| 24 GB | `gpt-oss:20b` | 14 GB | 32,768 |
| 32 GB | `gemma4:26b` | 18 GB | 32,768 |
| 48 GB or more | `qwen4:35b-a3b` | 37 GB | 65,536 |

Sizes are from ollama.com on 2026-12-31. The choices follow published guides and memory limits, not a comparison run in Sovereign. On 16 GB, `gemma4:12b` (8 GB) also fits but leaves less room for the browser and other apps. Another model: `setup --pull --model NAME`.

## Network test

The Security Gate asks for this for each runtime and version before a local model sees private data. It takes about ten minutes, sends two synthetic prompts, and changes nothing. Close Ollama's window first, and give each report a new file name:

```sh
python3 scripts/local_model.py canary --out ~/sovereign-canary.json
```

## Settings

| Variable | Meaning |
| --- | --- |
| `SOVEREIGN_LOCAL_ONLY=1` | Cloud routes off for this process |
| `SOVEREIGN_LOCAL_CONTEXT` | Tokens the model holds at once. Lower it if the Mac slows down or swaps |
| `SOVEREIGN_OLLAMA_ENABLED=1` | Offer local models beside cloud ones, without local-only mode |
