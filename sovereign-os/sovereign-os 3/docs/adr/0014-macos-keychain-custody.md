# ADR-0014 — macOS API credential custody

- Status: **Proposed; unactivated development prototype; not approved for credentials**
- Date: 2026-12-01
- Decision owner: Human project owner
- Review: Tier 2; independent security review and explicit founder approval remain required.

## Context and proposed direction

The operational launcher currently receives API keys through hidden local entry and supplies selected credentials to its backend process. Re-entering a key on every launch is inconvenient. Durable custody must not turn the browser, repository, model-preference file, shell arguments, logs or inherited process environment into a credential source.

The production direction proposed here is a signed, packaged macOS application using the data-protection Keychain, explicit access groups and a reviewed user-presence policy. Signing identity, distribution, recovery and access policy need their own reviewed implementation. An unsigned Python or shell interpreter must not become a trusted credential reader. Apple recommends the data-protection implementation; the file-based API has legacy behavior and limitations. [Apple TN3137](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains)

This change contains an **optional, inactive local-development experiment** in `scripts/sovereign-keychain.c` and an unused pipe client in `scripts/sovereign_custody.py`. No launcher imports the client. The original Swift experiment at `9497c1f` is retained, marked superseded, and is not an active build target. A C implementation uses the same fixed contract through Security.framework and CoreFoundation, avoiding the installed Swift module incompatibility without host changes. The experiment is not a substitute for the production identity boundary and has not established safe real Keychain custody.

## Narrow development contract

1. The only accounts are `openai`, `anthropic` and `kimi`, under fixed service `org.sovereign-os.development.api-credentials.v1`. There is no arbitrary service, account, path, query, update, delete or list operation. Only explicitly selected providers are loaded. Empty selection makes no helper call.
2. Open the current OS user's existing, regular, user-owned login Keychain at its fixed account home path; do not use `HOME`, the mutable default Keychain or the search list. A nonstandard login layout fails closed. Do not create or unlock a Keychain programmatically.
3. STORE is create-only. Construct an explicit empty trusted-application list for **every** ACL entry, including the default safe entry, require passphrase confirmation and check decrypt/change-ACL authorizations. `nil` is never used as the trusted-app list: Apple documents different meanings for `nil` and an empty list. No shell, Python, helper, `security` CLI or all-app trust is installed. [SecAccessCreate](https://developer.apple.com/documentation/security/secaccesscreate(_:_:_:)), [SecACLSetContents](https://developer.apple.com/documentation/security/secaclsetcontents(_:_:_:_:))
4. LOAD locates only the fixed item's reference in that Keychain, validates its ACL, requests data by the exact item reference, then validates the ACL again before returning data. A trusted-app entry, missing/unknown ACL representation or absent required authorization fails closed. A change caused by selecting **Always Allow** is rejected; the program never selects or automates that choice. The postcheck does not undo an ACL mutation. [kSecAttrAccess](https://developer.apple.com/documentation/security/ksecattraccess), [SecKeychainItemCopyAccess](https://developer.apple.com/documentation/security/seckeychainitemcopyaccess(_:_:)), [kSecMatchItemList](https://developer.apple.com/documentation/security/ksecmatchitemlist)
5. The intended OS behavior is a visible macOS confirmation on each read. **This is an acceptance requirement, not a verified guarantee.** Apple documents that empty lists contain no trusted applications, but exact persisted ACLs, prompt caching, cancellation and current macOS behavior require on-device tests. A failure to prove this blocks activation. [SecACLCopyContents](https://developer.apple.com/documentation/security/secaclcopycontents(_:_:_:_:))
6. STORE success requires the resulting ACL to pass inspection. If creation succeeds but the inspection fails, return `storage_uncertain`: an item may exist. Never retry as an update, silently delete it, or claim nothing was stored. Rotation, repair and removal require a separate reviewed user-controlled workflow; the prototype cannot do them.
7. Provider model IDs, reasoning preferences and the selected-provider preference remain nonsecret launcher configuration. They never contain keys. A configured provider is **not** proof of a stored item, permission to read it, or verified API connectivity. Status never calls Keychain.

## Pipe protocol and launcher integration

The reviewed helper is a native executable, invoked with no arguments. The Python client checks its expected SHA-256, regular-file ownership, link count, executable mode, absence of group/world write and symlink components before execution. The expected hash must come from a reviewed build record, not from automatically trusting whatever binary is present. This is a provenance check, not code signing or protection against a malicious same-user process.

Each invocation uses fresh anonymous stdin/stdout/stderr pipes, `shell=False`, closed extra descriptors, its own session and an explicit minimal environment containing only a fixed `PATH`. No inherited API keys, proxy configuration, Python settings or `HOME` override are read. Native code uses OS account metadata. Keys never appear in command arguments. The helper accepts pipe descriptors only; this rejects terminals and regular-file redirection, but cannot distinguish named from anonymous pipes or authenticate the caller. An authorized client could itself redirect data, so this is not a same-user isolation boundary.

ASCII protocol `SOVEREIGN-KEYCHAIN/1` uses one bounded frame per invocation and EOF after the final newline:

```text
SOVEREIGN-KEYCHAIN/1\nLOAD\n<provider>\n
SOVEREIGN-KEYCHAIN/1\nSTORE\n<provider>\n<secret>\n
```

A secret is 1–4096 printable ASCII bytes without spaces or controls; frame limit is 8192 bytes. Unknown operations/providers, extra fields, malformed encodings and trailing bytes are rejected before Keychain access. Successful LOAD returns `SOVEREIGN-KEYCHAIN/1\nOK\n<secret>\n`; STORE returns `SOVEREIGN-KEYCHAIN/1\nSTORED\n`. Errors have a fixed code with no OS diagnostic, item attributes, paths or key content. Successful protocol requires exit 0; error protocol requires exit 1. The client rejects unexpected output, any stderr content and oversized output. Nothing logs a response or writes it to a file.

The helper watchdog is 50 seconds. The client limits a complete selected-provider load to at most 45 seconds, polls cancellation, terminates then kills/reaps only its own helper on failure, and reports a fixed cleanup error if it cannot confirm cleanup. It never signals the operational server. A cancellation, timeout, malformed response or partial load returns no credential dictionary to the caller. Plaintext exists in process memory; Python/CoreFoundation copies are not securely erased, and OS crash collection/swap cannot be certified absent by this prototype. The helper disables its own core dumps and clears its own temporary C buffers as limited precautions; this does not erase CoreFoundation, Python or OS copies.

Integration sequence, **after review and approval**:

1. Validate settings, selected providers, backend prerequisites and the reviewed executable hash.
2. First-time enrollment: hidden local `getpass` entry only; abort if hidden entry is unavailable; send the value through STORE's anonymous pipe. No browser prompt, terminal echo or plaintext fallback. Do not infer successful enrollment from a preference file.
3. Resolve **all** explicitly selected keys through `load_selected` before stopping or replacing a healthy runtime. A failed preflight leaves the existing runtime running. Never combine partial success with ambient credentials.
4. Only after successful preflight, start/restart the backend with its existing narrow child environment and those selected keys. The current backend adapter consumes environment variables, so backend memory/environment exposure to the same user remains a documented limitation. No server lifecycle change is included in this ADR's prototype.
5. Display bounded, nonsecret status. Connectivity is verified only by a separately authorized provider request; custody testing does not authorize paid inference.

## Alternatives, limits and reversibility

| Option | Assessment |
| --- | --- |
| Hidden entry on each launch | Existing fallback; no durable custody. Continue while this proposal is blocked. |
| Signed packaged data-protection app | Preferred production proposal; signing, entitlements, user-presence policy and delivery remain unimplemented. |
| Reviewed native file-based helper | Narrow development experiment; uses deprecated surrounding ACL APIs, is unsigned, and relies on macOS prompts plus unverified legacy behavior. |
| `security` CLI, trusted Python/shell, plaintext `.env` or automatic environment recovery | Rejected by this proposed contract: broad executable trust or durable/plaintext/ambient credential paths. |

A same-user attacker can replace launcher code, race a hash check, read accessible process state, invoke an unsigned helper or induce a misleading authorization prompt. Empty ACLs do not solve process identity. Local hostile software, administrator/root access and account compromise are outside this prototype's protection. UI confirmation requires human attention; never promise secure custody against these threats. OS Keychain storage is deliberately durable but is not a Sovereign vault artifact, portable secret export, backup guarantee or encrypted-vault decision. There is no synchronizable attribute, cloud call or automatic migration. Do not change SIP, host security settings or Keychain permissions to make the experiment pass.

The existing launcher remains the rollback path. Removing these unused source files changes no runtime or stored state. Once enrollment is approved and performed, deleting the helper does not delete a Keychain item; any removal needs its separate explicit user action. Keychain custody does not pass the personal-data Security Gate, approve cloud disclosure, ratify other ADRs or authorize package ingestion.

## Validation and outstanding approvals

| Evidence | State |
| --- | --- |
| Written contract before implementation | Authored before source changes; this ADR consolidates it. |
| Python client fake-process tests | Covers protocol/error bounding, explicit selection, no inherited keys/argv/file writes, altered/unsafe helper rejection, timeout, cancellation, partial failure and child reaping. Synthetic values only: **47 Python fake-process tests plus 30 native fake/compile tests passed (77 total in 3.13s)** on 2026-12-02. Python compileall and compile-only clang static analysis also passed with no diagnostics. No independent verification of this implementation is claimed. |
| Original Swift experiment | Superseded; its compilation was blocked by duplicate `SwiftBridging` modules and incompatible Foundation SDK/compiler versions. Fresh cache and existing 15.2/15.4 SDK selection did not resolve it. Source remains preserved; no Swift binary was executed. |
| C production compilation | **Passed**, Apple clang 17.0.0 (`clang-1700.0.13.3`), C11, `-fno-modules -Wall -Wextra -Werror -Wno-deprecated-declarations`, Security/CoreFoundation frameworks. Production executable compiled/linked only, never run. No host repair, installed app or signing identity was used. |
| Native C fake protocol | **Passed**: valid LOAD/STORE, 4096-byte boundary, malformed/oversized/control/non-ASCII/trailing frames, unknown providers/operations, argument and regular-file rejection, fixed error responses, cancellation, unchanged client compatibility and no secret-file output. `nm` confirms fake target has no SecItem/SecAccess/SecKeychain/SecACL operation references. `SOVEREIGN_PROTOCOL_TESTING` is compile-time only, never a production runtime mode. |
| Real Keychain operations | **Not performed**: no credential read, add, update, delete, synthetic roundtrip, signing, install or permission change. |
| Independent exact-source review | [Separate-session source/compile/fake-transport review](../reviews/evidence/2026-12-02-keychain-c/findings.json) at `2faf5bf` passed within that narrow scope: 77 rerun tests and 420 additional malformed native frames. Actual custody/activation remains INCOMPLETE; real ACL/prompt tests have not occurred. |
| Founder activation / real test approval | Pending; neither this proposal nor a draft PR grants it. |

Before any real Keychain use: independently review the exact C implementation, repeat production/fake compilation and native fake tests against the selected build, verify built binary provenance, and obtain explicit approval for a bounded synthetic test and its cleanup. That test must establish the persisted ACL (including all default entries), confirmation on every read, locked/unavailable Keychain behavior, denied/cancelled dialogs, deadline/process cleanup, duplicate STORE, rejected weakened ACL/Always Allow and interrupted creation reporting. Do not run it against existing API items. Real credential enrollment is a separate explicit approval after evidence review. The production signed-app direction also remains a founder decision.


### Reproducing offline checks

From the canonical project directory, `python -m pytest -q tests/test_keychain_custody.py tests/test_keychain_native_protocol.py` compiles both C targets on macOS, executes **only** the compile-time fake, and inspects binary symbols. On other platforms the 30 native cases skip explicitly; that is not macOS evidence. No test invokes the production executable or Keychain operations. The production compile command is:

```sh
xcrun clang -std=c11 -fno-modules -Wall -Wextra -Werror \
  -Wno-deprecated-declarations -framework Security -framework CoreFoundation \
  scripts/sovereign-keychain.c -o /explicit/new/scratch/sovereign-keychain
```

Do not execute the result. Review records must retain exact source/build hashes and distinguish the fake from the production target. Compiler/linker ad-hoc metadata is not a trusted application signing identity, entitlement, installer or authorization. Real persistent ACL behavior and user-confirmation guarantees remain untested.
